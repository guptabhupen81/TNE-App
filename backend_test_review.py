"""
Backend test for DailyAssist review request:
1. Move/Copy task
2. Move/Copy expense
3. Invitation with group_ids - auto-add to groups on accept
4. First-login email notification (is_new_user + log line)
5. Regression: tasks/expenses CRUD, groups CRUD, backup create/restore
"""
import os
import re
import time
import json
import requests
import uuid

BASE = "http://localhost:8001"
API = f"{BASE}/api"

results = []

def record(name: str, ok: bool, detail: str = ""):
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" :: {detail}" if detail else ""))
    results.append({"name": name, "ok": ok, "detail": detail})


def login(email: str) -> tuple:
    """Use dev_otp from response (now exposed when email_sent is False)."""
    r = requests.post(f"{API}/auth/send-otp", json={"email": email}, timeout=15)
    assert r.status_code == 200, f"send-otp failed: {r.status_code} {r.text}"
    body = r.json()
    otp = body.get("dev_otp")
    if not otp:
        # Fallback: parse from logs
        time.sleep(0.3)
        for path in ("/var/log/supervisor/backend.err.log", "/var/log/supervisor/backend.out.log"):
            if not os.path.exists(path):
                continue
            with open(path) as f:
                content = f.read()
            m = re.findall(rf"OTP for {re.escape(email)}: (\d{{6}})", content)
            if m:
                otp = m[-1]
                break
    assert otp, f"No OTP for {email}"
    r2 = requests.post(f"{API}/auth/verify-otp", json={"email": email, "otp": otp}, timeout=15)
    assert r2.status_code == 200, f"verify-otp failed: {r2.status_code} {r2.text}"
    data = r2.json()
    return data["session_token"], data["user"], data.get("is_new_user")


def h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def make_unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@dailyassist-test.com"


def connect_users(a_token, a_user, b_email, b_token, b_user, scope="both", access_type="full"):
    """A invites B; B accepts. Optionally include group_ids for auto-add."""
    inv_payload = {"to_email": b_email, "access_type": access_type, "scope": scope}
    r = requests.post(f"{API}/invitations", json=inv_payload, headers=h(a_token), timeout=15)
    assert r.status_code == 200, f"invite failed: {r.text}"
    inv_id = r.json()["invitation_id"]
    r2 = requests.put(f"{API}/invitations/{inv_id}/respond", json={"action": "accept"}, headers=h(b_token), timeout=15)
    assert r2.status_code == 200, f"respond failed: {r2.text}"
    return inv_id


# ─────────────────────────────────────────────────────────────────────────────
# 4. First-login email notification (is_new_user + log line)
# ─────────────────────────────────────────────────────────────────────────────
def test_is_new_user_flag_and_log():
    email = make_unique_email("newuser")
    # First login
    token1, user1, is_new1 = login(email)
    record("4. First login: is_new_user=True", is_new1 is True, f"got {is_new1}")
    # Check log line
    time.sleep(0.5)
    log_found = False
    for path in ("/var/log/supervisor/backend.err.log", "/var/log/supervisor/backend.out.log"):
        if not os.path.exists(path):
            continue
        with open(path) as f:
            if f"New-user notification sent for {email}" in f.read():
                log_found = True
                break
    # Note: log line only appears if resend.api_key is set AND the send didn't error.
    # If send fails (Resend domain restriction), the error path is taken instead.
    if log_found:
        record("4. Log line 'New-user notification sent'", True, email)
    else:
        # Check for the failed-send log alternative
        err_logged = False
        for path in ("/var/log/supervisor/backend.err.log", "/var/log/supervisor/backend.out.log"):
            if not os.path.exists(path):
                continue
            with open(path) as f:
                content = f.read()
            if "Failed to send new-user email" in content:
                err_logged = True
                break
        # Per review: "Don't worry about actually verifying delivery - just confirm the response field and log line."
        # If Resend rejected the mail, log shows the error rather than the success line.
        if err_logged:
            record("4. Log line 'New-user notification sent'", False,
                   "Resend rejected (expected for non-verified domains); 'New-user notification sent' line not emitted")
        else:
            record("4. Log line 'New-user notification sent'", False,
                   "Neither success nor error log line found; resend may not have been invoked")

    # Second login - is_new_user should be False
    token2, user2, is_new2 = login(email)
    record("4. Second login: is_new_user=False", is_new2 is False, f"got {is_new2}")
    return token1


