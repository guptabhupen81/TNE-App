"""
Backend test for DailyAssist major refactor:
- Removed Google Drive endpoints (should return 404)
- New blob-based backup endpoints
- New Groups CRUD with RBAC
- Tasks/Expenses group assignment
- Regression: auth, invitations, tasks, expenses, preferences
"""
import os
import re
import time
import json
import subprocess
import requests
import uuid

BASE = "http://localhost:8001"
API = f"{BASE}/api"

results = []

def record(name: str, ok: bool, detail: str = ""):
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}" + (f" :: {detail}" if detail else ""))
    results.append({"name": name, "ok": ok, "detail": detail})

def get_latest_otp_for(email: str, timeout: int = 8) -> str | None:
    """Tail backend logs for 'OTP for <email>: 123456'."""
    patterns = [
        "/var/log/supervisor/backend.err.log",
        "/var/log/supervisor/backend.out.log",
    ]
    pattern_re = re.compile(rf"OTP for {re.escape(email)}: (\d{{6}})")
    deadline = time.time() + timeout
    latest = None
    while time.time() < deadline and not latest:
        for path in patterns:
            if not os.path.exists(path):
                continue
            try:
                with open(path, "r") as f:
                    content = f.read()
                matches = pattern_re.findall(content)
                if matches:
                    latest = matches[-1]
            except Exception:
                pass
        if not latest:
            time.sleep(0.5)
    return latest

def login(email: str) -> tuple[str, dict]:
    r = requests.post(f"{API}/auth/send-otp", json={"email": email}, timeout=15)
    assert r.status_code == 200, f"send-otp failed: {r.status_code} {r.text}"
    otp = get_latest_otp_for(email)
    assert otp, f"No OTP found in logs for {email}"
    r2 = requests.post(f"{API}/auth/verify-otp", json={"email": email, "otp": otp}, timeout=15)
    assert r2.status_code == 200, f"verify-otp failed: {r2.status_code} {r2.text}"
    data = r2.json()
    return data["session_token"], data["user"]

def h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_removed_endpoints():
    # Need a token for endpoints; unauthenticated calls may return 401, but 404 should
    # come even without auth since route doesn't exist. Test both.
    removed = [
        ("GET", "/drive/status"),
        ("GET", "/drive/connect"),
        ("GET", "/drive/callback"),
        ("GET", "/backup/list"),
        ("POST", "/backup/schedule"),
        ("POST", "/backup/auto"),
    ]
    for method, path in removed:
        url = f"{API}{path}"
        if method == "GET":
            r = requests.get(url, timeout=10)
        else:
            r = requests.post(url, json={}, timeout=10)
        ok = r.status_code == 404
        record(f"Removed endpoint returns 404: {method} {path}", ok,
               f"got {r.status_code}")


