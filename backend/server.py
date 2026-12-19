from fastapi import FastAPI, APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
import uuid
import random
import secrets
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
# ─── Sign-in abuse protection ─────────────────────────────────────────────────
OTP_DAILY_CAP = int(os.environ.get("OTP_DAILY_CAP", "80"))          # Resend free plan allows 100/day
OTP_PER_IP_PER_HOUR = int(os.environ.get("OTP_PER_IP_PER_HOUR", "10"))
OTP_VERIFY_FAILS_PER_10MIN = 10
DISPOSABLE_DOMAINS = {
    "1secmail.com", "1secmail.org", "1secmail.net", "esiix.com", "wwjmp.com", "xojxe.com", "yoggm.com",
    "kzccv.com", "qiott.com", "vjuum.com", "laafd.com", "txcct.com", "dpptd.com", "icznn.com", "ezztt.com",
    "guerrillamail.com", "guerrillamail.net", "guerrillamail.org", "guerrillamail.biz", "guerrillamail.de",
    "guerrillamailblock.com", "sharklasers.com", "grr.la", "pokemail.net", "spam4.me",
    "mailinator.com", "mailinator.net", "tempmail.com", "temp-mail.org", "temp-mail.io", "tempmail.net",
    "tempr.email", "10minutemail.com", "10minutemail.net", "20minutemail.com", "yopmail.com", "yopmail.net",
    "yopmail.fr", "getnada.com", "nada.email", "trashmail.com", "trashmail.net", "trashmail.de",
    "dispostable.com", "maildrop.cc", "throwawaymail.com", "fakeinbox.com", "mohmal.com", "emailondeck.com",
    "mintemail.com", "mailnesia.com", "burnermail.io", "moakt.com", "tmpmail.org", "tmpmail.net",
    "discard.email", "spamgourmet.com", "mytemp.email", "tempinbox.com", "mail.tm", "inboxkitten.com",
    "emailfake.com", "fakemail.net", "generator.email", "harakirimail.com", "mailcatch.com", "mailsac.com",
    "tmail.ws", "tempail.com", "temporary-mail.net", "luxusmail.org", "cs.email", "dropmail.me",
}
DISPOSABLE_DOMAINS |= {d.strip().lower() for d in os.environ.get("EXTRA_BLOCKED_DOMAINS", "").split(",") if d.strip()}


def _is_disposable(domain: str) -> bool:
    domain = domain.lower()
    return any(domain == d or domain.endswith("." + d) for d in DISPOSABLE_DOMAINS)


def _client_ip(request: Request) -> str:
    # Behind the AWS load balancer the real client address is the LAST entry (earlier ones can be faked)
    parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if parts:
        return parts[-1]
    return request.client.host if request.client else "unknown"


@api_router.post("/auth/send-otp")
async def send_otp(req: SendOTPRequest, request: Request):
    email = req.email
    now = datetime.now(timezone.utc)

    if _is_disposable(email.rsplit("@", 1)[-1]):
        raise HTTPException(status_code=400, detail="Please use a permanent email address. Temporary email services are not supported.")

    ip = _client_ip(request)
    ip_recent = await db.otp_codes.count_documents(
        {"ip": ip, "created_at": {"$gte": (now - timedelta(hours=1)).isoformat()}})
    if ip_recent >= OTP_PER_IP_PER_HOUR:
        logger.warning(f"OTP blocked: too many requests from {ip}")
        raise HTTPException(status_code=429, detail="Too many requests from this device. Please try again later.")

    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    sent_today = await db.otp_codes.count_documents({"created_at": {"$gte": day_start}})
    if sent_today >= OTP_DAILY_CAP:
        logger.warning(f"OTP daily cap reached ({sent_today}/{OTP_DAILY_CAP})")
        raise HTTPException(status_code=429, detail="We are receiving a lot of sign-in requests right now. Please try again in a few hours.")

    # Simple abuse limit: max 5 codes per email in 10 minutes
    since = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    recent = await db.otp_codes.count_documents({"email": email, "created_at": {"$gte": since}})
    if recent >= 5:
        raise HTTPException(status_code=429, detail="Too many OTP requests. Please try again in a few minutes.")

    if not resend.api_key:
        logger.error("RESEND_API_KEY is not set; cannot send OTP emails")
        raise HTTPException(status_code=503, detail="Email service is not configured.")

    otp = str(secrets.randbelow(900000) + 100000)
    doc = {
        "email": email,
        "otp": otp,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        "used": False,
        "ip": ip,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    inserted = await db.otp_codes.insert_one(doc)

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
        "to": [email],
        "subject": f"DailyAssist - Your OTP is {otp}",
        "html": html_content,
    }
    try:
        await asyncio.to_thread(resend.Emails.send, params)
    except Exception as e:
        # Do not keep a code the user never received, and do NOT pretend it was sent
        await db.otp_codes.delete_one({"_id": inserted.inserted_id})
        logger.error(f"Resend failed for {email} (sender={SENDER_EMAIL}): {e}")
        if "quota" in str(e).lower():
            raise HTTPException(status_code=503, detail="Our email service has reached its limit for today. Please try again later.")
        raise HTTPException(status_code=502, detail="We could not send the verification email. Please try again later.")

    logger.info(f"OTP email sent to {email}")
    return {"message": "OTP sent successfully", "email_sent": True}