# ─────────────────────────────────────────────────────────────────────────────
# 1. Move/Copy task
# ─────────────────────────────────────────────────────────────────────────────
def test_move_copy_task():
    a_email = make_unique_email("alice_t")
    b_email = make_unique_email("bob_t")
    c_email = make_unique_email("carol_t")
    a_tok, a, _ = login(a_email)
    b_tok, b, _ = login(b_email)
    c_tok, c, _ = login(c_email)

    # A connects with B (so we have a connection pool)
    connect_users(a_tok, a, b_email, b_tok, b, scope="both")

    # Create a task by A assigned to self
    r = requests.post(f"{API}/tasks", json={"text": "Walk the dog", "assigned_to": "self"}, headers=h(a_tok), timeout=10)
    assert r.status_code == 200, r.text
    task = r.json()
    task_id = task["task_id"]
    record("1a. Task created (assigned_to=self)", task["assigned_to"] == "self")

    # MOVE: only creator can move (B tries → 403)
    r = requests.put(f"{API}/tasks/{task_id}/move", json={"assigned_to": "self"}, headers=h(b_tok), timeout=10)
    record("1b. Non-creator move → 403", r.status_code == 403, f"got {r.status_code}")

    # MOVE: A creates an active group with scope=tasks (B is member, accepted)
    # Need B in A's connections — already done above
    r = requests.post(f"{API}/groups", json={
        "name": "Task Group A", "access_type": "full", "scope": "tasks",
        "member_user_ids": [b["user_id"]]
    }, headers=h(a_tok), timeout=10)
    assert r.status_code == 200, r.text
    grp_tasks = r.json()
    gid_tasks = grp_tasks["group_id"]
    # B accepts
    requests.put(f"{API}/groups/{gid_tasks}/accept", headers=h(b_tok), timeout=10)

    # Move task to group:gid_tasks
    r = requests.put(f"{API}/tasks/{task_id}/move", json={"assigned_to": f"group:{gid_tasks}"},
                     headers=h(a_tok), timeout=10)
    record("1c. Move task to active group with tasks scope", r.status_code == 200,
           f"{r.status_code} {r.text[:100]}")
    moved = r.json()
    record("1d. Moved task assigned_to=group:<id>", moved.get("assigned_to") == f"group:{gid_tasks}")
    record("1e. Moved task assigned_to_name set", bool(moved.get("assigned_to_name")))
    record("1f. Move keeps same task_id", moved.get("task_id") == task_id)

    # Move target: a group with scope='expenses' (NOT tasks) → 400
    r = requests.post(f"{API}/groups", json={
        "name": "Exp Only Group", "access_type": "full", "scope": "expenses",
        "member_user_ids": []
    }, headers=h(a_tok), timeout=10)
    gid_exp_only = r.json()["group_id"]
    r = requests.put(f"{API}/tasks/{task_id}/move", json={"assigned_to": f"group:{gid_exp_only}"},
                     headers=h(a_tok), timeout=10)
    record("1g. Move task to group with scope=expenses → 400",
           r.status_code == 400, f"got {r.status_code} {r.text[:100]}")

    # Move target: inactive group → 400
    # discontinue gid_tasks (active group) and try moving another task there
    r2 = requests.post(f"{API}/tasks", json={"text": "Buy milk", "assigned_to": "self"}, headers=h(a_tok), timeout=10)
    t2_id = r2.json()["task_id"]
    requests.put(f"{API}/groups/{gid_tasks}/discontinue", headers=h(a_tok), timeout=10)
    r = requests.put(f"{API}/tasks/{t2_id}/move", json={"assigned_to": f"group:{gid_tasks}"},
                     headers=h(a_tok), timeout=10)
    record("1h. Move task to inactive group → 400",
           r.status_code == 400, f"got {r.status_code} {r.text[:100]}")

    # COPY: only creator can copy
    r = requests.post(f"{API}/tasks/{t2_id}/copy", json={"assigned_to": "self"}, headers=h(b_tok), timeout=10)
    record("1i. Non-creator copy task → 403", r.status_code == 403, f"got {r.status_code}")

    # COPY to self: new task_id, status=pending, completed_at=None
    # First mark t2 as completed so we can verify completed_at=None on copy
    requests.put(f"{API}/tasks/complete", json={"task_ids": [t2_id]}, headers=h(a_tok), timeout=10)
    r = requests.post(f"{API}/tasks/{t2_id}/copy", json={"assigned_to": "self"},
                     headers=h(a_tok), timeout=10)
    record("1j. Copy task → 200", r.status_code == 200, f"got {r.status_code}")
    if r.status_code == 200:
        new_t = r.json()
        record("1k. Copy creates new task_id",
               new_t.get("task_id") != t2_id and new_t.get("task_id", "").startswith("task_"))
        record("1l. Copy status=pending", new_t.get("status") == "pending")
        record("1m. Copy completed_at=None", new_t.get("completed_at") is None)

    # COPY to a non-creator (group requires creator be active member). Test:
    # Create another active group (scope=tasks) where A is member (owner) and copy to it
    r = requests.post(f"{API}/groups", json={
        "name": "Task Group A2", "access_type": "full", "scope": "tasks",
        "member_user_ids": [b["user_id"]]
    }, headers=h(a_tok), timeout=10)
    gid_t2 = r.json()["group_id"]
    requests.put(f"{API}/groups/{gid_t2}/accept", headers=h(b_tok), timeout=10)

    # C is not a member — try copy to that group as A (A IS owner, so allowed)
    r = requests.post(f"{API}/tasks/{t2_id}/copy", json={"assigned_to": f"group:{gid_t2}"},
                     headers=h(a_tok), timeout=10)
    record("1n. Copy task to active group (creator is owner) → 200",
           r.status_code == 200, f"got {r.status_code} {r.text[:100]}")

    # Copy when creator is NOT a member of the group
    # C creates a task; B creates a group (without C) — but C isn't connected to B,
    # so simpler: A's task copied to a group A is NOT in. A is owner of both groups,
    # so we'd need a group owned by someone else where A isn't a member.
    # Build: B creates a group (B's connections = [A]). Add A to it but A doesn't accept.
    # But B was connected with A already. Create group as B with A as member (not accepted).
    r = requests.post(f"{API}/groups", json={
        "name": "B's group", "access_type": "full", "scope": "tasks",
        "member_user_ids": [a["user_id"]]
    }, headers=h(b_tok), timeout=10)
    if r.status_code == 200:
        gid_b = r.json()["group_id"]
        # A has NOT accepted invite to B's group
        r = requests.post(f"{API}/tasks/{t2_id}/copy", json={"assigned_to": f"group:{gid_b}"},
                         headers=h(a_tok), timeout=10)
        # Should be 403 (not a member), per _resolve_assigned_to
        record("1o. Copy task to group where creator isn't accepted member → 403",
               r.status_code == 403, f"got {r.status_code} {r.text[:120]}")


