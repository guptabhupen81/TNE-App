"""Encrypted local-backup create/restore endpoints."""
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core import db, get_current_user, serialize_doc, logger
from encryption import BACKUP_VERSION, encrypt_backup, decrypt_backup

router = APIRouter()


class CreateBackupRequest(BaseModel):
    password: str


class RestoreBackupRequest(BaseModel):
    password: str
    blob: str


@router.post("/backup/create")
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


@router.post("/backup/restore")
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

    if data.get("groups_owned"):
        for g in data["groups_owned"]:
            g2 = dict(g)
            g2["_restored"] = True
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