def main():
    # Unique emails per run
    stamp = uuid.uuid4().hex[:6]
    email_a = f"alice_{stamp}@example.com"
    email_b = f"bob_{stamp}@example.com"
    email_c = f"carol_{stamp}@example.com"  # non-connection

    # 1) Auth flow (regression)
    token_a, user_a = login(email_a)
    token_b, user_b = login(email_b)
    token_c, user_c = login(email_c)
    record("Auth: send-otp + verify-otp (user A)", bool(token_a))
    record("Auth: send-otp + verify-otp (user B)", bool(token_b))
    record("Auth: send-otp + verify-otp (user C)", bool(token_c))

    # /auth/me
    r = requests.get(f"{API}/auth/me", headers=h(token_a))
    record("Auth: GET /auth/me", r.status_code == 200 and r.json().get("user_id") == user_a["user_id"],
           f"{r.status_code} {r.text[:200]}")

    # profile update
    r = requests.put(f"{API}/auth/profile", json={"short_name": "Alice"}, headers=h(token_a))
    record("Auth: PUT /auth/profile", r.status_code == 200 and r.json().get("short_name") == "Alice",
           f"{r.status_code} {r.text[:200]}")
    requests.put(f"{API}/auth/profile", json={"short_name": "Bob"}, headers=h(token_b))
    requests.put(f"{API}/auth/profile", json={"short_name": "Carol"}, headers=h(token_c))

    # 2) Preferences regression
    r = requests.put(f"{API}/preferences", json={"prefs": {"theme": "dark", "lang": "en"}}, headers=h(token_a))
    record("Preferences: PUT /preferences", r.status_code == 200 and r.json().get("theme") == "dark",
           f"{r.status_code} {r.text[:200]}")
    r = requests.get(f"{API}/preferences", headers=h(token_a))
    record("Preferences: GET /preferences", r.status_code == 200 and r.json().get("theme") == "dark",
           f"{r.status_code} {r.text[:200]}")

    # 3) Invitations regression — A invites B, B accepts
    r = requests.post(f"{API}/invitations",
                      json={"to_email": email_b, "access_type": "full", "scope": "both"},
                      headers=h(token_a))
    record("Invitations: POST /invitations (A->B)", r.status_code == 200, f"{r.status_code} {r.text[:200]}")
    inv_id = r.json().get("invitation_id") if r.status_code == 200 else None

    r = requests.get(f"{API}/invitations", headers=h(token_b))
    recv = r.json().get("received", []) if r.status_code == 200 else []
    record("Invitations: B sees received invite", any(i.get("invitation_id") == inv_id for i in recv),
           f"{len(recv)} received")

    r = requests.put(f"{API}/invitations/{inv_id}/respond", json={"action": "accept"}, headers=h(token_b))
    record("Invitations: B accepts invite", r.status_code == 200 and r.json().get("status") == "accepted",
           f"{r.status_code} {r.text[:200]}")

    r = requests.get(f"{API}/connections", headers=h(token_a))
    conns_a = r.json() if r.status_code == 200 else []
    has_b = any(c.get("user_id") == user_b["user_id"] for c in conns_a)
    record("Connections: A is connected to B", has_b, str(conns_a))

    # 4) Removed endpoints check
    test_removed_endpoints()

    # 5) Groups: POST /api/groups (A creates with B as member)
    r = requests.post(f"{API}/groups",
                      json={"name": "Trip Planning",
                            "access_type": "full",
                            "scope": "both",
                            "member_user_ids": [user_b["user_id"]]},
                      headers=h(token_a))
    ok = r.status_code == 200 and r.json().get("owner_id") == user_a["user_id"]
    record("Groups: POST /api/groups (owner + member)", ok, f"{r.status_code} {r.text[:200]}")
    group = r.json() if r.status_code == 200 else {}
    gid = group.get("group_id")
    members = group.get("members", [])
    b_member = next((m for m in members if m.get("user_id") == user_b["user_id"]), None)
    record("Groups: created group contains member B (accepted=false)",
           bool(b_member) and b_member.get("accepted") is False,
           str(b_member))

    # 5b) Try to include non-connection (C) — should be silently ignored
    r = requests.post(f"{API}/groups",
                      json={"name": "With Stranger",
                            "access_type": "view",
                            "scope": "tasks",
                            "member_user_ids": [user_c["user_id"]]},
                      headers=h(token_a))
    ok = r.status_code == 200 and not r.json().get("members")
    record("Groups: non-connection user_id is filtered out at creation", ok,
           f"{r.status_code} members={r.json().get('members') if r.status_code == 200 else '?'}")
    stranger_gid = r.json().get("group_id") if r.status_code == 200 else None

    # 5c) Invalid access_type / scope
    r = requests.post(f"{API}/groups",
                      json={"name": "X", "access_type": "bogus", "scope": "both",
                            "member_user_ids": []}, headers=h(token_a))
    record("Groups: invalid access_type rejected 400", r.status_code == 400, f"{r.status_code}")
    r = requests.post(f"{API}/groups",
                      json={"name": "X", "access_type": "full", "scope": "bogus",
                            "member_user_ids": []}, headers=h(token_a))
    record("Groups: invalid scope rejected 400", r.status_code == 400, f"{r.status_code}")

    # 6) GET /api/groups → owned/joined/pending
    r = requests.get(f"{API}/groups", headers=h(token_a))
    body_a = r.json() if r.status_code == 200 else {}
    record("Groups: A /groups owned contains the group",
           any(g.get("group_id") == gid for g in body_a.get("owned", [])),
           f"owned={len(body_a.get('owned', []))}")

    r = requests.get(f"{API}/groups", headers=h(token_b))
    body_b = r.json() if r.status_code == 200 else {}
    record("Groups: B /groups pending contains the group (not yet accepted)",
           any(g.get("group_id") == gid for g in body_b.get("pending", [])),
           f"pending={len(body_b.get('pending', []))}")

    # 7) /groups/active — B should NOT see it yet (not accepted), A should (as owner)
    r = requests.get(f"{API}/groups/active", headers=h(token_a))
    a_active = r.json() if r.status_code == 200 else []
    record("Groups: A /groups/active includes group (owner)",
           any(g.get("group_id") == gid for g in a_active), str(a_active))

    r = requests.get(f"{API}/groups/active", headers=h(token_b))
    b_active = r.json() if r.status_code == 200 else []
    record("Groups: B /groups/active does NOT include group before accept",
           not any(g.get("group_id") == gid for g in b_active), str(b_active))

    # 8) Task creation to group by A (scope=both → tasks allowed) and by B (not yet accepted → 403)
    r = requests.post(f"{API}/tasks",
                      json={"text": "Book flight tickets", "assigned_to": f"group:{gid}"},
                      headers=h(token_a))
    record("Tasks: A creates task assigned to group (owner, scope=both)",
           r.status_code == 200 and r.json().get("assigned_to") == f"group:{gid}",
           f"{r.status_code} {r.text[:200]}")
    group_task_id = r.json().get("task_id") if r.status_code == 200 else None

    r = requests.post(f"{API}/tasks",
                      json={"text": "Should fail - not member yet", "assigned_to": f"group:{gid}"},
                      headers=h(token_b))
    record("Tasks: B (non-accepted member) cannot create group task (403)",
           r.status_code == 403, f"{r.status_code} {r.text[:200]}")

    # 9) Expense creation to group by A
    r = requests.post(f"{API}/expenses",
                      json={"text": "1500 hotel deposit", "assigned_to": f"group:{gid}"},
                      headers=h(token_a))
    record("Expenses: A creates group expense",
           r.status_code == 200 and r.json().get("assigned_to") == f"group:{gid}",
           f"{r.status_code} {r.text[:200]}")
    group_exp_id = r.json().get("expense_id") if r.status_code == 200 else None

    # 10) B accepts the group invite
    r = requests.put(f"{API}/groups/{gid}/accept", headers=h(token_b))
    ok = r.status_code == 200
    if ok:
        body = r.json()
        my = next((m for m in body.get("members", []) if m.get("user_id") == user_b["user_id"]), None)
        ok = bool(my) and my.get("accepted") is True
    record("Groups: B accepts group invite (accepted=true)", ok, f"{r.status_code} {r.text[:200]}")

    # Now B's /groups/active should include it
    r = requests.get(f"{API}/groups/active", headers=h(token_b))
    b_active = r.json() if r.status_code == 200 else []
    record("Groups: B /groups/active now includes group after accept",
           any(g.get("group_id") == gid for g in b_active), str(b_active))

    # 11) Tasks visible to B since now accepted member
    r = requests.get(f"{API}/tasks", headers=h(token_b))
    btasks = r.json() if r.status_code == 200 else []
    record("Tasks: B sees group-assigned task after accepting",
           any(t.get("task_id") == group_task_id for t in btasks),
           f"{len(btasks)} tasks")

    # 12) Filter param: filter=group:<gid>
    r = requests.get(f"{API}/tasks", headers=h(token_b), params={"filter": f"group:{gid}"})
    btasks_filtered = r.json() if r.status_code == 200 else []
    ok = all(t.get("assigned_to") == f"group:{gid}" for t in btasks_filtered) and \
         any(t.get("task_id") == group_task_id for t in btasks_filtered)
    record("Tasks: filter=group:{gid} returns only group tasks", ok,
           f"n={len(btasks_filtered)}")

    r = requests.get(f"{API}/expenses", headers=h(token_b), params={"filter": f"group:{gid}"})
    bexps_filtered = r.json() if r.status_code == 200 else []
    ok = all(e.get("assigned_to") == f"group:{gid}" for e in bexps_filtered) and \
         any(e.get("expense_id") == group_exp_id for e in bexps_filtered)
    record("Expenses: filter=group:{gid} returns only group expenses", ok,
           f"n={len(bexps_filtered)}")

    # 13) B can now create a group task (accepted member, scope=both)
    r = requests.post(f"{API}/tasks",
                      json={"text": "B contributes to group", "assigned_to": f"group:{gid}"},
                      headers=h(token_b))
    record("Tasks: accepted member B can create group task", r.status_code == 200,
           f"{r.status_code} {r.text[:200]}")

    # 14) RBAC checks - B cannot add members, remove members, discontinue, or edit
    r = requests.put(f"{API}/groups/{gid}/members/add",
                     json={"user_id": user_c["user_id"]}, headers=h(token_b))
    record("Groups RBAC: non-owner cannot add members (403)", r.status_code == 403,
           f"{r.status_code}")

    r = requests.put(f"{API}/groups/{gid}/members/remove",
                     json={"user_id": user_b["user_id"]}, headers=h(token_b))
    record("Groups RBAC: non-owner cannot remove members (403)", r.status_code == 403,
           f"{r.status_code}")

    r = requests.put(f"{API}/groups/{gid}/discontinue", headers=h(token_b))
    record("Groups RBAC: non-owner cannot discontinue (403)", r.status_code == 403,
           f"{r.status_code}")

    r = requests.put(f"{API}/groups/{gid}", json={"name": "Hacked"}, headers=h(token_b))
    record("Groups RBAC: non-owner cannot edit (403)", r.status_code == 403,
           f"{r.status_code}")

    # 15) A cannot add non-connection C
    r = requests.put(f"{API}/groups/{gid}/members/add",
                     json={"user_id": user_c["user_id"]}, headers=h(token_a))
    record("Groups: owner cannot add non-connection (400)", r.status_code == 400,
           f"{r.status_code} {r.text[:200]}")

    # 16) PUT /groups/{gid} (owner edit)
    r = requests.put(f"{API}/groups/{gid}",
                     json={"name": "Trip Planning 2026", "access_type": "view"},
                     headers=h(token_a))
    ok = r.status_code == 200 and r.json().get("name") == "Trip Planning 2026" and \
         r.json().get("access_type") == "view"
    record("Groups: owner can update name+access_type", ok, f"{r.status_code} {r.text[:200]}")

    # 17) Owner cannot leave
    r = requests.put(f"{API}/groups/{gid}/leave", headers=h(token_a))
    record("Groups: owner cannot leave (400)", r.status_code == 400,
           f"{r.status_code} {r.text[:200]}")

    # 18) Discontinue by owner — should hide from /groups/active, stay in /groups
    r = requests.put(f"{API}/groups/{gid}/discontinue", headers=h(token_a))
    record("Groups: owner discontinues group", r.status_code == 200, f"{r.status_code}")

    r = requests.get(f"{API}/groups/active", headers=h(token_a))
    a_active = r.json() if r.status_code == 200 else []
    record("Groups: discontinued group NOT in A /groups/active",
           not any(g.get("group_id") == gid for g in a_active), str(a_active))
    r = requests.get(f"{API}/groups/active", headers=h(token_b))
    b_active = r.json() if r.status_code == 200 else []
    record("Groups: discontinued group NOT in B /groups/active",
           not any(g.get("group_id") == gid for g in b_active), str(b_active))

    # Still in /groups with status=inactive
    r = requests.get(f"{API}/groups", headers=h(token_a))
    body = r.json() if r.status_code == 200 else {}
    found = next((g for g in body.get("owned", []) if g.get("group_id") == gid), None)
    record("Groups: inactive group still in A /groups with status=inactive",
           bool(found) and found.get("status") == "inactive", str(found))

    # Items still visible to members despite inactive
    r = requests.get(f"{API}/tasks", headers=h(token_b))
    btasks = r.json() if r.status_code == 200 else []
    still_visible = any(t.get("task_id") == group_task_id for t in btasks)
    record("Tasks: inactive-group tasks still visible to member B (spec)",
           still_visible, f"found={still_visible} n={len(btasks)}")

    r = requests.get(f"{API}/tasks", headers=h(token_a))
    atasks = r.json() if r.status_code == 200 else []
    a_still_visible = any(t.get("task_id") == group_task_id for t in atasks)
    record("Tasks: inactive-group tasks still visible to owner A (spec)",
           a_still_visible, f"found={a_still_visible} n={len(atasks)}")

    r = requests.get(f"{API}/expenses", headers=h(token_b))
    bexps = r.json() if r.status_code == 200 else []
    exp_b_visible = any(e.get("expense_id") == group_exp_id for e in bexps)
    record("Expenses: inactive-group expenses still visible to member B (spec)",
           exp_b_visible, f"found={exp_b_visible} n={len(bexps)}")

    r = requests.get(f"{API}/expenses", headers=h(token_a))
    aexps = r.json() if r.status_code == 200 else []
    exp_a_visible = any(e.get("expense_id") == group_exp_id for e in aexps)
    record("Expenses: inactive-group expenses still visible to owner A (spec)",
           exp_a_visible, f"found={exp_a_visible} n={len(aexps)}")

    # Sanity: /groups/active excludes inactive for both users (already checked above)
    # Filter=group:{inactive_gid} should still return the items per member visibility
    r = requests.get(f"{API}/tasks", headers=h(token_b), params={"filter": f"group:{gid}"})
    btasks_f = r.json() if r.status_code == 200 else []
    record("Tasks: filter=group:{inactive_gid} still returns items for B",
           any(t.get("task_id") == group_task_id for t in btasks_f),
           f"n={len(btasks_f)}")
    r = requests.get(f"{API}/expenses", headers=h(token_b), params={"filter": f"group:{gid}"})
    bexps_f = r.json() if r.status_code == 200 else []
    record("Expenses: filter=group:{inactive_gid} still returns items for B",
           any(e.get("expense_id") == group_exp_id for e in bexps_f),
           f"n={len(bexps_f)}")

    # 19) Create second group for reject/leave testing
    r = requests.post(f"{API}/groups",
                      json={"name": "Reject Test", "access_type": "view",
                            "scope": "tasks", "member_user_ids": [user_b["user_id"]]},
                      headers=h(token_a))
    gid2 = r.json().get("group_id") if r.status_code == 200 else None
    record("Groups: create group 2 for reject/leave flow", bool(gid2),
           f"{r.status_code}")

    # B rejects → removed from members
    r = requests.put(f"{API}/groups/{gid2}/reject", headers=h(token_b))
    record("Groups: B rejects group invite", r.status_code == 200, f"{r.status_code}")
    r = requests.get(f"{API}/groups", headers=h(token_b))
    body = r.json() if r.status_code == 200 else {}
    not_in_pending = not any(g.get("group_id") == gid2 for g in body.get("pending", []))
    not_in_joined = not any(g.get("group_id") == gid2 for g in body.get("joined", []))
    record("Groups: after reject B not in pending/joined", not_in_pending and not_in_joined,
           f"pending={len(body.get('pending', []))} joined={len(body.get('joined', []))}")

    # Owner adds B again and B accepts, then leaves
    r = requests.put(f"{API}/groups/{gid2}/members/add",
                     json={"user_id": user_b["user_id"]}, headers=h(token_a))
    record("Groups: owner re-adds B via members/add", r.status_code == 200,
           f"{r.status_code} {r.text[:200]}")
    # Member must accept to be considered 'active' member for leave; leave also works
    # for pending invitee based on impl. Test accept+leave.
    requests.put(f"{API}/groups/{gid2}/accept", headers=h(token_b))
    r = requests.put(f"{API}/groups/{gid2}/leave", headers=h(token_b))
    record("Groups: B leaves group", r.status_code == 200, f"{r.status_code}")
    r = requests.get(f"{API}/groups/active", headers=h(token_b))
    b_active = r.json() if r.status_code == 200 else []
    record("Groups: after leave, group not in B /groups/active",
           not any(g.get("group_id") == gid2 for g in b_active), "")

    # Owner removes member (re-add first)
    requests.put(f"{API}/groups/{gid2}/members/add",
                 json={"user_id": user_b["user_id"]}, headers=h(token_a))
    r = requests.put(f"{API}/groups/{gid2}/members/remove",
                     json={"user_id": user_b["user_id"]}, headers=h(token_a))
    ok = r.status_code == 200 and not any(m.get("user_id") == user_b["user_id"]
                                          for m in r.json().get("members", []))
    record("Groups: owner removes member", ok, f"{r.status_code} {r.text[:200]}")

    # 20) Backup create — new blob shape
    r = requests.post(f"{API}/backup/create", json={"password": "secret1234"}, headers=h(token_a))
    ok = r.status_code == 200
    body = r.json() if ok else {}
    expected_keys = {"blob", "size_kb", "task_count", "expense_count", "created_at"}
    keys_ok = expected_keys.issubset(set(body.keys())) if ok else False
    # Must NOT include backup_id
    no_backup_id = "backup_id" not in body if ok else False
    record("Backup: POST /backup/create returns blob-shaped response",
           ok and keys_ok and no_backup_id,
           f"{r.status_code} keys={list(body.keys())}")

    blob = body.get("blob")

    # Short password rejected
    r = requests.post(f"{API}/backup/create", json={"password": "ab"}, headers=h(token_a))
    record("Backup: short password rejected (400)", r.status_code == 400,
           f"{r.status_code}")

    # 21) Backup restore — new shape {password, blob}
    if blob:
        r = requests.post(f"{API}/backup/restore",
                          json={"password": "secret1234", "blob": blob},
                          headers=h(token_a))
        record("Backup: POST /backup/restore with password+blob",
               r.status_code == 200 and "tasks_restored" in r.json(),
               f"{r.status_code} {r.text[:200]}")

        # Wrong password fails cleanly
        r = requests.post(f"{API}/backup/restore",
                          json={"password": "wrongpass", "blob": blob},
                          headers=h(token_a))
        record("Backup: wrong password fails 400", r.status_code == 400,
               f"{r.status_code}")

        # Corrupted blob fails
        r = requests.post(f"{API}/backup/restore",
                          json={"password": "secret1234", "blob": "notarealblob=="},
                          headers=h(token_a))
        record("Backup: corrupted blob fails (400/500)",
               r.status_code in (400, 500), f"{r.status_code}")

    # 22) Task-list regression: A sees own tasks
    r = requests.get(f"{API}/tasks", headers=h(token_a))
    record("Tasks: GET /tasks returns list", r.status_code == 200 and isinstance(r.json(), list),
           f"{r.status_code}")

    # 23) Expenses regression: toggle
    r = requests.post(f"{API}/expenses", json={"text": "50 coffee", "assigned_to": "self"},
                      headers=h(token_a))
    exp_id = r.json().get("expense_id") if r.status_code == 200 else None
    r = requests.put(f"{API}/expenses/toggle", json={"expense_ids": [exp_id]}, headers=h(token_a))
    record("Expenses: POST + toggle", r.status_code == 200 and r.json().get("updated") == 1,
           f"{r.status_code}")

    # Summary
    print("\n=== SUMMARY ===")
    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    print(f"Passed: {passed}/{len(results)}")
    if failed:
        print("Failures:")
        for f in failed:
            print(f"  - {f['name']}: {f['detail']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