# ─────────────────────────────────────────────────────────────────────────────
# 2. Move/Copy expense
# ─────────────────────────────────────────────────────────────────────────────
def test_move_copy_expense():
    a_email = make_unique_email("alice_e")
    b_email = make_unique_email("bob_e")
    a_tok, a, _ = login(a_email)
    b_tok, b, _ = login(b_email)
    connect_users(a_tok, a, b_email, b_tok, b, scope="both")

    # Create expense by A assigned to self
    r = requests.post(f"{API}/expenses", json={"text": "500 lunch", "assigned_to": "self"},
                      headers=h(a_tok), timeout=10)
    assert r.status_code == 200, r.text
    exp_id = r.json()["expense_id"]
    record("2a. Expense created", True)

    # Non-creator move → 403
    r = requests.put(f"{API}/expenses/{exp_id}/move", json={"assigned_to": "self"},
                     headers=h(b_tok), timeout=10)
    record("2b. Non-creator move → 403", r.status_code == 403, f"got {r.status_code}")

    # Group with scope=expenses
    r = requests.post(f"{API}/groups", json={
        "name": "Exp Group", "access_type": "full", "scope": "expenses",
        "member_user_ids": [b["user_id"]]
    }, headers=h(a_tok), timeout=10)
    gid_exp = r.json()["group_id"]
    requests.put(f"{API}/groups/{gid_exp}/accept", headers=h(b_tok), timeout=10)

    # Move expense to group → 200
    r = requests.put(f"{API}/expenses/{exp_id}/move", json={"assigned_to": f"group:{gid_exp}"},
                     headers=h(a_tok), timeout=10)
    record("2c. Move expense to group(scope=expenses)", r.status_code == 200,
           f"got {r.status_code} {r.text[:100]}")
    if r.status_code == 200:
        moved = r.json()
        record("2d. Moved expense assigned_to=group:<id>",
               moved.get("assigned_to") == f"group:{gid_exp}")
        record("2e. Move keeps same expense_id", moved.get("expense_id") == exp_id)

    # Move to group with scope=tasks (NOT expenses) → 400
    r = requests.post(f"{API}/groups", json={
        "name": "Tasks Only Group", "access_type": "full", "scope": "tasks",
        "member_user_ids": []
    }, headers=h(a_tok), timeout=10)
    gid_tonly = r.json()["group_id"]
    r = requests.put(f"{API}/expenses/{exp_id}/move", json={"assigned_to": f"group:{gid_tonly}"},
                     headers=h(a_tok), timeout=10)
    record("2f. Move expense to group(scope=tasks) → 400",
           r.status_code == 400, f"got {r.status_code}")

    # Move to inactive group → 400
    r = requests.post(f"{API}/expenses", json={"text": "150 coffee", "assigned_to": "self"},
                      headers=h(a_tok), timeout=10)
    e2_id = r.json()["expense_id"]
    requests.put(f"{API}/groups/{gid_exp}/discontinue", headers=h(a_tok), timeout=10)
    r = requests.put(f"{API}/expenses/{e2_id}/move", json={"assigned_to": f"group:{gid_exp}"},
                     headers=h(a_tok), timeout=10)
    record("2g. Move expense to inactive group → 400",
           r.status_code == 400, f"got {r.status_code}")

    # Copy: non-creator → 403
    r = requests.post(f"{API}/expenses/{e2_id}/copy", json={"assigned_to": "self"},
                     headers=h(b_tok), timeout=10)
    record("2h. Non-creator copy expense → 403", r.status_code == 403, f"got {r.status_code}")

    # Copy: toggle e2 to "updated" then copy → new expense_id, status='pending', updated_at=None
    requests.put(f"{API}/expenses/toggle", json={"expense_ids": [e2_id]}, headers=h(a_tok), timeout=10)
    r = requests.post(f"{API}/expenses/{e2_id}/copy", json={"assigned_to": "self"},
                     headers=h(a_tok), timeout=10)
    record("2i. Copy expense → 200", r.status_code == 200, f"got {r.status_code}")
    if r.status_code == 200:
        new_e = r.json()
        record("2j. Copy expense new expense_id",
               new_e.get("expense_id") != e2_id and new_e.get("expense_id", "").startswith("exp_"))
        record("2k. Copy expense status=pending", new_e.get("status") == "pending")


