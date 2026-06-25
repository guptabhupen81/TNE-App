"""
Backend tests for:
1. due_date on POST /api/tasks
2. DELETE /api/tasks/completed/clear-before
3. Quick regression: auth, tasks CRUD, expenses CRUD, groups
"""
import os
import re
import time
import requests
from datetime import datetime, timezone, timedelta
from motor.motor_asyncio import AsyncIOMotorClient
import asyncio

BASE = "http://localhost:8001/api"
LOG_PATH = "/var/log/supervisor/backend.err.log"

passes = []
fails = []

def assert_eq(label, expected, actual):
    if expected == actual:
        passes.append(label)
        print(f"PASS  {label}")
    else:
        fails.append(f"{label} | expected={expected!r}, got={actual!r}")
        print(f"FAIL  {label} | expected={expected!r}, got={actual!r}")

def assert_true(label, cond, detail=""):
    if cond:
        passes.append(label)
        print(f"PASS  {label}")
    else:
        fails.append(f"{label} {detail}")
        print(f"FAIL  {label} {detail}")


def get_otp_from_logs(email):
    """Read /var/log/supervisor/backend.err.log and find latest 'OTP for <email>: <code>'."""
    try:
        with open(LOG_PATH, "r") as f:
            data = f.read()
    except Exception as e:
        return None
    # Find last occurrence
    pattern = re.compile(rf"OTP for {re.escape(email)}: (\d{{6}})")
    matches = pattern.findall(data)
    if matches:
        return matches[-1]
    return None


def login(email):
    r = requests.post(f"{BASE}/auth/send-otp", json={"email": email})
    assert r.status_code == 200, f"send-otp failed {r.status_code} {r.text}"
    # Try response first
    body = r.json()
    otp = body.get("dev_otp")
    if not otp:
        time.sleep(0.3)
        otp = get_otp_from_logs(email)
    assert otp, f"Could not retrieve OTP for {email}"
    r2 = requests.post(f"{BASE}/auth/verify-otp", json={"email": email, "otp": otp})
    assert r2.status_code == 200, f"verify-otp failed {r2.status_code} {r2.text}"
    return r2.json()["session_token"], r2.json()["user"]


def H(token):
    return {"Authorization": f"Bearer {token}"}


