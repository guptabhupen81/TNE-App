"""
Iteration 11 backend regression tests:
- Task sort by due_date (asc/desc) with no-due-date tasks at the END
- Tasks completed-status sorted by completed_at
- Groups full CRUD + accept/reject/leave/discontinue/update (new routers/groups.py)
"""
import os
import time
import subprocess
from pathlib import Path

import pytest
import requests
from dotenv import load_dotenv

frontend_env = Path(__file__).parent.parent.parent / "frontend" / ".env"
if frontend_env.exists():
    load_dotenv(frontend_env)

BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    raise ValueError("EXPO_PUBLIC_BACKEND_URL not set")


def _otp_from_logs(email: str) -> str:
    out = subprocess.run(
        ["grep", f"OTP for {email}", "/var/log/supervisor/backend.err.log"],
        capture_output=True, text=True, timeout=5,
    )
    if out.returncode == 0 and out.stdout:
        return out.stdout.strip().split("\n")[-1].split(":")[-1].strip()
    return ""


def _connect(api_client, owner_tok, owner_email, target_tok, target_email):
    """Establish accepted connection: owner invites target -> target accepts."""
    inv = api_client.post(f"{BASE_URL}/api/invitations",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"to_email": target_email, "access_type": "full", "scope": "both", "group_ids": []})
    assert inv.status_code == 200, inv.text
    inv_id = inv.json()["invitation_id"]
    resp = api_client.put(f"{BASE_URL}/api/invitations/{inv_id}/respond",
        headers={"Authorization": f"Bearer {target_tok}"},
        json={"action": "accept"})
    assert resp.status_code == 200, resp.text


@pytest.fixture
def api_client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


def _login(api_client, email):
    r = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": email})
    assert r.status_code == 200
    time.sleep(0.6)
    otp = _otp_from_logs(email)
    assert otp, f"No OTP for {email}"
    v = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": email, "otp": otp})
    assert v.status_code == 200, v.text
    data = v.json()
    return data["session_token"], data["user"]


@pytest.fixture
def session(api_client):
    email = f"it11_user_{int(time.time() * 1000)}@example.com"
    token, user = _login(api_client, email)
    return email, token, user


