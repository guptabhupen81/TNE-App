"""Group management endpoints — create, list, invite/accept/leave, edit, discontinue."""
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core import db, get_current_user, get_user_groups, get_connections, serialize_doc

router = APIRouter()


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


@router.post("/groups")
async def create_group(req: CreateGroupRequest, request: Request):
    user = await get_current_user(request)
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Group name required")
    if not _valid_access(req.access_type):
        raise HTTPException(status_code=400, detail="Invalid access_type")
    if not _valid_scope(req.scope):
        raise HTTPException(status_code=400, detail="Invalid scope")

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
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.groups.insert_one(group)
    return serialize_doc(await db.groups.find_one({"group_id": group["group_id"]}, {"_id": 0}))


@router.get("/groups")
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


@router.get("/groups/active")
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


@router.put("/groups/{group_id}/members/add")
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


@router.put("/groups/{group_id}/members/remove")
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


@router.put("/groups/{group_id}/accept")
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


@router.put("/groups/{group_id}/reject")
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


@router.put("/groups/{group_id}/leave")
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


@router.put("/groups/{group_id}/discontinue")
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


@router.put("/groups/{group_id}")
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
