"""DailyAssist FastAPI app entrypoint.

The codebase is split into focused modules:

* core.py            \u2014 db client + shared auth/permission helpers
* encryption.py      \u2014 AES-GCM backup encryption
* routers/groups.py  \u2014 /groups endpoints
* routers/backup.py  \u2014 /backup endpoints

The remaining routes (auth, users, tasks, expenses, invitations, search) live
inline below; they share the same `/api` prefix via `api_router`.
"""
from fastapi import FastAPI, APIRouter, HTTPException, Request
from starlette.middleware.cors import CORSMiddleware
import os
import uuid
import random
import re
import asyncio
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime, timezone, timedelta
import resend

from core import db, client, logger, get_current_user, get_user_groups, get_connections, serialize_doc
from routers import groups as groups_router
from routers import backup as backup_router

# Resend email setup
resend.api_key = os.environ.get('RESEND_API_KEY', '')
SENDER_EMAIL = os.environ.get('SENDER_EMAIL', 'onboarding@resend.dev')

app = FastAPI()
api_router = APIRouter(prefix="/api")


# \u2500\u2500\u2500 Models \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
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

class SavePrefsRequest(BaseModel):
    prefs: dict


# \u2500\u2500\u2500 Auth Routes \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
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

    email_sent = False
    if resend.api_key:
        try:
            html_content = f"""
            <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;">
                <h2 style="margin:0 0 8px;color:#0A0A0A;">DailyAssist</h2>
                <p style="color:#52525B;margin:0 0 20px;">Use this code to sign in:</p>
                <div style="background:#F5F0FF;border-radius:10px;padding:16px;text-align:center;font-size:28px;font-weight:800;letter-spacing:6px;color:#0A0A0A;">{otp}</div>
                <p style="color:#52525B;margin:20px 0 4px;font-size:13px;">This code expires in 10 minutes. If you didn&apos;t request this, please ignore this email.</p>
                <p style="color:#A0A0A0;margin:24px 0 0;font-size:11px;">DailyAssist \u2014 Tasks &amp; expenses, made simple.</p>
            </div>
            """
            text_content = (
                f"DailyAssist sign-in code: {otp}\n\n"
                f"This code expires in 10 minutes. "
                f"If you didn't request this, please ignore this email.\n\n"
                f"\u2014 DailyAssist"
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


# \u2500\u2500\u2500 User Preferences \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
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


# \u2500\u2500\u2500 Task Routes \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
@api_router.get("/tasks")
async def get_tasks(request: Request, status: str = "pending", sort: str = "asc", search: str = "", filter: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    connections = await get_connections(user_id)
    task_conn_ids = [c["user_id"] for c in connections if c["scope"] in ("task", "both")]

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
    tasks = await db.tasks.find(query_filter, {"_id": 0}).to_list(500)

    # Sort: prioritize due_date for pending listings, completed_at for completed.
    # - Tasks with a due_date come first, sorted by date (asc/desc).
    # - Tasks without a due_date fall to the end, sorted by created_at as tiebreaker.
    if status == "completed" and not search:
        tasks.sort(
            key=lambda t: (t.get("completed_at") or t.get("created_at") or ""),
            reverse=(sort_dir == -1),
        )
    else:
        def _key(t):
            dd = t.get("due_date")
            has_due = 0 if dd else 1
            primary = dd if dd else (t.get("created_at") or "")
            return (has_due, primary)
        tasks.sort(key=_key)
        if sort_dir == -1:
            dated = [t for t in tasks if t.get("due_date")]
            undated = [t for t in tasks if not t.get("due_date")]
            dated.reverse()
            undated.sort(key=lambda t: t.get("created_at") or "", reverse=True)
            tasks = dated + undated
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
    """Delete completed tasks (where current user is creator) with completed_at < before+1day."""
    user = await get_current_user(request)
    try:
        dt = datetime.strptime(before, "%Y-%m-%d")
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


# \u2500\u2500\u2500 Expense Routes \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
@api_router.get("/expenses")
async def get_expenses(request: Request, status: str = "pending", sort: str = "desc", search: str = "", filter: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    connections = await get_connections(user_id)
    exp_conn_ids = [c["user_id"] for c in connections if c["scope"] in ("expense", "both")]  # noqa: F841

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
    await get_current_user(request)  # auth check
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


# \u2500\u2500\u2500 Invitation Routes \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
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
    # On accept, auto-add user to invitation's groups (auto-accepted, owner must be inv sender)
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


# \u2500\u2500\u2500 Search Route \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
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


# \u2500\u2500\u2500 Mount sub-routers \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
api_router.include_router(groups_router.router)
api_router.include_router(backup_router.router)


# \u2500\u2500\u2500 App Config \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500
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