# ────────────────────────────────────────────────────────────────────────────
# Task sort by due_date
# ────────────────────────────────────────────────────────────────────────────
class TestTaskSortByDueDate:
    def _seed(self, api_client, token):
        headers = {"Authorization": f"Bearer {token}"}
        items = [
            {"text": "A_due_2026-01-15", "due_date": "2026-01-15"},
            {"text": "B_due_2026-03-10", "due_date": "2026-03-10"},
            {"text": "C_due_2026-02-20", "due_date": "2026-02-20"},
            {"text": "D_no_due_first", "due_date": None},
            {"text": "E_no_due_last", "due_date": None},
        ]
        created = []
        for it in items:
            time.sleep(0.05)
            r = api_client.post(f"{BASE_URL}/api/tasks", headers=headers, json={
                "text": it["text"], "assigned_to": "self", "due_date": it["due_date"],
            })
            assert r.status_code == 200, r.text
            created.append(r.json())
        return created

    def test_pending_asc_sorts_by_due_date_undated_last(self, api_client, session):
        _, token, _ = session
        self._seed(api_client, token)
        r = api_client.get(f"{BASE_URL}/api/tasks?status=pending&sort=asc",
                           headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200
        tasks = r.json()
        # Filter to the seeded ones we know
        seeded = [t for t in tasks if t["text"].startswith(("A_", "B_", "C_", "D_", "E_"))]
        texts = [t["text"] for t in seeded]
        # Dated ascending, then undated by created_at asc
        assert texts == [
            "A_due_2026-01-15",
            "C_due_2026-02-20",
            "B_due_2026-03-10",
            "D_no_due_first",
            "E_no_due_last",
        ], f"Unexpected order: {texts}"
        # And confirm undated are at END
        first_undated_idx = next(i for i, t in enumerate(seeded) if not t.get("due_date"))
        assert all(seeded[i].get("due_date") for i in range(first_undated_idx)), \
            "Undated tasks should be after all dated tasks"

    def test_pending_desc_reverses_dated_keeps_undated_at_end(self, api_client, session):
        _, token, _ = session
        self._seed(api_client, token)
        r = api_client.get(f"{BASE_URL}/api/tasks?status=pending&sort=desc",
                           headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200
        tasks = r.json()
        seeded = [t for t in tasks if t["text"].startswith(("A_", "B_", "C_", "D_", "E_"))]
        texts = [t["text"] for t in seeded]
        # Dated desc, undated still at end (sorted by created_at desc among themselves)
        assert texts == [
            "B_due_2026-03-10",
            "C_due_2026-02-20",
            "A_due_2026-01-15",
            "E_no_due_last",
            "D_no_due_first",
        ], f"Unexpected order: {texts}"

    def test_completed_sorts_by_completed_at(self, api_client, session):
        _, token, _ = session
        headers = {"Authorization": f"Bearer {token}"}
        ids = []
        for name in ["FIRST_complete", "SECOND_complete", "THIRD_complete"]:
            r = api_client.post(f"{BASE_URL}/api/tasks", headers=headers,
                                json={"text": name, "assigned_to": "self"})
            assert r.status_code == 200
            ids.append(r.json()["task_id"])

        # Complete one at a time with delay so completed_at differs
        for tid in ids:
            time.sleep(0.05)
            api_client.put(f"{BASE_URL}/api/tasks/complete", headers=headers,
                           json={"task_ids": [tid]})
            time.sleep(0.05)

        # ASC: oldest completion first
        asc = api_client.get(f"{BASE_URL}/api/tasks?status=completed&sort=asc", headers=headers).json()
        seeded = [t for t in asc if t["text"] in ("FIRST_complete", "SECOND_complete", "THIRD_complete")]
        assert [t["text"] for t in seeded] == ["FIRST_complete", "SECOND_complete", "THIRD_complete"]

        # DESC: newest completion first
        desc = api_client.get(f"{BASE_URL}/api/tasks?status=completed&sort=desc", headers=headers).json()
        seeded_d = [t for t in desc if t["text"] in ("FIRST_complete", "SECOND_complete", "THIRD_complete")]
        assert [t["text"] for t in seeded_d] == ["THIRD_complete", "SECOND_complete", "FIRST_complete"]


# ────────────────────────────────────────────────────────────────────────────
# Groups full CRUD (new sub-router)
# ────────────────────────────────────────────────────────────────────────────
class TestGroups:
    def test_create_list_update_discontinue(self, api_client, session):
        _, token, _ = session
        headers = {"Authorization": f"Bearer {token}"}

        # CREATE
        r = api_client.post(f"{BASE_URL}/api/groups", headers=headers, json={
            "name": "TEST_Group_A", "access_type": "full", "scope": "tasks",
            "member_user_ids": [],
        })
        assert r.status_code == 200, r.text
        g = r.json()
        assert g["name"] == "TEST_Group_A"
        assert g["status"] == "active"
        assert g["scope"] == "tasks"
        gid = g["group_id"]

        # LIST (returns {owned, joined, pending})
        lst = api_client.get(f"{BASE_URL}/api/groups", headers=headers).json()
        assert "owned" in lst and "joined" in lst and "pending" in lst
        assert any(x["group_id"] == gid for x in lst["owned"])

        # LIST active
        active = api_client.get(f"{BASE_URL}/api/groups/active", headers=headers).json()
        assert any(x["group_id"] == gid for x in active)

        # UPDATE (rename + scope change)
        up = api_client.put(f"{BASE_URL}/api/groups/{gid}", headers=headers,
                            json={"name": "TEST_Group_A_Renamed", "scope": "both"})
        assert up.status_code == 200, up.text
        assert up.json()["name"] == "TEST_Group_A_Renamed"
        assert up.json()["scope"] == "both"

        # DISCONTINUE (backend marks status="inactive")
        d = api_client.put(f"{BASE_URL}/api/groups/{gid}/discontinue", headers=headers)
        assert d.status_code == 200, d.text
        assert d.json()["status"] in ("discontinued", "inactive")

        # After discontinue, /groups/active must NOT include it
        active2 = api_client.get(f"{BASE_URL}/api/groups/active", headers=headers).json()
        assert not any(x["group_id"] == gid for x in active2)

    def test_invalid_access_or_scope_rejected(self, api_client, session):
        _, token, _ = session
        headers = {"Authorization": f"Bearer {token}"}
        r = api_client.post(f"{BASE_URL}/api/groups", headers=headers, json={
            "name": "bad", "access_type": "owner", "scope": "tasks",
        })
        assert r.status_code in (400, 422)
        r = api_client.post(f"{BASE_URL}/api/groups", headers=headers, json={
            "name": "bad", "access_type": "full", "scope": "wrong",
        })
        assert r.status_code in (400, 422)

    def test_invite_accept_reject_leave_flow(self, api_client):
        """Owner invites a member; member accepts/leaves; another rejects."""
        owner_email = f"it11_own_{int(time.time()*1000)}@example.com"
        member_email = f"it11_mem_{int(time.time()*1000)}@example.com"
        other_email = f"it11_other_{int(time.time()*1000)}@example.com"
        owner_tok, owner_user = _login(api_client, owner_email)
        mem_tok, mem_user = _login(api_client, member_email)
        other_tok, other_user = _login(api_client, other_email)

        # Establish connections (required before adding to a group)
        _connect(api_client, owner_tok, owner_email, mem_tok, member_email)
        _connect(api_client, owner_tok, owner_email, other_tok, other_email)

        # Create group with member added (invited)
        r = api_client.post(f"{BASE_URL}/api/groups",
                            headers={"Authorization": f"Bearer {owner_tok}"},
                            json={"name": "TEST_FlowGrp", "access_type": "full",
                                  "scope": "tasks",
                                  "member_user_ids": [mem_user["user_id"], other_user["user_id"]]})
        assert r.status_code == 200, r.text
        gid = r.json()["group_id"]

        # Member ACCEPT
        acc = api_client.put(f"{BASE_URL}/api/groups/{gid}/accept",
                             headers={"Authorization": f"Bearer {mem_tok}"})
        assert acc.status_code == 200, acc.text

        # Other REJECT
        rej = api_client.put(f"{BASE_URL}/api/groups/{gid}/reject",
                             headers={"Authorization": f"Bearer {other_tok}"})
        assert rej.status_code == 200, rej.text

        # Verify membership state via owner listing (returns dict {owned, joined, pending})
        lst = api_client.get(f"{BASE_URL}/api/groups",
                             headers={"Authorization": f"Bearer {owner_tok}"}).json()
        grp = next(x for x in lst["owned"] if x["group_id"] == gid)
        members = {m["user_id"]: m for m in grp.get("members", [])}
        assert members[mem_user["user_id"]]["accepted"] is True
        # rejected member should be removed OR marked not accepted
        assert other_user["user_id"] not in members or members[other_user["user_id"]]["accepted"] is False

        # Member LEAVE
        leave = api_client.put(f"{BASE_URL}/api/groups/{gid}/leave",
                               headers={"Authorization": f"Bearer {mem_tok}"})
        assert leave.status_code == 200, leave.text

        lst2 = api_client.get(f"{BASE_URL}/api/groups",
                              headers={"Authorization": f"Bearer {owner_tok}"}).json()
        grp2 = next(x for x in lst2["owned"] if x["group_id"] == gid)
        m2 = {m["user_id"]: m for m in grp2.get("members", [])}
        assert mem_user["user_id"] not in m2 or m2[mem_user["user_id"]]["accepted"] is False

    def test_add_remove_members(self, api_client, session):
        owner_email, owner_tok, owner_user = session
        # Create another user
        mem_email = f"it11_addmem_{int(time.time()*1000)}@example.com"
        mem_tok, mem_user = _login(api_client, mem_email)

        # Establish connection (required by add_group_member)
        _connect(api_client, owner_tok, owner_email, mem_tok, mem_email)

        # Create empty group
        r = api_client.post(f"{BASE_URL}/api/groups",
                            headers={"Authorization": f"Bearer {owner_tok}"},
                            json={"name": "TEST_AddRemove", "access_type": "view",
                                  "scope": "expenses", "member_user_ids": []})
        assert r.status_code == 200
        gid = r.json()["group_id"]

        # Add member
        add = api_client.put(f"{BASE_URL}/api/groups/{gid}/members/add",
                             headers={"Authorization": f"Bearer {owner_tok}"},
                             json={"user_id": mem_user["user_id"]})
        assert add.status_code == 200, add.text

        # Remove member
        rem = api_client.put(f"{BASE_URL}/api/groups/{gid}/members/remove",
                             headers={"Authorization": f"Bearer {owner_tok}"},
                             json={"user_id": mem_user["user_id"]})
        assert rem.status_code == 200, rem.text


# ────────────────────────────────────────────────────────────────────────────
# Sub-router mount sanity (refactor smoke)
# ────────────────────────────────────────────────────────────────────────────
class TestRefactorMounts:
    def test_groups_router_mounted_under_api(self, api_client, session):
        _, tok, _ = session
        r = api_client.get(f"{BASE_URL}/api/groups", headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code == 200

    def test_backup_router_mounted_under_api(self, api_client, session):
        _, tok, _ = session
        r = api_client.post(f"{BASE_URL}/api/backup/create",
                            headers={"Authorization": f"Bearer {tok}"},
                            json={"password": "mountcheck"})
        assert r.status_code == 200
        assert "blob" in r.json()