# ─────────────────────────────────────────────────────────────────────────────
# 3. Invitation with group_ids — auto-add on accept
# ─────────────────────────────────────────────────────────────────────────────
def test_invitation_group_ids():
    a_email = make_unique_email("alice_inv")
    b_email = make_unique_email("bob_inv")
    c_email = make_unique_email("carol_inv")  # third party group owner
    a_tok, a, _ = login(a_email)
    b_tok, b, _ = login(b_email)
    c_tok, c, _ = login(c_email)

    # A creates two groups (without B yet — B not a connection)
    r1 = requests.post(f"{API}/groups", json={
        "name": "G1", "access_type": "full", "scope": "tasks", "member_user_ids": []
    }, headers=h(a_tok), timeout=10)
    g1_id = r1.json()["group_id"]
    r2 = requests.post(f"{API}/groups", json={
        "name": "G2", "access_type": "view", "scope": "expenses", "member_user_ids": []
    }, headers=h(a_tok), timeout=10)
    g2_id = r2.json()["group_id"]

    # A creates a group then discontinues it (G3 - inactive)
    r3 = requests.post(f"{API}/groups", json={
        "name": "G3 inactive", "access_type": "full", "scope": "both", "member_user_ids": []
    }, headers=h(a_tok), timeout=10)
    g3_id = r3.json()["group_id"]
    requests.put(f"{API}/groups/{g3_id}/discontinue", headers=h(a_tok), timeout=10)

    # C creates a group (G4 - owned by someone else)
    r4 = requests.post(f"{API}/groups", json={
        "name": "G4 by C", "access_type": "full", "scope": "tasks", "member_user_ids": []
    }, headers=h(c_tok), timeout=10)
    g4_id = r4.json()["group_id"]

    # A invites B with group_ids = [G1, G2, G3 (inactive), G4 (other-owner)]
    inv_payload = {
        "to_email": b_email, "access_type": "full", "scope": "both",
        "group_ids": [g1_id, g2_id, g3_id, g4_id]
    }
    r = requests.post(f"{API}/invitations", json=inv_payload, headers=h(a_tok), timeout=15)
    record("3a. Invitation with group_ids created", r.status_code == 200,
           f"{r.status_code} {r.text[:120]}")
    if r.status_code != 200:
        return
    inv = r.json()
    record("3b. group_ids stored on invitation", set(inv.get("group_ids", [])) == {g1_id, g2_id, g3_id, g4_id},
           f"got {inv.get('group_ids')}")

    # B accepts
    r = requests.put(f"{API}/invitations/{inv['invitation_id']}/respond",
                     json={"action": "accept"}, headers=h(b_tok), timeout=15)
    record("3c. B accepts invitation", r.status_code == 200,
           f"{r.status_code} {r.text[:120]}")

    # Verify: B should be in G1 and G2 (owned by A, active) with accepted=True
    # G3 silently skipped (inactive). G4 silently skipped (owned by C).
    # Fetch G1 & G2 from A's perspective
    r = requests.get(f"{API}/groups", headers=h(a_tok), timeout=10)
    assert r.status_code == 200
    a_groups = r.json()
    g1 = next((g for g in a_groups["owned"] if g["group_id"] == g1_id), None)
    g2 = next((g for g in a_groups["owned"] if g["group_id"] == g2_id), None)
    g3 = next((g for g in a_groups["owned"] if g["group_id"] == g3_id), None)

    def in_group_accepted(grp, uid):
        if not grp:
            return False
        for m in grp.get("members", []):
            if m.get("user_id") == uid:
                return m.get("accepted") is True
        return False

    record("3d. B auto-added to G1 with accepted=True",
           in_group_accepted(g1, b["user_id"]),
           f"members={[m.get('user_id') for m in (g1 or {}).get('members', [])]}")
    record("3e. B auto-added to G2 with accepted=True",
           in_group_accepted(g2, b["user_id"]))

    # G3 (inactive, owned by A) — silently skipped: B should NOT be a member
    g3_members = [m.get("user_id") for m in (g3 or {}).get("members", [])]
    record("3f. G3 (inactive) silently skipped → B not added",
           b["user_id"] not in g3_members, f"members={g3_members}")

    # G4 (owned by C) — verify B was not added
    r = requests.get(f"{API}/groups", headers=h(c_tok), timeout=10)
    c_groups = r.json()
    g4 = next((g for g in c_groups["owned"] if g["group_id"] == g4_id), None)
    g4_members = [m.get("user_id") for m in (g4 or {}).get("members", [])]
    record("3g. G4 (owned by other user) silently skipped → B not added",
           b["user_id"] not in g4_members, f"members={g4_members}")

    # Confirm B sees G1+G2 in joined
    r = requests.get(f"{API}/groups", headers=h(b_tok), timeout=10)
    b_groups = r.json()
    joined_ids = {g["group_id"] for g in b_groups.get("joined", [])}
    record("3h. B's /groups joined contains G1 & G2",
           {g1_id, g2_id}.issubset(joined_ids), f"joined={joined_ids}")

    # /groups/active for B should include G1, G2 but not G3, G4
    r = requests.get(f"{API}/groups/active", headers=h(b_tok), timeout=10)
    active_ids = {g["group_id"] for g in r.json()}
    record("3i. B's /groups/active contains G1+G2 only (no G3, G4)",
           {g1_id, g2_id}.issubset(active_ids) and g3_id not in active_ids and g4_id not in active_ids,
           f"active={active_ids}")

    # ALSO: invite without group_ids should still work (regression)
    d_email = make_unique_email("dave_inv")
    d_tok, d, _ = login(d_email)
    r = requests.post(f"{API}/invitations", json={
        "to_email": d_email, "access_type": "full", "scope": "both"
    }, headers=h(a_tok), timeout=15)
    record("3j. Invite without group_ids works (regression)", r.status_code == 200,
           f"{r.status_code} {r.text[:120]}")


