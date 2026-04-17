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
from pathlib import Path
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime, timezone, timedelta
import resend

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

class RespondInvitationRequest(BaseModel):
    action: str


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
            <div style="font-family:Arial,sans-serif;max-width:400px;margin:0 auto;padding:24px;border:2px solid #0A0A0A;border-radius:12px;">
                <h2 style="margin:0 0 8px;color:#0A0A0A;">DailyAssist</h2>
                <p style="color:#52525B;margin:0 0 20px;">Your verification code is:</p>
                <div style="background:#BDB2FF;border:2px solid #0A0A0A;border-radius:10px;padding:16px;text-align:center;font-size:32px;font-weight:900;letter-spacing:8px;color:#0A0A0A;">{otp}</div>
                <p style="color:#52525B;margin:16px 0 0;font-size:13px;">This code expires in 10 minutes.</p>
            </div>
            """
            params = {
                "from": SENDER_EMAIL,
                "to": [req.email],
                "subject": f"DailyAssist - Your OTP is {otp}",
                "html": html_content,
            }
            await asyncio.to_thread(resend.Emails.send, params)
            email_sent = True
            logger.info(f"Email sent to {req.email}")
        except Exception as e:
            logger.error(f"Failed to send email to {req.email}: {e}")

    return {
        "message": "OTP sent successfully",
        "email_sent": email_sent,
        "mock_otp": otp,
    }


@api_router.post("/auth/verify-otp")
async def verify_otp(req: VerifyOTPRequest):
    otp_doc = await db.otp_codes.find_one(
        {"email": req.email, "otp": req.otp, "used": False}, {"_id": 0}
    )
    if not otp_doc:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    await db.otp_codes.update_one(
        {"email": req.email, "otp": req.otp}, {"$set": {"used": True}}
    )
    user = await db.users.find_one({"email": req.email}, {"_id": 0})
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

    session_token = f"session_{uuid.uuid4().hex}"
    await db.user_sessions.insert_one({
        "user_id": user["user_id"],
        "session_token": session_token,
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"session_token": session_token, "user": serialize_doc(user)}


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


# ─── Task Routes ──────────────────────────────────────────────────────────────
@api_router.get("/tasks")
async def get_tasks(request: Request, status: str = "pending", sort: str = "asc", search: str = "", filter: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    connections = await get_connections(user_id)
    task_conn_ids = [c["user_id"] for c in connections if c["scope"] in ("task", "both")]

    query_filter: dict = {
        "$or": [
            {"created_by": user_id},
            {"assigned_to": user_id},
            {"assigned_to": "common", "created_by": {"$in": task_conn_ids}},
        ]
    }

    # Apply assignment filter
    if filter == "self":
        query_filter["assigned_to"] = "self"
    elif filter == "common":
        query_filter["assigned_to"] = "common"
    elif filter and filter not in ("", "all"):
        query_filter["$or"] = [
            {"assigned_to": filter, "created_by": user_id},
            {"assigned_to": user_id, "created_by": filter},
            {"assigned_to": filter, "created_by": {"$in": task_conn_ids}},
        ]

    if search:
        query_filter["text"] = {"$regex": search, "$options": "i"}
    else:
        query_filter["status"] = status

    sort_dir = 1 if sort == "asc" else -1
    tasks = await db.tasks.find(query_filter, {"_id": 0}).sort("created_at", sort_dir).to_list(500)
    return [serialize_doc(t) for t in tasks]


@api_router.post("/tasks")
async def create_task(req: CreateTaskRequest, request: Request):
    user = await get_current_user(request)
    user_name = user.get("short_name") or user.get("name", "")
    assigned_to = req.assigned_to
    assigned_to_name = user_name

    if assigned_to not in ("self", "common"):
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
        "created_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
        "completed_by": None,
        "completed_by_name": None,
    }
    await db.tasks.insert_one(task)
    return serialize_doc(await db.tasks.find_one({"task_id": task["task_id"]}, {"_id": 0}))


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


# ─── Expense Routes ──────────────────────────────────────────────────────────
@api_router.get("/expenses")
async def get_expenses(request: Request, status: str = "pending", sort: str = "desc", search: str = "", filter: str = ""):
    user = await get_current_user(request)
    user_id = user["user_id"]
    connections = await get_connections(user_id)
    exp_conn_ids = [c["user_id"] for c in connections if c["scope"] in ("expense", "both")]

    query_filter: dict = {
        "$or": [
            {"created_by": user_id},
            {"assigned_to": user_id},
        ]
    }

    # Apply assignment filter
    if filter == "self":
        query_filter["assigned_to"] = "self"
    elif filter and filter not in ("", "all"):
        query_filter["$or"] = [
            {"assigned_to": filter, "created_by": user_id},
            {"assigned_to": user_id, "created_by": filter},
        ]

    if search:
        query_filter["$or"] = [
            *query_filter["$or"],
            {"purpose": {"$regex": search, "$options": "i"}},
        ]
        # Rebuild for search: match text in tasks belonging to user
        query_filter = {
            "$and": [
                {"$or": [
                    {"created_by": user_id},
                    {"assigned_to": user_id},
                    {"created_by": {"$in": exp_conn_ids}} if exp_conn_ids else {"created_by": user_id},
                ]},
                {"$or": [
                    {"purpose": {"$regex": search, "$options": "i"}},
                    {"amount_str": {"$regex": search, "$options": "i"}},
                ]}
            ]
        }
    else:
        query_filter["status"] = status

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
    if assigned_to not in ("self",):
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