@api_router.post("/auth/verify-otp")
async def verify_otp(req: VerifyOTPRequest):
    since = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    fails = await db.otp_attempts.count_documents({"email": req.email, "created_at": {"$gte": since}})
    if fails >= OTP_VERIFY_FAILS_PER_10MIN:
        raise HTTPException(status_code=429, detail="Too many wrong codes. Please wait 10 minutes and request a new code.")
    otp_doc = await db.otp_codes.find_one(
        {"email": req.email, "otp": req.otp, "used": False}, {"_id": 0}
    )
    if not otp_doc:
        await db.otp_attempts.insert_one({"email": req.email, "created_at": datetime.now(timezone.utc).isoformat()})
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
    backup_id: str

class SetScheduleRequest(BaseModel):
    enabled: bool
    password: Optional[str] = None
    hour: int = 2  # 0-23

class SetBackupPasswordRequest(BaseModel):
    password: str


# ─── Backup Routes ────────────────────────────────────────────────────────────
@api_router.post("/backup/create")
async def create_backup(req: CreateBackupRequest, request: Request):
    user = await get_current_user(request)
    uid = user["user_id"]
    if len(req.password) < 4:
        raise HTTPException(status_code=400, detail="Password must be at least 4 characters")

    # Collect all user data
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

    # Include user preferences in backup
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
        "preferences": user_prefs,
    }

    encrypted = encrypt_backup(backup_data, req.password)
    backup_id = f"bkp_{uuid.uuid4().hex[:12]}"
    size_kb = round(len(encrypted) / 1024, 1)

    await db.backups.insert_one({
        "backup_id": backup_id,
        "user_id": uid,
        "data": encrypted,
        "size_kb": size_kb,
        "task_count": len(tasks),
        "expense_count": len(expenses),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "uploaded_to_drive": False,
    })

    # Keep only last 10 backups per user
    all_bkps = await db.backups.find({"user_id": uid}, {"_id": 0, "backup_id": 1}).sort("created_at", -1).to_list(100)
    if len(all_bkps) > 10:
        old_ids = [b["backup_id"] for b in all_bkps[10:]]
        await db.backups.delete_many({"backup_id": {"$in": old_ids}})

    logger.info(f"Backup created for {uid}: {backup_id} ({size_kb}KB)")
    return {
        "backup_id": backup_id, "size_kb": size_kb,
        "task_count": len(tasks), "expense_count": len(expenses),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


@api_router.get("/backup/list")
async def list_backups(request: Request):
    user = await get_current_user(request)
    backups = await db.backups.find(
        {"user_id": user["user_id"]},
        {"_id": 0, "data": 0}
    ).sort("created_at", -1).to_list(10)
    return [serialize_doc(b) for b in backups]


@api_router.post("/backup/restore")
async def restore_backup(req: RestoreBackupRequest, request: Request):
    user = await get_current_user(request)
    uid = user["user_id"]

    bkp = await db.backups.find_one({"backup_id": req.backup_id, "user_id": uid})
    if not bkp:
        raise HTTPException(status_code=404, detail="Backup not found")

    data = decrypt_backup(bkp["data"], req.password)

    # Clear existing user data
    await db.tasks.delete_many({"$or": [{"created_by": uid}, {"assigned_to": uid}]})
    await db.expenses.delete_many({"$or": [{"created_by": uid}, {"assigned_to": uid}]})

    # Restore tasks & expenses
    if data.get("tasks"):
        await db.tasks.insert_many([{**t, "_restored": True} for t in data["tasks"]])
    if data.get("expenses"):
        await db.expenses.insert_many([{**e, "_restored": True} for e in data["expenses"]])

    # Restore preferences
    if data.get("preferences"):
        await db.user_preferences.update_one(
            {"user_id": uid}, {"$set": {"user_id": uid, "prefs": data["preferences"]}}, upsert=True
        )

    logger.info(f"Backup restored for {uid}: {req.backup_id}")
    return {
        "message": "Backup restored successfully",
        "tasks_restored": len(data.get("tasks", [])),
        "expenses_restored": len(data.get("expenses", [])),
        "preferences_restored": bool(data.get("preferences")),
    }


@api_router.get("/backup/schedule")
async def get_schedule(request: Request):
    user = await get_current_user(request)
    sched = await db.backup_schedules.find_one({"user_id": user["user_id"]}, {"_id": 0})
    if not sched:
        return {"enabled": False, "hour": 2, "has_password": False, "last_auto_backup": None}
    return {
        "enabled": sched.get("enabled", False),
        "hour": sched.get("hour", 2),
        "has_password": bool(sched.get("password")),
        "last_auto_backup": sched.get("last_auto_backup"),
    }


@api_router.put("/backup/schedule")
async def set_schedule(req: SetScheduleRequest, request: Request):
    user = await get_current_user(request)
    update: dict = {"user_id": user["user_id"], "enabled": req.enabled, "hour": req.hour}
    if req.password:
        update["password"] = req.password
    await db.backup_schedules.update_one(
        {"user_id": user["user_id"]}, {"$set": update}, upsert=True
    )
    return {"enabled": req.enabled, "hour": req.hour}


@api_router.post("/backup/auto")
async def trigger_auto_backup(request: Request):
    """Called by frontend when app opens to check if auto-backup is due."""
    user = await get_current_user(request)
    uid = user["user_id"]
    sched = await db.backup_schedules.find_one({"user_id": uid}, {"_id": 0})
    if not sched or not sched.get("enabled") or not sched.get("password"):
        return {"backed_up": False, "reason": "not_scheduled"}

    last = sched.get("last_auto_backup")
    if last:
        last_dt = datetime.fromisoformat(last) if isinstance(last, str) else last
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - last_dt < timedelta(hours=20):
            return {"backed_up": False, "reason": "too_recent"}

    # Create auto backup
    req_obj = CreateBackupRequest(password=sched["password"])
    result = await create_backup(req_obj, request)
    await db.backup_schedules.update_one(
        {"user_id": uid},
        {"$set": {"last_auto_backup": datetime.now(timezone.utc).isoformat()}}
    )
    return {"backed_up": True, "backup": result}


# ─── Google Drive Routes (ready for OAuth credentials) ───────────────────────
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
GOOGLE_DRIVE_REDIRECT_URI = os.environ.get('GOOGLE_DRIVE_REDIRECT_URI', '')

@api_router.get("/drive/status")
async def drive_status(request: Request):
    user = await get_current_user(request)
    if not GOOGLE_CLIENT_ID:
        return {"configured": False, "connected": False, "message": "Google Drive not configured by admin"}
    creds = await db.drive_credentials.find_one({"user_id": user["user_id"]}, {"_id": 0, "access_token": 0, "refresh_token": 0, "client_secret": 0})
    return {"configured": True, "connected": bool(creds), "email": creds.get("email") if creds else None}


@api_router.get("/drive/connect")
async def connect_drive(request: Request):
    user = await get_current_user(request)
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=501, detail="Google Drive not configured")
    try:
        from google_auth_oauthlib.flow import Flow
        flow = Flow.from_client_config(
            {"web": {
                "client_id": GOOGLE_CLIENT_ID, "client_secret": GOOGLE_CLIENT_SECRET,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [GOOGLE_DRIVE_REDIRECT_URI],
            }},
            scopes=['https://www.googleapis.com/auth/drive.file'],
            redirect_uri=GOOGLE_DRIVE_REDIRECT_URI,
        )
        url, _ = flow.authorization_url(
            access_type='offline', include_granted_scopes='true',
            prompt='consent', state=user["user_id"],
        )
        return {"authorization_url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@api_router.get("/drive/callback")
async def drive_callback(code: str, state: str):
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=501, detail="Google Drive not configured")
    try:
        from google_auth_oauthlib.flow import Flow
        flow = Flow.from_client_config(
            {"web": {
                "client_id": GOOGLE_CLIENT_ID, "client_secret": GOOGLE_CLIENT_SECRET,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [GOOGLE_DRIVE_REDIRECT_URI],
            }},
            scopes=None, redirect_uri=GOOGLE_DRIVE_REDIRECT_URI,
        )
        flow.fetch_token(code=code)
        creds = flow.credentials
        await db.drive_credentials.update_one(
            {"user_id": state},
            {"$set": {
                "user_id": state, "access_token": creds.token,
                "refresh_token": creds.refresh_token, "token_uri": creds.token_uri,
                "client_id": creds.client_id, "client_secret": creds.client_secret,
                "scopes": list(creds.scopes or []),
                "expiry": creds.expiry.isoformat() if creds.expiry else None,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }},
            upsert=True,
        )
        frontend_url = os.environ.get('FRONTEND_URL', '')
        return RedirectResponse(url=f"{frontend_url}/(tabs)/profile?drive_connected=true")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ─── App Config ───────────────────────────────────────────────────────────────
@api_router.get("/health")
async def health():
    # Used by AWS to check the container is alive (no login, no database call)
    return {"status": "ok"}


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