# ─────────────────────────────────────────────────────────────────────────────
# 5. Regression: tasks/expenses CRUD, groups CRUD, backup create/restore
# ─────────────────────────────────────────────────────────────────────────────
def test_regression():
    a_email = make_unique_email("regr")
    a_tok, a, _ = login(a_email)

    # Tasks CRUD
    r = requests.post(f"{API}/tasks", json={"text": "Regression task", "assigned_to": "self"},
                      headers=h(a_tok), timeout=10)
    record("5a. Create task", r.status_code == 200)
    if r.status_code == 200:
        t_id = r.json()["task_id"]
        # complete
        r = requests.put(f"{API}/tasks/complete", json={"task_ids": [t_id]}, headers=h(a_tok), timeout=10)
        record("5b. Complete task", r.status_code == 200 and r.json().get("updated") == 1)
        # list
        r = requests.get(f"{API}/tasks?status=completed", headers=h(a_tok), timeout=10)
        record("5c. List completed tasks", r.status_code == 200 and any(t["task_id"] == t_id for t in r.json()))

    # Expenses CRUD
    r = requests.post(f"{API}/expenses", json={"text": "200 regression", "assigned_to": "self"},
                      headers=h(a_tok), timeout=10)
    record("5d. Create expense", r.status_code == 200)
    if r.status_code == 200:
        e_id = r.json()["expense_id"]
        r = requests.put(f"{API}/expenses/toggle", json={"expense_ids": [e_id]}, headers=h(a_tok), timeout=10)
        record("5e. Toggle expense", r.status_code == 200)
        r = requests.get(f"{API}/expenses?status=updated", headers=h(a_tok), timeout=10)
        record("5f. List updated expenses",
               r.status_code == 200 and any(x["expense_id"] == e_id for x in r.json()))

    # Groups CRUD
    r = requests.post(f"{API}/groups", json={
        "name": "Regress Group", "access_type": "full", "scope": "both", "member_user_ids": []
    }, headers=h(a_tok), timeout=10)
    record("5g. Create group", r.status_code == 200)
    if r.status_code == 200:
        g_id = r.json()["group_id"]
        r = requests.get(f"{API}/groups", headers=h(a_tok), timeout=10)
        record("5h. List groups (owned)",
               r.status_code == 200 and any(g["group_id"] == g_id for g in r.json().get("owned", [])))
        r = requests.put(f"{API}/groups/{g_id}", json={"name": "Regress Group v2"},
                         headers=h(a_tok), timeout=10)
        record("5i. Update group", r.status_code == 200 and r.json().get("name") == "Regress Group v2")
        r = requests.put(f"{API}/groups/{g_id}/discontinue", headers=h(a_tok), timeout=10)
        record("5j. Discontinue group", r.status_code == 200)

    # Backup create/restore
    pw = "TestBackup#123"
    r = requests.post(f"{API}/backup/create", json={"password": pw}, headers=h(a_tok), timeout=20)
    record("5k. Backup create returns blob",
           r.status_code == 200 and "blob" in r.json() and "size_kb" in r.json(),
           f"{r.status_code} keys={list(r.json().keys()) if r.status_code==200 else r.text[:100]}")
    if r.status_code == 200:
        blob = r.json()["blob"]
        r = requests.post(f"{API}/backup/restore", json={"password": pw, "blob": blob},
                         headers=h(a_tok), timeout=20)
        record("5l. Backup restore", r.status_code == 200,
               f"{r.status_code} {r.text[:120]}")
        # wrong password
        r = requests.post(f"{API}/backup/restore", json={"password": "wrong-pw-9999", "blob": blob},
                         headers=h(a_tok), timeout=20)
        record("5m. Backup restore wrong password → 400", r.status_code == 400,
               f"got {r.status_code}")


def main():
    print("=" * 80)
    print("Backend review test — DailyAssist new endpoints")
    print("=" * 80)

    try:
        test_is_new_user_flag_and_log()
    except Exception as e:
        record("4. test_is_new_user_flag_and_log", False, f"EXCEPTION {e}")

    try:
        test_move_copy_task()
    except Exception as e:
        import traceback; traceback.print_exc()
        record("1. test_move_copy_task", False, f"EXCEPTION {e}")

    try:
        test_move_copy_expense()
    except Exception as e:
        import traceback; traceback.print_exc()
        record("2. test_move_copy_expense", False, f"EXCEPTION {e}")

    try:
        test_invitation_group_ids()
    except Exception as e:
        import traceback; traceback.print_exc()
        record("3. test_invitation_group_ids", False, f"EXCEPTION {e}")

    try:
        test_regression()
    except Exception as e:
        import traceback; traceback.print_exc()
        record("5. test_regression", False, f"EXCEPTION {e}")

    print("=" * 80)
    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    print(f"PASSED: {passed}/{len(results)}")
    if failed:
        print(f"FAILED ({len(failed)}):")
        for r in failed:
            print(f"  - {r['name']} :: {r['detail']}")
    print("=" * 80)


if __name__ == "__main__":
    main()
