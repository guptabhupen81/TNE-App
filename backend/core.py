"""Shared core dependencies — db client, auth helpers, serialization.

Kept lean so it can be imported by routers without circular deps.
"""
from fastapi import HTTPException, Request
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

logger = logging.getLogger("dailyassist")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')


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
                    result.append(g)
                    break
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
        u = await db.users.find_one({"user_id": inv["to_user_id"]}, {"_id": 0})
        if u:
            connections.append({
                "user_id": inv["to_user_id"],
                "name": u.get("short_name") or u.get("name", ""),
                "email": u.get("email", ""),
                "access_type": inv["access_type"],
                "scope": inv["scope"],
            })
    for inv in received:
        u = await db.users.find_one({"user_id": inv["from_user_id"]}, {"_id": 0})
        if u:
            connections.append({
                "user_id": inv["from_user_id"],
                "name": u.get("short_name") or u.get("name", ""),
                "email": u.get("email", ""),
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