def main():
    # use random emails to avoid collisions
    stamp = int(time.time())
    email_a = f"alice.due+{stamp}@example.com"
    email_b = f"bob.due+{stamp}@example.com"

    token_a, user_a = login(email_a)
    token_b, user_b = login(email_b)
    print(f"\nUser A = {user_a['user_id']} ({email_a})")
    print(f"User B = {user_b['user_id']} ({email_b})\n")

    # ─────────────────────────────────────────────────────────────────────
    # PART 1: due_date on POST /api/tasks
    # ─────────────────────────────────────────────────────────────────────
    print("─── PART 1: due_date on POST /api/tasks ───")

    # 1a) Create task with due_date
    r = requests.post(f"{BASE}/tasks", headers=H(token_a),
                      json={"text": "Pay electricity bill", "assigned_to": "self", "due_date": "2026-07-15"})
    assert_eq("1a status", 200, r.status_code)
    task_with = r.json()
    assert_eq("1a due_date returned in response", "2026-07-15", task_with.get("due_date"))
    assert_eq("1a text correct", "Pay electricity bill", task_with.get("text"))
    task_with_id = task_with["task_id"]

    # 1b) Create without due_date
    r = requests.post(f"{BASE}/tasks", headers=H(token_a),
                      json={"text": "Call mom", "assigned_to": "self"})
    assert_eq("1b status", 200, r.status_code)
    task_without = r.json()
    assert_true("1b due_date is null when omitted",
                task_without.get("due_date") is None,
                f"got {task_without.get('due_date')!r}")
    task_without_id = task_without["task_id"]

    # 1c) Create with null due_date explicitly
    r = requests.post(f"{BASE}/tasks", headers=H(token_a),
                      json={"text": "Buy groceries", "assigned_to": "self", "due_date": None})
    assert_true("1c due_date=null accepted",
                r.status_code == 200 and r.json().get("due_date") is None,
                f"status={r.status_code}, body={r.text[:200]}")

    # 1d) GET /api/tasks returns due_date in payload
    r = requests.get(f"{BASE}/tasks", headers=H(token_a))
    assert_eq("1d list status", 200, r.status_code)
    tasks = r.json()
    by_id = {t["task_id"]: t for t in tasks}
    assert_true("1d task_with_due in list", task_with_id in by_id)
    assert_eq("1d listed due_date == '2026-07-15'", "2026-07-15", by_id.get(task_with_id, {}).get("due_date"))
    assert_true("1d task_without due_date is null in list",
                by_id.get(task_without_id, {}).get("due_date") is None)

    # ─────────────────────────────────────────────────────────────────────
    # PART 1 (extra): copy_task / move_task preserve due_date
    # ─────────────────────────────────────────────────────────────────────
    print("\n─── PART 1b: move/copy preserve due_date ───")

    # move to common (same user A is creator)
    r = requests.put(f"{BASE}/tasks/{task_with_id}/move", headers=H(token_a),
                     json={"assigned_to": "common"})
    assert_eq("1b-move status", 200, r.status_code)
    moved = r.json()
    assert_eq("1b-move preserves due_date", "2026-07-15", moved.get("due_date"))

    # copy to self
    r = requests.post(f"{BASE}/tasks/{task_with_id}/copy", headers=H(token_a),
                      json={"assigned_to": "self"})
    assert_eq("1b-copy status", 200, r.status_code)
    copied = r.json()
    assert_eq("1b-copy preserves due_date", "2026-07-15", copied.get("due_date"))
    assert_true("1b-copy new task_id", copied["task_id"] != task_with_id)
    assert_eq("1b-copy status reset to pending", "pending", copied["status"])

    # ─────────────────────────────────────────────────────────────────────
    # PART 2: DELETE /api/tasks/completed/clear-before
    # ─────────────────────────────────────────────────────────────────────
    print("\n─── PART 2: bulk clear completed before ───")

    # Setup: connect A & B so B can be assignee
    r = requests.post(f"{BASE}/invitations", headers=H(token_a),
                      json={"to_email": email_b, "access_type": "full", "scope": "both"})
    assert_eq("2-setup invite", 200, r.status_code)
    inv_id = r.json()["invitation_id"]
    r = requests.put(f"{BASE}/invitations/{inv_id}/respond", headers=H(token_b),
                     json={"action": "accept"})
    assert_eq("2-setup accept invite", 200, r.status_code)

    # We'll need to manipulate completed_at directly via Mongo.
    # Reset: clean up any prior A tasks left over (use the helper itself with far-future cutoff is wrong;
    # just delete everything A created)
    mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    db_name = os.environ.get("DB_NAME", "test_database")

    async def _setup_db():
        c = AsyncIOMotorClient(mongo_url)
        db = c[db_name]
        await db.tasks.delete_many({"created_by": user_a["user_id"]})
        # Create 5 tasks created by A:
        # - T1 completed_at = 2026-01-05  -> before cutoff (2026-01-10) -> deleted
        # - T2 completed_at = 2026-01-10  -> on cutoff day -> deleted (end-of-day cutoff)
        # - T3 completed_at = 2026-01-15  -> after cutoff -> kept
        # - T4 pending (no completed_at)  -> kept
        # - T5 created by B, assigned to A, completed before cutoff -> kept (not A's)
        now = datetime.now(timezone.utc).isoformat()
        tasks_to_insert = [
            {
                "task_id": "task_t1_old_done",
                "text": "T1 old completed",
                "status": "completed",
                "created_by": user_a["user_id"],
                "created_by_name": "A",
                "assigned_to": "self",
                "assigned_to_name": "A",
                "due_date": None,
                "created_at": "2026-01-01T10:00:00+00:00",
                "completed_at": "2026-01-05T10:00:00+00:00",
                "completed_by": user_a["user_id"],
                "completed_by_name": "A",
            },
            {
                "task_id": "task_t2_on_cutoff",
                "text": "T2 completed on cutoff date",
                "status": "completed",
                "created_by": user_a["user_id"],
                "created_by_name": "A",
                "assigned_to": "self",
                "assigned_to_name": "A",
                "due_date": None,
                "created_at": "2026-01-01T10:00:00+00:00",
                "completed_at": "2026-01-10T18:30:00+00:00",  # same day as cutoff
                "completed_by": user_a["user_id"],
                "completed_by_name": "A",
            },
            {
                "task_id": "task_t3_after",
                "text": "T3 completed after cutoff",
                "status": "completed",
                "created_by": user_a["user_id"],
                "created_by_name": "A",
                "assigned_to": "self",
                "assigned_to_name": "A",
                "due_date": None,
                "created_at": "2026-01-01T10:00:00+00:00",
                "completed_at": "2026-01-15T10:00:00+00:00",
                "completed_by": user_a["user_id"],
                "completed_by_name": "A",
            },
            {
                "task_id": "task_t4_pending",
                "text": "T4 still pending",
                "status": "pending",
                "created_by": user_a["user_id"],
                "created_by_name": "A",
                "assigned_to": "self",
                "assigned_to_name": "A",
                "due_date": None,
                "created_at": "2026-01-01T10:00:00+00:00",
                "completed_at": None,
                "completed_by": None,
                "completed_by_name": None,
            },
            {
                "task_id": "task_t5_b_made",
                "text": "T5 made by B for A",
                "status": "completed",
                "created_by": user_b["user_id"],   # NOT A
                "created_by_name": "B",
                "assigned_to": user_a["user_id"],
                "assigned_to_name": "A",
                "due_date": None,
                "created_at": "2026-01-01T10:00:00+00:00",
                "completed_at": "2026-01-05T10:00:00+00:00",  # before cutoff
                "completed_by": user_b["user_id"],
                "completed_by_name": "B",
            },
        ]
        await db.tasks.insert_many(tasks_to_insert)
        c.close()

    asyncio.run(_setup_db())

    # 2a) Invalid date format
    r = requests.delete(f"{BASE}/tasks/completed/clear-before",
                        headers=H(token_a), params={"before": "not-a-date"})
    assert_eq("2a invalid date returns 400", 400, r.status_code)

    r = requests.delete(f"{BASE}/tasks/completed/clear-before",
                        headers=H(token_a), params={"before": "2026/01/10"})
    assert_eq("2a slash format returns 400", 400, r.status_code)

    # 2b) Valid call: before=2026-01-10  -> should delete T1 + T2 (2 tasks)
    r = requests.delete(f"{BASE}/tasks/completed/clear-before",
                        headers=H(token_a), params={"before": "2026-01-10"})
    assert_eq("2b status", 200, r.status_code)
    body = r.json()
    assert_eq("2b deleted count == 2", 2, body.get("deleted"))
    assert_eq("2b before echoed", "2026-01-10", body.get("before"))

    # 2c) Verify what remains for A (look directly in DB to bypass A's visibility)
    async def _check_db():
        c = AsyncIOMotorClient(mongo_url)
        db = c[db_name]
        remaining = await db.tasks.find(
            {"task_id": {"$in": [
                "task_t1_old_done", "task_t2_on_cutoff",
                "task_t3_after", "task_t4_pending", "task_t5_b_made"
            ]}}, {"_id": 0}
        ).to_list(10)
        c.close()
        return {t["task_id"]: t for t in remaining}

    remaining = asyncio.run(_check_db())
    assert_true("2c T1 deleted (completed before cutoff)", "task_t1_old_done" not in remaining)
    assert_true("2c T2 deleted (completed on cutoff date)", "task_t2_on_cutoff" not in remaining)
    assert_true("2c T3 kept (completed after cutoff)", "task_t3_after" in remaining)
    assert_true("2c T4 kept (pending)", "task_t4_pending" in remaining)
    assert_true("2c T5 kept (made by B, not by A)", "task_t5_b_made" in remaining)

    # 2d) Sanity: subsequent call with the same cutoff returns 0
    r = requests.delete(f"{BASE}/tasks/completed/clear-before",
                        headers=H(token_a), params={"before": "2026-01-10"})
    assert_eq("2d second call deletes 0", 0, r.json().get("deleted"))

    # 2e) B calling with same cutoff doesn't delete T5 either (T5 is B's, completed before, so it WOULD be deleted if B calls)
    # Actually the spec says "tasks of the current user". T5 is created by B, so B's call SHOULD delete it.
    r = requests.delete(f"{BASE}/tasks/completed/clear-before",
                        headers=H(token_b), params={"before": "2026-01-10"})
    assert_eq("2e B clears B's own completed", 200, r.status_code)
    assert_true("2e B deletes T5 (B is creator)", r.json().get("deleted") >= 1)

    # ─────────────────────────────────────────────────────────────────────
    # PART 3: regression
    # ─────────────────────────────────────────────────────────────────────
    print("\n─── PART 3: regression ───")

    # 3a) Auth /me
    r = requests.get(f"{BASE}/auth/me", headers=H(token_a))
    assert_eq("3a /auth/me ok", 200, r.status_code)
    assert_eq("3a /auth/me user_id matches", user_a["user_id"], r.json()["user_id"])

    # 3b) Tasks CRUD
    r = requests.post(f"{BASE}/tasks", headers=H(token_a),
                      json={"text": "Reg task", "assigned_to": "self"})
    assert_eq("3b create task ok", 200, r.status_code)
    reg_task_id = r.json()["task_id"]

    r = requests.put(f"{BASE}/tasks/complete", headers=H(token_a),
                     json={"task_ids": [reg_task_id]})
    assert_eq("3b complete task ok", 200, r.status_code)
    assert_eq("3b 1 task completed", 1, r.json()["updated"])

    # 3c) Expenses CRUD
    r = requests.post(f"{BASE}/expenses", headers=H(token_a),
                      json={"text": "350 lunch", "assigned_to": "self"})
    assert_eq("3c create expense ok", 200, r.status_code)
    exp_id = r.json()["expense_id"]
    assert_eq("3c expense amount", 350.0, r.json()["amount"])

    r = requests.get(f"{BASE}/expenses", headers=H(token_a))
    assert_eq("3c list expenses ok", 200, r.status_code)
    found = any(e["expense_id"] == exp_id for e in r.json())
    assert_true("3c expense found in list", found)

    r = requests.put(f"{BASE}/expenses/toggle", headers=H(token_a),
                     json={"expense_ids": [exp_id]})
    assert_eq("3c toggle expense ok", 200, r.status_code)

    # 3d) Groups
    r = requests.post(f"{BASE}/groups", headers=H(token_a),
                      json={"name": "Reg Group", "access_type": "full", "scope": "both"})
    assert_eq("3d create group ok", 200, r.status_code)
    g_id = r.json()["group_id"]

    r = requests.get(f"{BASE}/groups", headers=H(token_a))
    assert_eq("3d list groups ok", 200, r.status_code)
    owned_ids = [g["group_id"] for g in r.json()["owned"]]
    assert_true("3d new group in owned list", g_id in owned_ids)

    r = requests.get(f"{BASE}/groups/active", headers=H(token_a))
    assert_eq("3d active groups ok", 200, r.status_code)
    assert_true("3d new group in active list",
                any(g["group_id"] == g_id for g in r.json()))

    r = requests.put(f"{BASE}/groups/{g_id}/discontinue", headers=H(token_a))
    assert_eq("3d discontinue ok", 200, r.status_code)

    # ─────────────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print(f"PASSED: {len(passes)}   FAILED: {len(fails)}")
    if fails:
        print("\nFAILURES:")
        for f in fails:
            print(f"  - {f}")
    print("=" * 60)


if __name__ == "__main__":
    main()
