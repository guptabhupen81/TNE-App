from fastapi import FastAPI, APIRouter, HTTPException, Request
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
import uuid
import random
import re
import asyncio
import json
import base64
from pathlib import Path
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime, timezone, timedelta
import resend
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Resend email setup
resend.api_key = os.environ.get('RESEND_API_KEY', '')
SENDER_EMAIL = os.environ.get('SENDER_EMAIL', 'onboarding@resend.dev')

app = FastAPI()
api_router = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# ─── Auth Helper ──────────────────────────────────────────────────────────────
async def get_current_user(request: Request):
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = auth_header.split(" ", 1)[1]
    session = await db.user_sessions.find_one({"session_token": token}, {"_id": 0})
    if not session:
        raise HTTPException(status_code=401, detail="Invalid session")
    expires_at = session["expires_at"]
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Session expired")
    user = await db.users.find_one({"user_id": session["user_id"]}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def get_user_groups(user_id: str, active_only: bool = True, accepted_only: bool = True):
    """Return groups the user belongs to (as owner or accepted member)."""
    query: dict = {
        "$or": [
            {"owner_id": user_id},
            {"members.user_id": user_id},
        ]
    }
    if active_only:
        query["status"] = "active"
    groups = await db.groups.find(query, {"_id": 0}).to_list(500)
    result = []
    for g in groups:
        if g["owner_id"] == user_id:
            result.append(g)
            continue
        if accepted_only:
            for m in g.get("members", []):
                if m.get("user_id") == user_id and m.get("accepted"):
                    result.append(g); break
        else:
            result.append(g)
    return result


async def get_connections(user_id: str):
    sent = await db.invitations.find(
        {"from_user_id": user_id, "status": "accepted"}, {"_id": 0}
    ).to_list(100)
    received = await db.invitations.find(
        {"to_user_id": user_id, "status": "accepted"}, {"_id": 0}
    ).to_list(100)
    connections = []
    for inv in sent:
        user = await db.users.find_one({"user_id": inv["to_user_id"]}, {"_id": 0})
        if user:
            connections.append({
                "user_id": inv["to_user_id"],
                "name": user.get("short_name") or user.get("name", ""),
                "email": user.get("email", ""),
                "access_type": inv["access_type"],
                "scope": inv["scope"],
            })
    for inv in received:
        user = await db.users.find_one({"user_id": inv["from_user_id"]}, {"_id": 0})
        if user:
            connections.append({
                "user_id": inv["from_user_id"],
                "name": user.get("short_name") or user.get("name", ""),
                "email": user.get("email", ""),
                "access_type": inv["access_type"],
                "scope": inv["scope"],
            })
    return connections


def serialize_doc(doc):
    if doc is None:
        return None
    result = {}
    for k, v in doc.items():
        if k == "_id":
            continue
        if isinstance(v, datetime):
            result[k] = v.isoformat()
        else:
            result[k] = v
    return result


# ─── Models ───────────────────────────────────────────────────────────────────
class SendOTPRequest(BaseModel):
    email: EmailStr

class VerifyOTPRequest(BaseModel):
    email: EmailStr
    otp: str

class UpdateProfileRequest(BaseModel):
    short_name: str

class CreateTaskRequest(BaseModel):
    text: str
    assigned_to: str = "self"
    due_date: Optional[str] = None  # ISO date 'YYYY-MM-DD' or null

class BulkCompleteRequest(BaseModel):
    task_ids: List[str]

class CreateExpenseRequest(BaseModel):
    text: str
    assigned_to: str = "self"

class ToggleExpenseRequest(BaseModel):
    expense_ids: List[str]

class CreateInvitationRequest(BaseModel):
    to_email: EmailStr
    access_type: str
    scope: str
    group_ids: List[str] = []

class RespondInvitationRequest(BaseModel):
    action: str

class AssignToRequest(BaseModel):
    assigned_to: str


# ─── Auth Routes ──────────────────────────────────────────────────────────────
@api_router.post("/auth/send-otp")
async def send_otp(req: SendOTPRequest):
    otp = str(random.randint(100000, 999999))
    await db.otp_codes.insert_one({
        "email": req.email,
        "otp": otp,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        "used": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    logger.info(f"OTP for {req.email}: {otp}")

    # Send OTP via Resend email
    email_sent = False
    if resend.api_key:
        try:
            html_content = f"""
            <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;">
                <h2 style="margin:0 0 8px;color:#0A0A0A;">DailyAssist</h2>
                <p style="color:#52525B;margin:0 0 20px;">Use this code to sign in:</p>
                <div style="background:#F5F0FF;border-radius:10px;padding:16px;text-align:center;font-size:28px;font-weight:800;letter-spacing:6px;color:#0A0A0A;">{otp}</div>
                <p style="color:#52525B;margin:20px 0 4px;font-size:13px;">This code expires in 10 minutes. If you didn&apos;t request this, please ignore this email.</p>
                <p style="color:#A0A0A0;margin:24px 0 0;font-size:11px;">DailyAssist — Tasks &amp; expenses, made simple.</p>
            </div>
            """
            text_content = (
                f"DailyAssist sign-in code: {otp}\n\n"
                f"This code expires in 10 minutes. "
                f"If you didn't request this, please ignore this email.\n\n"
                f"— DailyAssist"
            )
            params = {
                "from": SENDER_EMAIL,
                "to": [req.email],
                "subject": "Your DailyAssist sign-in code",
                "html": html_content,
                "text": text_content,
                "reply_to": "noreply@bgconnect.in",
            }
            response = await asyncio.to_thread(resend.Emails.send, params)
            email_sent = True
            logger.info(f"Email sent to {req.email} | resend_id={response.get('id') if isinstance(response, dict) else response}")
        except Exception as e:
            logger.error(f"Failed to send email to {req.email}: {type(e).__name__}: {e}")

    return {
        "message": "OTP sent successfully",
        "email_sent": email_sent,
        "dev_otp": otp if not email_sent else None,
    }


@api_router.post("/auth/verify-otp")
async def verify_otp(req: VerifyOTPRequest):
    otp_doc = await db.otp_codes.find_one(
        {"email": req.email, "otp": req.otp, "used": False}, {"_id": 0}
    )
    if not otp_doc:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    # Check expiry (10 minutes)
    expires_at = otp_doc.get("expires_at", "")
    if expires_at:
        exp_dt = datetime.fromisoformat(expires_at) if isinstance(expires_at, str) else expires_at
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
        if exp_dt < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="OTP has expired. Please request a new one.")
    await db.otp_codes.update_one(
        {"email": req.email, "otp": req.otp}, {"$set": {"used": True}}
    )
    user = await db.users.find_one({"email": req.email}, {"_id": 0})
    is_new_user = user is None
    if not user:
        user_id = f"user_{uuid.uuid4().hex[:12]}"
        user = {
            "user_id": user_id,
            "email": req.email,
            "name": req.email.split("@")[0],
            "short_name": "",
            "picture": "",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await db.users.insert_one(user)
        user = await db.users.find_one({"user_id": user_id}, {"_id": 0})
        # Link pending invitations to this user (don't auto-accept)
        pending = await db.invitations.find(
            {"to_email": req.email, "status": "pending"}, {"_id": 0}
        ).to_list(100)
        for inv in pending:
            await db.invitations.update_one(
                {"invitation_id": inv["invitation_id"]},
                {"$set": {"to_user_id": user_id}}
            )
        # Notify admin of new signup (best-effort)
        if resend.api_key:
            try:
                await asyncio.to_thread(resend.Emails.send, {
                    "from": SENDER_EMAIL,
                    "to": ["guptabhupen@gmail.com"],
                    "subject": f"New User Added: {req.email}",
                    "html": f"<p>A new user has signed up on DailyAssist.</p><p><b>Email:</b> {req.email}</p><p><b>User ID:</b> {user_id}</p><p><b>Time:</b> {datetime.now(timezone.utc).isoformat()}</p>",
                })
                logger.info(f"New-user notification sent for {req.email}")
            except Exception as e:
                logger.error(f"Failed to send new-user email: {e}")

    session_token = f"session_{uuid.uuid4().hex}"
    await db.user_sessions.insert_one({
        "user_id": user["user_id"],
        "session_token": session_token,
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"session_token": session_token, "user": serialize_doc(user), "is_new_user": is_new_user}


@api_router.get("/auth/me")
async def get_me(request: Request):
    user = await get_current_user(request)
    return serialize_doc(user)


@api_router.post("/auth/logout")
async def logout(request: Request):
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1]
        await db.user_sessions.delete_one({"session_token": token})
    return {"message": "Logged out"}


@api_router.put("/auth/profile")
async def update_profile(req: UpdateProfileRequest, request: Request):
    user = await get_current_user(request)
    await db.users.update_one(
        {"user_id": user["user_id"]},
        {"$set": {"short_name": req.short_name}}
    )
    updated = await db.users.find_one({"user_id": user["user_id"]}, {"_id": 0})
    return serialize_doc(updated)


# ─── User Preferences ────────────────────────────────────────────────────────
class SavePrefsRequest(BaseModel):
    prefs: dict

@api_router.get("/preferences")
async def get_preferences(request: Request):
    user = await get_current_user(request)
    doc = await db.user_preferences.find_one({"user_id": user["user_id"]}, {"_id": 0})
    return doc.get("prefs", {}) if doc else {}

@api_router.put("/preferences")
async def save_preferences(req: SavePrefsRequest, request: Request):
    user = await get_current_user(request)
    await db.user_preferences.update_one(
        {"user_id": user["user_id"]},
        {"$set": {"user_id": user["user_id"], "prefs": req.prefs}},
        upsert=True,
    )
    return req.prefs


# ─── Task Routes ──────────────────────────────────────────────────────────────
@api_router.get("/tasks")
async def get_tasks(request: Request, status: str = "pending", sort: str = "asc", search: str = "", filter: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    connections = await get_connections(user_id)
    task_conn_ids = [c["user_id"] for c in connections if c["scope"] in ("task", "both")]

    # Groups user belongs to that include tasks scope (include inactive for visibility of past items)
    all_groups = await get_user_groups(user_id, active_only=False, accepted_only=True)
    task_groups = [g for g in all_groups if g.get("scope") in ("tasks", "both")]
    task_group_assigns = [f"group:{g['group_id']}" for g in task_groups]

    or_clauses: list = [
        {"created_by": user_id},
        {"assigned_to": user_id},
        {"assigned_to": "common", "created_by": {"$in": task_conn_ids}},
    ]
    if task_group_assigns:
        or_clauses.append({"assigned_to": {"$in": task_group_assigns}})
    query_filter: dict = {"$or": or_clauses}

    # Apply assignment filter
    if filter == "self":
        query_filter = {"$and": [query_filter, {"assigned_to": "self", "created_by": user_id}]}
    elif filter == "common":
        query_filter = {"$and": [query_filter, {"assigned_to": "common"}]}
    elif filter and filter.startswith("group:"):
        query_filter = {"$and": [query_filter, {"assigned_to": filter}]}
    elif filter and filter not in ("", "all"):
        query_filter = {
            "$or": [
                {"assigned_to": filter, "created_by": user_id},
                {"assigned_to": user_id, "created_by": filter},
                {"assigned_to": filter, "created_by": {"$in": task_conn_ids}},
            ]
        }

    if search:
        query_filter = {"$and": [query_filter, {"text": {"$regex": search, "$options": "i"}}]}
    else:
        query_filter = {"$and": [query_filter, {"status": status}]}

    sort_dir = 1 if sort == "asc" else -1
    tasks = await db.tasks.find(query_filter, {"_id": 0}).sort("created_at", sort_dir).to_list(500)
    return [serialize_doc(t) for t in tasks]


@api_router.post("/tasks")
async def create_task(req: CreateTaskRequest, request: Request):
    user = await get_current_user(request)
    user_name = user.get("short_name") or user.get("name", "")
    assigned_to = req.assigned_to
    assigned_to_name = user_name

    if assigned_to.startswith("group:"):
        group_id = assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": group_id, "status": "active"}, {"_id": 0})
        if not grp or grp.get("scope") not in ("tasks", "both"):
            raise HTTPException(status_code=400, detail="Invalid or inactive group")
        # Must be owner or accepted member
        is_member = grp["owner_id"] == user["user_id"] or any(
            m.get("user_id") == user["user_id"] and m.get("accepted") for m in grp.get("members", [])
        )
        if not is_member:
            raise HTTPException(status_code=403, detail="Not a member of this group")
        assigned_to_name = grp.get("name", "Group")
    elif assigned_to not in ("self", "common"):
        a_user = await db.users.find_one({"user_id": assigned_to}, {"_id": 0})
        if a_user:
            assigned_to_name = a_user.get("short_name") or a_user.get("name", "")
    elif assigned_to == "common":
        assigned_to_name = "Common"

    task = {
        "task_id": f"task_{uuid.uuid4().hex[:12]}",
        "text": req.text.strip(),
        "status": "pending",
        "created_by": user["user_id"],
        "created_by_name": user_name,
        "assigned_to": assigned_to,
        "assigned_to_name": assigned_to_name,
        "due_date": req.due_date,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
        "completed_by": None,
        "completed_by_name": None,
    }
    await db.tasks.insert_one(task)
    return serialize_doc(await db.tasks.find_one({"task_id": task["task_id"]}, {"_id": 0}))


@api_router.delete("/tasks/completed/clear-before")
async def clear_completed_before(request: Request, before: str):
    """Delete completed tasks (where current user is creator) with completed_at < before (YYYY-MM-DD)."""
    user = await get_current_user(request)
    try:
        # Inclusive of the selected date: we delete strictly before (i.e. up to but not including).
        # Treat 'before' as date; cutoff is end-of-day of `before` so anything completed ON that day is deleted too.
        dt = datetime.strptime(before, "%Y-%m-%d")
        # end of that day at 23:59:59
        cutoff = (dt + timedelta(days=1)).strftime("%Y-%m-%d") + "T00:00:00"
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, expected YYYY-MM-DD")
    result = await db.tasks.delete_many({
        "created_by": user["user_id"],
        "status": "completed",
        "completed_at": {"$lt": cutoff},
    })
    return {"deleted": result.deleted_count, "before": before}


@api_router.put("/tasks/complete")
async def complete_tasks(req: BulkCompleteRequest, request: Request):
    user = await get_current_user(request)
    user_name = user.get("short_name") or user.get("name", "")
    now = datetime.now(timezone.utc).isoformat()
    result = await db.tasks.update_many(
        {"task_id": {"$in": req.task_ids}, "status": "pending"},
        {"$set": {
            "status": "completed",
            "completed_at": now,
            "completed_by": user["user_id"],
            "completed_by_name": user_name,
        }}
    )
    return {"updated": result.modified_count}


async def _resolve_assigned_to(user, assigned_to: str) -> str:
    """Validate target assigned_to and return display name."""
    if assigned_to == "self":
        return user.get("short_name") or user.get("name", "")
    if assigned_to.startswith("group:"):
        gid = assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": gid, "status": "active"}, {"_id": 0})
        if not grp:
            raise HTTPException(status_code=400, detail="Invalid or inactive group")
        is_member = grp["owner_id"] == user["user_id"] or any(
            m.get("user_id") == user["user_id"] and m.get("accepted") for m in grp.get("members", [])
        )
        if not is_member:
            raise HTTPException(status_code=403, detail="Not a member of this group")
        return grp.get("name", "Group")
    a_user = await db.users.find_one({"user_id": assigned_to}, {"_id": 0})
    if a_user:
        return a_user.get("short_name") or a_user.get("name", "")
    raise HTTPException(status_code=400, detail="Invalid assignee")


@api_router.put("/tasks/{task_id}/move")
async def move_task(task_id: str, req: AssignToRequest, request: Request):
    user = await get_current_user(request)
    task = await db.tasks.find_one({"task_id": task_id}, {"_id": 0})
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["created_by"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only creator can move tasks")
    name = await _resolve_assigned_to(user, req.assigned_to)
    if req.assigned_to.startswith("group:"):
        gid = req.assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": gid}, {"_id": 0})
        if grp and grp.get("scope") not in ("tasks", "both"):
            raise HTTPException(status_code=400, detail="Group does not include tasks")
    await db.tasks.update_one(
        {"task_id": task_id},
        {"$set": {"assigned_to": req.assigned_to, "assigned_to_name": name}}
    )
    return serialize_doc(await db.tasks.find_one({"task_id": task_id}, {"_id": 0}))


@api_router.post("/tasks/{task_id}/copy")
async def copy_task(task_id: str, req: AssignToRequest, request: Request):
    user = await get_current_user(request)
    task = await db.tasks.find_one({"task_id": task_id}, {"_id": 0})
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["created_by"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only creator can copy tasks")
    name = await _resolve_assigned_to(user, req.assigned_to)
    if req.assigned_to.startswith("group:"):
        gid = req.assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": gid}, {"_id": 0})
        if grp and grp.get("scope") not in ("tasks", "both"):
            raise HTTPException(status_code=400, detail="Group does not include tasks")
    new_task = {
        **{k: v for k, v in task.items() if k != "_id"},
        "task_id": f"task_{uuid.uuid4().hex[:12]}",
        "status": "pending",
        "completed_at": None,
        "completed_by": None,
        "completed_by_name": None,
        "assigned_to": req.assigned_to,
        "assigned_to_name": name,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.tasks.insert_one(new_task)
    return serialize_doc(await db.tasks.find_one({"task_id": new_task["task_id"]}, {"_id": 0}))


# ─── Expense Routes ──────────────────────────────────────────────────────────
@api_router.get("/expenses")
async def get_expenses(request: Request, status: str = "pending", sort: str = "desc", search: str = "", filter: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    connections = await get_connections(user_id)
    exp_conn_ids = [c["user_id"] for c in connections if c["scope"] in ("expense", "both")]

    # Groups with expenses scope (include inactive for visibility)
    all_groups = await get_user_groups(user_id, active_only=False, accepted_only=True)
    exp_groups = [g for g in all_groups if g.get("scope") in ("expenses", "both")]
    exp_group_assigns = [f"group:{g['group_id']}" for g in exp_groups]

    or_clauses: list = [
        {"created_by": user_id},
        {"assigned_to": user_id},
    ]
    if exp_group_assigns:
        or_clauses.append({"assigned_to": {"$in": exp_group_assigns}})
    query_filter: dict = {"$or": or_clauses}

    # Apply assignment filter
    if filter == "self":
        query_filter = {"$and": [query_filter, {"assigned_to": "self", "created_by": user_id}]}
    elif filter and filter.startswith("group:"):
        query_filter = {"$and": [query_filter, {"assigned_to": filter}]}
    elif filter and filter not in ("", "all"):
        query_filter = {
            "$or": [
                {"assigned_to": filter, "created_by": user_id},
                {"assigned_to": user_id, "created_by": filter},
            ]
        }

    if search:
        query_filter = {"$and": [
            query_filter,
            {"$or": [
                {"purpose": {"$regex": search, "$options": "i"}},
                {"amount_str": {"$regex": search, "$options": "i"}},
            ]}
        ]}
    else:
        query_filter = {"$and": [query_filter, {"status": status}]}

    sort_dir = 1 if sort == "asc" else -1
    expenses = await db.expenses.find(query_filter, {"_id": 0}).sort("created_at", sort_dir).to_list(500)
    return [serialize_doc(e) for e in expenses]


@api_router.post("/expenses")
async def create_expense(req: CreateExpenseRequest, request: Request):
    user = await get_current_user(request)
    user_name = user.get("short_name") or user.get("name", "")
    text = req.text.strip()

    # Parse "250 food" format
    match = re.match(r'^(\d+(?:\.\d+)?)\s+(.*)', text)
    if not match:
        raise HTTPException(status_code=400, detail="Format: amount purpose (e.g., '250 food')")
    amount = float(match.group(1))
    purpose = match.group(2).strip()

    assigned_to = req.assigned_to
    assigned_to_name = user_name
    if assigned_to.startswith("group:"):
        group_id = assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": group_id, "status": "active"}, {"_id": 0})
        if not grp or grp.get("scope") not in ("expenses", "both"):
            raise HTTPException(status_code=400, detail="Invalid or inactive group")
        is_member = grp["owner_id"] == user["user_id"] or any(
            m.get("user_id") == user["user_id"] and m.get("accepted") for m in grp.get("members", [])
        )
        if not is_member:
            raise HTTPException(status_code=403, detail="Not a member of this group")
        assigned_to_name = grp.get("name", "Group")
    elif assigned_to not in ("self",):
        a_user = await db.users.find_one({"user_id": assigned_to}, {"_id": 0})
        if a_user:
            assigned_to_name = a_user.get("short_name") or a_user.get("name", "")

    expense = {
        "expense_id": f"exp_{uuid.uuid4().hex[:12]}",
        "amount": amount,
        "amount_str": str(amount),
        "purpose": purpose,
        "text": text,
        "status": "pending",
        "created_by": user["user_id"],
        "created_by_name": user_name,
        "assigned_to": assigned_to,
        "assigned_to_name": assigned_to_name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": None,
    }
    await db.expenses.insert_one(expense)
    return serialize_doc(await db.expenses.find_one({"expense_id": expense["expense_id"]}, {"_id": 0}))


@api_router.put("/expenses/toggle")
async def toggle_expenses(req: ToggleExpenseRequest, request: Request):
    user = await get_current_user(request)
    now = datetime.now(timezone.utc).isoformat()
    for eid in req.expense_ids:
        exp = await db.expenses.find_one({"expense_id": eid}, {"_id": 0})
        if exp:
            new_status = "updated" if exp["status"] == "pending" else "pending"
            await db.expenses.update_one(
                {"expense_id": eid},
                {"$set": {"status": new_status, "updated_at": now if new_status == "updated" else None}}
            )
    return {"updated": len(req.expense_ids)}


@api_router.put("/expenses/{expense_id}/move")
async def move_expense(expense_id: str, req: AssignToRequest, request: Request):
    user = await get_current_user(request)
    exp = await db.expenses.find_one({"expense_id": expense_id}, {"_id": 0})
    if not exp:
        raise HTTPException(status_code=404, detail="Expense not found")
    if exp["created_by"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only creator can move expenses")
    name = await _resolve_assigned_to(user, req.assigned_to)
    if req.assigned_to.startswith("group:"):
        gid = req.assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": gid}, {"_id": 0})
        if grp and grp.get("scope") not in ("expenses", "both"):
            raise HTTPException(status_code=400, detail="Group does not include expenses")
    await db.expenses.update_one(
        {"expense_id": expense_id},
        {"$set": {"assigned_to": req.assigned_to, "assigned_to_name": name}}
    )
    return serialize_doc(await db.expenses.find_one({"expense_id": expense_id}, {"_id": 0}))


@api_router.post("/expenses/{expense_id}/copy")
async def copy_expense(expense_id: str, req: AssignToRequest, request: Request):
    user = await get_current_user(request)
    exp = await db.expenses.find_one({"expense_id": expense_id}, {"_id": 0})
    if not exp:
        raise HTTPException(status_code=404, detail="Expense not found")
    if exp["created_by"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only creator can copy expenses")
    name = await _resolve_assigned_to(user, req.assigned_to)
    if req.assigned_to.startswith("group:"):
        gid = req.assigned_to.split(":", 1)[1]
        grp = await db.groups.find_one({"group_id": gid}, {"_id": 0})
        if grp and grp.get("scope") not in ("expenses", "both"):
            raise HTTPException(status_code=400, detail="Group does not include expenses")
    new_exp = {
        **{k: v for k, v in exp.items() if k != "_id"},
        "expense_id": f"exp_{uuid.uuid4().hex[:12]}",
        "status": "pending",
        "updated_at": None,
        "assigned_to": req.assigned_to,
        "assigned_to_name": name,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.expenses.insert_one(new_exp)
    return serialize_doc(await db.expenses.find_one({"expense_id": new_exp["expense_id"]}, {"_id": 0}))


# ─── Invitation Routes ───────────────────────────────────────────────────────
@api_router.post("/invitations")
async def create_invitation(req: CreateInvitationRequest, request: Request):
    user = await get_current_user(request)
    if req.to_email == user["email"]:
        raise HTTPException(status_code=400, detail="Cannot invite yourself")
    existing = await db.invitations.find_one(
        {"from_user_id": user["user_id"], "to_email": req.to_email, "status": {"$in": ["pending", "accepted"]}},
        {"_id": 0}
    )
    if existing:
        raise HTTPException(status_code=400, detail="Invitation already exists")

    to_user = await db.users.find_one({"email": req.to_email}, {"_id": 0})
    invitation = {
        "invitation_id": f"inv_{uuid.uuid4().hex[:12]}",
        "from_user_id": user["user_id"],
        "from_user_name": user.get("short_name") or user.get("name", ""),
        "from_user_email": user["email"],
        "to_email": req.to_email,
        "to_user_id": to_user["user_id"] if to_user else None,
        "access_type": req.access_type,
        "scope": req.scope,
        "group_ids": req.group_ids or [],
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.invitations.insert_one(invitation)
    return serialize_doc(await db.invitations.find_one({"invitation_id": invitation["invitation_id"]}, {"_id": 0}))


@api_router.get("/invitations")
async def get_invitations(request: Request):
    user = await get_current_user(request)
    received = await db.invitations.find(
        {"$or": [{"to_email": user["email"]}, {"to_user_id": user["user_id"]}], "status": "pending"},
        {"_id": 0}
    ).to_list(100)
    sent = await db.invitations.find(
        {"from_user_id": user["user_id"]},
        {"_id": 0}
    ).to_list(100)
    return {
        "received": [serialize_doc(r) for r in received],
        "sent": [serialize_doc(s) for s in sent],
    }


@api_router.put("/invitations/{invitation_id}/respond")
async def respond_invitation(invitation_id: str, req: RespondInvitationRequest, request: Request):
    user = await get_current_user(request)
    inv = await db.invitations.find_one({"invitation_id": invitation_id}, {"_id": 0})
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if inv.get("to_email") != user["email"] and inv.get("to_user_id") != user["user_id"]:
        raise HTTPException(status_code=403, detail="Not your invitation")
    new_status = "accepted" if req.action == "accept" else "rejected"
    await db.invitations.update_one(
        {"invitation_id": invitation_id},
        {"$set": {"status": new_status, "to_user_id": user["user_id"]}}
    )
    # On accept, auto-add user to invitation's groups (auto-accepted, owner-of-group must be inv sender)
    if new_status == "accepted":
        gids = inv.get("group_ids") or []
        for gid in gids:
            grp = await db.groups.find_one({"group_id": gid}, {"_id": 0})
            if not grp or grp.get("status") != "active":
                continue
            if grp["owner_id"] != inv["from_user_id"]:
                continue
            existing = next((m for m in grp.get("members", []) if m.get("user_id") == user["user_id"]), None)
            if existing:
                # Mark accepted if not already
                if not existing.get("accepted"):
                    await db.groups.update_one(
                        {"group_id": gid, "members.user_id": user["user_id"]},
                        {"$set": {"members.$.accepted": True, "members.$.joined_at": datetime.now(timezone.utc).isoformat()}}
                    )
                continue
            await db.groups.update_one(
                {"group_id": gid},
                {"$push": {"members": {
                    "user_id": user["user_id"],
                    "email": user.get("email", ""),
                    "name": user.get("short_name") or user.get("name", ""),
                    "accepted": True,
                    "joined_at": datetime.now(timezone.utc).isoformat(),
                    "invited_at": inv.get("created_at"),
                }}}
            )
    return {"status": new_status}


@api_router.get("/connections")
async def get_connections_route(request: Request):
    user = await get_current_user(request)
    conns = await get_connections(user["user_id"])
    return conns


# ─── Search Route ─────────────────────────────────────────────────────────────
@api_router.get("/search")
async def search_all(request: Request, q: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    if not q:
        return {"tasks": [], "expenses": []}

    connections = await get_connections(user_id)
    all_ids = [user_id] + [c["user_id"] for c in connections]

    tasks = await db.tasks.find(
        {"$and": [
            {"$or": [{"created_by": {"$in": all_ids}}, {"assigned_to": user_id}, {"assigned_to": "common"}]},
            {"text": {"$regex": q, "$options": "i"}}
        ]},
        {"_id": 0}
    ).sort("created_at", -1).to_list(100)

    expenses = await db.expenses.find(
        {"$and": [
            {"$or": [{"created_by": {"$in": all_ids}}, {"assigned_to": user_id}]},
            {"$or": [
                {"purpose": {"$regex": q, "$options": "i"}},
                {"amount_str": {"$regex": q, "$options": "i"}},
            ]}
        ]},
        {"_id": 0}
    ).sort("created_at", -1).to_list(100)

    return {
        "tasks": [serialize_doc(t) for t in tasks],
        "expenses": [serialize_doc(e) for e in expenses],
    }


# ─── Backup Helpers ───────────────────────────────────────────────────────────
BACKUP_VERSION = 1

def derive_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=480000)
    return kdf.derive(password.encode('utf-8'))

def encrypt_backup(data: dict, password: str) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = derive_key(password, salt)
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, payload, None)
    # Pack: version(1) + salt(16) + nonce(12) + ciphertext
    header = BACKUP_VERSION.to_bytes(2, 'big')
    return base64.b64encode(header + salt + nonce + ct).decode('ascii')

def decrypt_backup(blob: str, password: str) -> dict:
    raw = base64.b64decode(blob)
    version = int.from_bytes(raw[:2], 'big')
    salt = raw[2:18]
    nonce = raw[18:30]
    ct = raw[30:]
    key = derive_key(password, salt)
    aesgcm = AESGCM(key)
    try:
        plaintext = aesgcm.decrypt(nonce, ct, None)
    except Exception:
        raise HTTPException(status_code=400, detail="Wrong password or corrupted backup")
    return json.loads(plaintext.decode('utf-8'))


# ─── Backup Models ────────────────────────────────────────────────────────────
class CreateBackupRequest(BaseModel):
    password: str

class RestoreBackupRequest(BaseModel):
    password: str
    blob: str


# ─── Backup Routes (Local file) ───────────────────────────────────────────────
@api_router.post("/backup/create")
async def create_backup(req: CreateBackupRequest, request: Request):
    user = await get_current_user(request)
    uid = user["user_id"]
    if len(req.password) < 4:
        raise HTTPException(status_code=400, detail="Password must be at least 4 characters")

    tasks = await db.tasks.find(
        {"$or": [{"created_by": uid}, {"assigned_to": uid}]}, {"_id": 0}
    ).to_list(10000)
    expenses = await db.expenses.find(
        {"$or": [{"created_by": uid}, {"assigned_to": uid}]}, {"_id": 0}
    ).to_list(10000)
    invitations_sent = await db.invitations.find({"from_user_id": uid}, {"_id": 0}).to_list(1000)
    invitations_recv = await db.invitations.find(
        {"$or": [{"to_email": user["email"]}, {"to_user_id": uid}]}, {"_id": 0}
    ).to_list(1000)
    groups_owned = await db.groups.find({"owner_id": uid}, {"_id": 0}).to_list(1000)
    groups_member = await db.groups.find(
        {"owner_id": {"$ne": uid}, "members.user_id": uid}, {"_id": 0}
    ).to_list(1000)

    prefs_doc = await db.user_preferences.find_one({"user_id": uid}, {"_id": 0})
    user_prefs = prefs_doc.get("prefs", {}) if prefs_doc else {}

    backup_data = {
        "version": BACKUP_VERSION,
        "app": "DailyAssist",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "user": serialize_doc(user),
        "tasks": [serialize_doc(t) for t in tasks],
        "expenses": [serialize_doc(e) for e in expenses],
        "invitations_sent": [serialize_doc(i) for i in invitations_sent],
        "invitations_received": [serialize_doc(i) for i in invitations_recv],
        "groups_owned": [serialize_doc(g) for g in groups_owned],
        "groups_member": [serialize_doc(g) for g in groups_member],
        "preferences": user_prefs,
    }

    encrypted = encrypt_backup(backup_data, req.password)
    size_kb = round(len(encrypted) / 1024, 1)

    logger.info(f"Backup created for {uid}: ({size_kb}KB)")
    return {
        "blob": encrypted,
        "size_kb": size_kb,
        "task_count": len(tasks),
        "expense_count": len(expenses),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


@api_router.post("/backup/restore")
async def restore_backup(req: RestoreBackupRequest, request: Request):
    user = await get_current_user(request)
    uid = user["user_id"]

    data = decrypt_backup(req.blob, req.password)

    await db.tasks.delete_many({"$or": [{"created_by": uid}, {"assigned_to": uid}]})
    await db.expenses.delete_many({"$or": [{"created_by": uid}, {"assigned_to": uid}]})

    if data.get("tasks"):
        await db.tasks.insert_many([{**t, "_restored": True} for t in data["tasks"]])
    if data.get("expenses"):
        await db.expenses.insert_many([{**e, "_restored": True} for e in data["expenses"]])

    # Restore owned groups
    if data.get("groups_owned"):
        for g in data["groups_owned"]:
            g2 = dict(g); g2["_restored"] = True
            await db.groups.update_one({"group_id": g["group_id"]}, {"$set": g2}, upsert=True)

    if data.get("preferences"):
        await db.user_preferences.update_one(
            {"user_id": uid}, {"$set": {"user_id": uid, "prefs": data["preferences"]}}, upsert=True
        )

    logger.info(f"Backup restored for {uid}")
    return {
        "message": "Backup restored successfully",
        "tasks_restored": len(data.get("tasks", [])),
        "expenses_restored": len(data.get("expenses", [])),
        "groups_restored": len(data.get("groups_owned", [])),
        "preferences_restored": bool(data.get("preferences")),
    }


# ─── Groups Models ────────────────────────────────────────────────────────────
class CreateGroupRequest(BaseModel):
    name: str
    access_type: str  # 'full' | 'view'
    scope: str  # 'tasks' | 'expenses' | 'both'
    member_user_ids: List[str] = []

class GroupMemberRequest(BaseModel):
    user_id: str

class GroupUpdateRequest(BaseModel):
    name: Optional[str] = None
    access_type: Optional[str] = None
    scope: Optional[str] = None


# ─── Groups Routes ────────────────────────────────────────────────────────────
def _valid_access(v: str) -> bool:
    return v in ("full", "view")

def _valid_scope(v: str) -> bool:
    return v in ("tasks", "expenses", "both")


async def _build_member(user_id: str) -> Optional[dict]:
    u = await db.users.find_one({"user_id": user_id}, {"_id": 0})
    if not u:
        return None
    return {
        "user_id": user_id,
        "email": u.get("email", ""),
        "name": u.get("short_name") or u.get("name", ""),
        "accepted": False,
        "joined_at": None,
        "invited_at": datetime.now(timezone.utc).isoformat(),
    }


@api_router.post("/groups")
async def create_group(req: CreateGroupRequest, request: Request):
    user = await get_current_user(request)
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Group name required")
    if not _valid_access(req.access_type):
        raise HTTPException(status_code=400, detail="Invalid access_type")
    if not _valid_scope(req.scope):
        raise HTTPException(status_code=400, detail="Invalid scope")

    # Only allow inviting accepted connections (invitees)
    conn_ids = {c["user_id"] for c in await get_connections(user["user_id"])}
    members = []
    for uid in req.member_user_ids:
        if uid == user["user_id"]:
            continue
        if uid not in conn_ids:
            continue
        m = await _build_member(uid)
        if m:
            members.append(m)

    group = {
        "group_id": f"grp_{uuid.uuid4().hex[:12]}",
        "name": name,
        "owner_id": user["user_id"],
        "owner_name": user.get("short_name") or user.get("name", ""),
        "access_type": req.access_type,
        "scope": req.scope,
        "members": members,
        "status": "active",  # 'active' | 'inactive'
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.groups.insert_one(group)
    return serialize_doc(await db.groups.find_one({"group_id": group["group_id"]}, {"_id": 0}))


@api_router.get("/groups")
async def list_groups(request: Request):
    """Return groups organized by role and status."""
    user = await get_current_user(request)
    uid = user["user_id"]
    owned = await db.groups.find({"owner_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(500)
    member_docs = await db.groups.find(
        {"owner_id": {"$ne": uid}, "members.user_id": uid}, {"_id": 0}
    ).sort("created_at", -1).to_list(500)

    joined, pending = [], []
    for g in member_docs:
        my = next((m for m in g.get("members", []) if m.get("user_id") == uid), None)
        if my and my.get("accepted"):
            joined.append(g)
        elif my:
            pending.append(g)

    return {
        "owned": [serialize_doc(g) for g in owned],
        "joined": [serialize_doc(g) for g in joined],
        "pending": [serialize_doc(g) for g in pending],
    }


@api_router.get("/groups/active")
async def list_active_groups(request: Request):
    """Compact list for Assignee dropdown & filter."""
    user = await get_current_user(request)
    groups = await get_user_groups(user["user_id"], active_only=True, accepted_only=True)
    return [
        {
            "group_id": g["group_id"],
            "name": g["name"],
            "scope": g["scope"],
            "access_type": g["access_type"],
            "is_owner": g["owner_id"] == user["user_id"],
        }
        for g in groups
    ]


@api_router.put("/groups/{group_id}/members/add")
async def add_group_member(group_id: str, req: GroupMemberRequest, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp["owner_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only owner can add members")
    if grp.get("status") != "active":
        raise HTTPException(status_code=400, detail="Group is inactive")
    existing_ids = {m["user_id"] for m in grp.get("members", [])}
    if req.user_id in existing_ids or req.user_id == user["user_id"]:
        raise HTTPException(status_code=400, detail="User already in group")
    conn_ids = {c["user_id"] for c in await get_connections(user["user_id"])}
    if req.user_id not in conn_ids:
        raise HTTPException(status_code=400, detail="Can only add accepted connections")
    m = await _build_member(req.user_id)
    if not m:
        raise HTTPException(status_code=404, detail="User not found")
    await db.groups.update_one({"group_id": group_id}, {"$push": {"members": m}})
    return serialize_doc(await db.groups.find_one({"group_id": group_id}, {"_id": 0}))


@api_router.put("/groups/{group_id}/members/remove")
async def remove_group_member(group_id: str, req: GroupMemberRequest, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp["owner_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only owner can remove members")
    await db.groups.update_one(
        {"group_id": group_id},
        {"$pull": {"members": {"user_id": req.user_id}}}
    )
    return serialize_doc(await db.groups.find_one({"group_id": group_id}, {"_id": 0}))


@api_router.put("/groups/{group_id}/accept")
async def accept_group(group_id: str, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp.get("status") != "active":
        raise HTTPException(status_code=400, detail="Group is inactive")
    member = next((m for m in grp.get("members", []) if m.get("user_id") == user["user_id"]), None)
    if not member:
        raise HTTPException(status_code=403, detail="Not invited to this group")
    await db.groups.update_one(
        {"group_id": group_id, "members.user_id": user["user_id"]},
        {"$set": {
            "members.$.accepted": True,
            "members.$.joined_at": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return serialize_doc(await db.groups.find_one({"group_id": group_id}, {"_id": 0}))


@api_router.put("/groups/{group_id}/reject")
async def reject_group(group_id: str, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    await db.groups.update_one(
        {"group_id": group_id},
        {"$pull": {"members": {"user_id": user["user_id"]}}}
    )
    return {"status": "rejected"}


@api_router.put("/groups/{group_id}/leave")
async def leave_group(group_id: str, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp["owner_id"] == user["user_id"]:
        raise HTTPException(status_code=400, detail="Owner cannot leave. Discontinue the group instead.")
    await db.groups.update_one(
        {"group_id": group_id},
        {"$pull": {"members": {"user_id": user["user_id"]}}}
    )
    return {"status": "left"}


@api_router.put("/groups/{group_id}/discontinue")
async def discontinue_group(group_id: str, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp["owner_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only owner can discontinue")
    await db.groups.update_one(
        {"group_id": group_id},
        {"$set": {"status": "inactive", "inactive_at": datetime.now(timezone.utc).isoformat()}}
    )
    return {"status": "inactive"}


@api_router.put("/groups/{group_id}")
async def update_group(group_id: str, req: GroupUpdateRequest, request: Request):
    user = await get_current_user(request)
    grp = await db.groups.find_one({"group_id": group_id}, {"_id": 0})
    if not grp:
        raise HTTPException(status_code=404, detail="Group not found")
    if grp["owner_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only owner can edit")
    update: dict = {}
    if req.name is not None and req.name.strip():
        update["name"] = req.name.strip()
    if req.access_type is not None:
        if not _valid_access(req.access_type):
            raise HTTPException(status_code=400, detail="Invalid access_type")
        update["access_type"] = req.access_type
    if req.scope is not None:
        if not _valid_scope(req.scope):
            raise HTTPException(status_code=400, detail="Invalid scope")
        update["scope"] = req.scope
    if update:
        await db.groups.update_one({"group_id": group_id}, {"$set": update})
    return serialize_doc(await db.groups.find_one({"group_id": group_id}, {"_id": 0}))


# ─── App Config ───────────────────────────────────────────────────────────────
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
