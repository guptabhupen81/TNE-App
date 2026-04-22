"""
DailyAssist Backend API Tests
Tests: Auth (OTP flow), Tasks (CRUD), Expenses (CRUD), Invitations, Search
"""
import pytest
import requests
import os
import time
import subprocess
from pathlib import Path
from dotenv import load_dotenv

# Load frontend .env to get EXPO_PUBLIC_BACKEND_URL
frontend_env = Path(__file__).parent.parent.parent / 'frontend' / '.env'
if frontend_env.exists():
    load_dotenv(frontend_env)

BASE_URL = os.environ.get('EXPO_PUBLIC_BACKEND_URL', '').rstrip('/')
if not BASE_URL:
    raise ValueError("EXPO_PUBLIC_BACKEND_URL not set. Check /app/frontend/.env")

def get_otp_from_logs(email: str) -> str:
    """Get OTP from backend logs for given email"""
    try:
        result = subprocess.run(
            ["grep", f"OTP for {email}", "/var/log/supervisor/backend.err.log"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0 and result.stdout:
            # Parse last line: "2026-04-17 15:44:51,557 - server - INFO - OTP for test@example.com: 236286"
            lines = result.stdout.strip().split('\n')
            last_line = lines[-1]
            otp = last_line.split(':')[-1].strip()
            return otp
        return ""
    except Exception as e:
        print(f"Error getting OTP from logs: {e}")
        return ""

class TestAuth:
    """Authentication flow tests - OTP from backend logs"""

    def test_send_otp_success(self, api_client):
        """Test sending OTP to email - NO mock_otp in response"""
        response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={
            "email": "test.user.auth@example.com"
        })
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "mock_otp" not in data, "CRITICAL: mock_otp should NOT be in response (removed in this iteration)"
        assert "message" in data
        assert "email_sent" in data, "Response should contain email_sent field (Resend integration)"
        assert isinstance(data["email_sent"], bool), "email_sent should be boolean"
        print(f"✓ OTP sent successfully (no mock_otp in response), email_sent: {data['email_sent']}")

    def test_verify_otp_and_login(self, api_client, test_user_session):
        """Test OTP verification and session creation"""
        email, otp, session_token, user = test_user_session
        
        assert session_token is not None, "Session token should be returned"
        assert user is not None, "User data should be returned"
        assert user["email"] == email
        assert "user_id" in user
        print(f"✓ OTP verified, session created for {email}")

    def test_get_me_with_valid_token(self, api_client, test_user_session):
        """Test /auth/me with valid session token"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.get(f"{BASE_URL}/api/auth/me", headers={
            "Authorization": f"Bearer {session_token}"
        })
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"
        
        data = response.json()
        assert data["email"] == email
        assert data["user_id"] == user["user_id"]
        print(f"✓ /auth/me returned user data")

    def test_get_me_without_token(self, api_client):
        """Test /auth/me without auth token"""
        response = api_client.get(f"{BASE_URL}/api/auth/me")
        assert response.status_code == 401, "Should return 401 without token"
        print("✓ /auth/me correctly rejects unauthenticated request")

    def test_update_profile_short_name(self, api_client, test_user_session):
        """Test updating user short name"""
        email, otp, session_token, user = test_user_session
        
        new_short_name = f"Tester_{int(time.time())}"
        response = api_client.put(f"{BASE_URL}/api/auth/profile", 
            headers={"Authorization": f"Bearer {session_token}"},
            json={"short_name": new_short_name}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}"
        
        data = response.json()
        assert data["short_name"] == new_short_name
        
        # Verify persistence with GET
        get_response = api_client.get(f"{BASE_URL}/api/auth/me", headers={
            "Authorization": f"Bearer {session_token}"
        })
        assert get_response.status_code == 200
        assert get_response.json()["short_name"] == new_short_name
        print(f"✓ Profile updated and persisted: {new_short_name}")


class TestTasks:
    """Task CRUD operations"""

    def test_create_task_for_self(self, api_client, test_user_session):
        """Test creating a task assigned to self"""
        email, otp, session_token, user = test_user_session
        
        task_text = f"TEST_Task_{int(time.time())}"
        response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": task_text, "assigned_to": "self"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data["text"] == task_text
        assert data["status"] == "pending"
        assert data["assigned_to"] == "self"
        assert data["created_by"] == user["user_id"]
        assert "task_id" in data
        print(f"✓ Task created: {data['task_id']}")

    def test_get_pending_tasks_asc(self, api_client, test_user_session):
        """Test getting pending tasks in ascending order"""
        email, otp, session_token, user = test_user_session
        
        # Create a task first
        task_text = f"TEST_Pending_{int(time.time())}"
        create_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": task_text, "assigned_to": "self"}
        )
        assert create_response.status_code == 200
        created_task = create_response.json()
        
        # Get pending tasks
        response = api_client.get(f"{BASE_URL}/api/tasks?status=pending&sort=asc",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200
        
        tasks = response.json()
        assert isinstance(tasks, list)
        # Verify our task is in the list
        task_ids = [t["task_id"] for t in tasks]
        assert created_task["task_id"] in task_ids
        print(f"✓ Retrieved {len(tasks)} pending tasks")

    def test_complete_tasks_bulk(self, api_client, test_user_session):
        """Test bulk completing tasks"""
        email, otp, session_token, user = test_user_session
        
        # Create 2 tasks
        task_ids = []
        for i in range(2):
            response = api_client.post(f"{BASE_URL}/api/tasks",
                headers={"Authorization": f"Bearer {session_token}"},
                json={"text": f"TEST_Complete_{int(time.time())}_{i}", "assigned_to": "self"}
            )
            assert response.status_code == 200
            task_ids.append(response.json()["task_id"])
        
        # Complete them
        complete_response = api_client.put(f"{BASE_URL}/api/tasks/complete",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"task_ids": task_ids}
        )
        assert complete_response.status_code == 200
        result = complete_response.json()
        assert result["updated"] == 2
        
        # Verify they're in completed list
        get_response = api_client.get(f"{BASE_URL}/api/tasks?status=completed",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert get_response.status_code == 200
        completed_tasks = get_response.json()
        completed_ids = [t["task_id"] for t in completed_tasks]
        assert all(tid in completed_ids for tid in task_ids)
        print(f"✓ Bulk completed {len(task_ids)} tasks and verified persistence")

    def test_create_task_common(self, api_client, test_user_session):
        """Test creating a common task"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"TEST_Common_{int(time.time())}", "assigned_to": "common"}
        )
        assert response.status_code == 200
        
        data = response.json()
        assert data["assigned_to"] == "common"
        assert data["assigned_to_name"] == "Common"
        print(f"✓ Common task created: {data['task_id']}")
    
    def test_task_sorting_asc_desc(self, api_client, test_user_session):
        """Test task sorting returns data in both asc and desc order"""
        email, otp, session_token, user = test_user_session
        
        # Create 2 tasks with slight delay
        task1_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"SORT_Task_1_{int(time.time())}", "assigned_to": "self"}
        )
        assert task1_response.status_code == 200
        task1_id = task1_response.json()["task_id"]
        
        time.sleep(0.1)  # Small delay to ensure different timestamps
        
        task2_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"SORT_Task_2_{int(time.time())}", "assigned_to": "self"}
        )
        assert task2_response.status_code == 200
        task2_id = task2_response.json()["task_id"]
        
        # Get tasks in ascending order (oldest first)
        asc_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending&sort=asc",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert asc_response.status_code == 200
        asc_tasks = asc_response.json()
        assert isinstance(asc_tasks, list)
        assert len(asc_tasks) >= 2, "Should have at least 2 tasks"
        
        # Get tasks in descending order (newest first)
        desc_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending&sort=desc",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert desc_response.status_code == 200
        desc_tasks = desc_response.json()
        assert isinstance(desc_tasks, list)
        assert len(desc_tasks) >= 2, "Should have at least 2 tasks"
        
        # Both should return data (not empty)
        assert len(asc_tasks) == len(desc_tasks), "Both sort orders should return same number of tasks"
        print(f"✓ Task sorting: asc returned {len(asc_tasks)} tasks, desc returned {len(desc_tasks)} tasks")


class TestExpenses:
    """Expense CRUD operations"""

    def test_create_expense_valid_format(self, api_client, test_user_session):
        """Test creating expense with '250 food' format"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": "250 food", "assigned_to": "self"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data["amount"] == 250.0
        assert data["purpose"] == "food"
        assert data["status"] == "pending"
        assert "expense_id" in data
        print(f"✓ Expense created: {data['expense_id']} - ₹{data['amount']} for {data['purpose']}")

    def test_create_expense_invalid_format(self, api_client, test_user_session):
        """Test creating expense with invalid format"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": "invalid format", "assigned_to": "self"}
        )
        assert response.status_code == 400, "Should return 400 for invalid format"
        
        data = response.json()
        assert "detail" in data
        print(f"✓ Invalid format correctly rejected: {data['detail']}")

    def test_get_pending_expenses(self, api_client, test_user_session):
        """Test getting pending expenses"""
        email, otp, session_token, user = test_user_session
        
        # Create an expense first
        create_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"{int(time.time())} test_expense", "assigned_to": "self"}
        )
        assert create_response.status_code == 200
        created_expense = create_response.json()
        
        # Get pending expenses
        response = api_client.get(f"{BASE_URL}/api/expenses?status=pending",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200
        
        expenses = response.json()
        assert isinstance(expenses, list)
        expense_ids = [e["expense_id"] for e in expenses]
        assert created_expense["expense_id"] in expense_ids
        print(f"✓ Retrieved {len(expenses)} pending expenses")

    def test_toggle_expense_status(self, api_client, test_user_session):
        """Test toggling expense from pending to updated"""
        email, otp, session_token, user = test_user_session
        
        # Create expense
        create_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": "500 groceries", "assigned_to": "self"}
        )
        assert create_response.status_code == 200
        expense_id = create_response.json()["expense_id"]
        
        # Toggle to updated
        toggle_response = api_client.put(f"{BASE_URL}/api/expenses/toggle",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"expense_ids": [expense_id]}
        )
        assert toggle_response.status_code == 200
        assert toggle_response.json()["updated"] == 1
        
        # Verify it's in updated list
        get_response = api_client.get(f"{BASE_URL}/api/expenses?status=updated",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert get_response.status_code == 200
        updated_expenses = get_response.json()
        updated_ids = [e["expense_id"] for e in updated_expenses]
        assert expense_id in updated_ids
        print(f"✓ Expense toggled to updated and verified persistence")
    
    def test_expense_sorting_asc_desc(self, api_client, test_user_session):
        """Test expense sorting returns data in both asc and desc order"""
        email, otp, session_token, user = test_user_session
        
        # Create 2 expenses with slight delay
        exp1_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"100 SORT_Expense_1_{int(time.time())}", "assigned_to": "self"}
        )
        assert exp1_response.status_code == 200
        exp1_id = exp1_response.json()["expense_id"]
        
        time.sleep(0.1)  # Small delay to ensure different timestamps
        
        exp2_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"200 SORT_Expense_2_{int(time.time())}", "assigned_to": "self"}
        )
        assert exp2_response.status_code == 200
        exp2_id = exp2_response.json()["expense_id"]
        
        # Get expenses in ascending order (oldest first)
        asc_response = api_client.get(f"{BASE_URL}/api/expenses?status=pending&sort=asc",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert asc_response.status_code == 200
        asc_expenses = asc_response.json()
        assert isinstance(asc_expenses, list)
        assert len(asc_expenses) >= 2, "Should have at least 2 expenses"
        
        # Get expenses in descending order (newest first)
        desc_response = api_client.get(f"{BASE_URL}/api/expenses?status=pending&sort=desc",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert desc_response.status_code == 200
        desc_expenses = desc_response.json()
        assert isinstance(desc_expenses, list)
        assert len(desc_expenses) >= 2, "Should have at least 2 expenses"
        
        # Both should return data (not empty)
        assert len(asc_expenses) == len(desc_expenses), "Both sort orders should return same number of expenses"
        print(f"✓ Expense sorting: asc returned {len(asc_expenses)} expenses, desc returned {len(desc_expenses)} expenses")


class TestInvitations:
    """Invitation flow tests"""

    def test_create_invitation(self, api_client, test_user_session):
        """Test creating an invitation"""
        email, otp, session_token, user = test_user_session
        
        invite_email = f"invite_{int(time.time())}@example.com"
        response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {session_token}"},
            json={
                "to_email": invite_email,
                "access_type": "full",
                "scope": "both"
            }
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert data["to_email"] == invite_email
        assert data["access_type"] == "full"
        assert data["scope"] == "both"
        assert data["status"] == "pending"
        assert "invitation_id" in data
        print(f"✓ Invitation created: {data['invitation_id']}")

    def test_get_invitations(self, api_client, test_user_session):
        """Test getting sent and received invitations"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.get(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200
        
        data = response.json()
        assert "received" in data
        assert "sent" in data
        assert isinstance(data["received"], list)
        assert isinstance(data["sent"], list)
        print(f"✓ Retrieved invitations: {len(data['sent'])} sent, {len(data['received'])} received")

    def test_invitation_flow_new_user_pending(self, api_client):
        """Test invitation to new user stays pending until explicit accept"""
        # User 1 creates account and sends invitation
        user1_email = f"user1_{int(time.time())}@example.com"
        otp1_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": user1_email})
        assert otp1_response.status_code == 200
        time.sleep(0.5)
        otp1 = get_otp_from_logs(user1_email)
        assert otp1, f"Failed to get OTP from logs for {user1_email}"
        
        verify1_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": user1_email, "otp": otp1})
        assert verify1_response.status_code == 200
        user1_token = verify1_response.json()["session_token"]
        
        # User 1 sends invitation to User 2 (who doesn't exist yet)
        user2_email = f"user2_{int(time.time())}@example.com"
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {user1_token}"},
            json={"to_email": user2_email, "access_type": "view", "scope": "task"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        # User 2 creates account (signs up)
        otp2_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": user2_email})
        assert otp2_response.status_code == 200
        time.sleep(0.5)
        otp2 = get_otp_from_logs(user2_email)
        assert otp2, f"Failed to get OTP from logs for {user2_email}"
        
        verify2_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": user2_email, "otp": otp2})
        assert verify2_response.status_code == 200
        user2_token = verify2_response.json()["session_token"]
        
        # User 2 should see the invitation as PENDING (not auto-accepted)
        inv_response = api_client.get(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {user2_token}"}
        )
        assert inv_response.status_code == 200
        invitations = inv_response.json()
        assert len(invitations["received"]) > 0, "User 2 should see received invitation"
        received_inv = invitations["received"][0]
        assert received_inv["status"] == "pending", "Invitation should be pending, not auto-accepted"
        assert received_inv["invitation_id"] == invitation_id
        
        # Connections should be EMPTY (no auto-accept)
        conn_response = api_client.get(f"{BASE_URL}/api/connections",
            headers={"Authorization": f"Bearer {user2_token}"}
        )
        assert conn_response.status_code == 200
        connections = conn_response.json()
        assert len(connections) == 0, "No connections until invitation is explicitly accepted"
        
        # User 2 accepts the invitation
        accept_response = api_client.put(f"{BASE_URL}/api/invitations/{invitation_id}/respond",
            headers={"Authorization": f"Bearer {user2_token}"},
            json={"action": "accept"}
        )
        assert accept_response.status_code == 200
        assert accept_response.json()["status"] == "accepted"
        
        # NOW connections should exist
        conn_response2 = api_client.get(f"{BASE_URL}/api/connections",
            headers={"Authorization": f"Bearer {user2_token}"}
        )
        assert conn_response2.status_code == 200
        connections2 = conn_response2.json()
        assert len(connections2) > 0, "Connection should exist after explicit accept"
        print(f"✓ Invitation flow: new user signup -> invitation stays pending -> explicit accept -> connection created")
    
    def test_invitation_to_existing_user(self, api_client):
        """Test invitation to existing user appears in their received list"""
        # User A creates account
        userA_email = f"userA_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)
        otpA = get_otp_from_logs(userA_email)
        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        
        # User B creates account (already exists)
        userB_email = f"userB_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)
        otpB = get_otp_from_logs(userB_email)
        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        
        # User A sends invitation to User B (who already exists)
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"to_email": userB_email, "access_type": "full", "scope": "both"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        # User B should see the invitation in received list
        invB_response = api_client.get(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userB_token}"}
        )
        assert invB_response.status_code == 200
        invitations = invB_response.json()
        assert len(invitations["received"]) > 0, "User B should see received invitation"
        
        # Find the invitation from User A
        received_inv = next((inv for inv in invitations["received"] if inv["invitation_id"] == invitation_id), None)
        assert received_inv is not None, "Invitation from User A should be in User B's received list"
        assert received_inv["status"] == "pending"
        assert received_inv["from_user_email"] == userA_email
        print(f"✓ Invitation to existing user: User A invites User B -> User B sees it in received list as pending")


class TestTaskVisibility:
    """Task visibility tests - User A should NOT see User B's self-tasks"""
    
    def test_user_cannot_see_other_user_self_tasks(self, api_client):
        """CRITICAL: User A should NOT see User B's self-tasks"""
        # Create User A
        userA_email = f"userA_visibility_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        userA_id = verifyA_response.json()["user"]["user_id"]
        
        # Create User B
        userB_email = f"userB_visibility_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        userB_id = verifyB_response.json()["user"]["user_id"]
        
        # User B creates a SELF task
        userB_task_text = f"UserB_SELF_Task_{int(time.time())}"
        taskB_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"text": userB_task_text, "assigned_to": "self"}
        )
        assert taskB_response.status_code == 200
        taskB_id = taskB_response.json()["task_id"]
        
        # User A gets their tasks - should NOT see User B's self-task
        tasksA_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending",
            headers={"Authorization": f"Bearer {userA_token}"}
        )
        assert tasksA_response.status_code == 200
        tasksA = tasksA_response.json()
        taskA_ids = [t["task_id"] for t in tasksA]
        
        assert taskB_id not in taskA_ids, f"CRITICAL BUG: User A can see User B's self-task! Task IDs in User A's list: {taskA_ids}"
        print(f"✓ PASS: User A cannot see User B's self-task (task_id: {taskB_id})")
    
    def test_user_can_see_tasks_assigned_to_them(self, api_client):
        """User A should see tasks assigned to them by User B"""
        # Create User A and User B
        userA_email = f"userA_assigned_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        userA_id = verifyA_response.json()["user"]["user_id"]
        
        userB_email = f"userB_assigned_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        userB_id = verifyB_response.json()["user"]["user_id"]
        
        # User B creates invitation to User A and User A accepts
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"to_email": userA_email, "access_type": "full", "scope": "task"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        accept_response = api_client.put(f"{BASE_URL}/api/invitations/{invitation_id}/respond",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"action": "accept"}
        )
        assert accept_response.status_code == 200
        
        # User B creates a task assigned to User A
        task_text = f"Task_for_UserA_{int(time.time())}"
        taskB_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"text": task_text, "assigned_to": userA_id}
        )
        assert taskB_response.status_code == 200
        task_id = taskB_response.json()["task_id"]
        
        # User A gets their tasks - SHOULD see the task assigned to them
        tasksA_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending",
            headers={"Authorization": f"Bearer {userA_token}"}
        )
        assert tasksA_response.status_code == 200
        tasksA = tasksA_response.json()
        taskA_ids = [t["task_id"] for t in tasksA]
        
        assert task_id in taskA_ids, f"BUG: User A cannot see task assigned to them! Task ID: {task_id}, User A's tasks: {taskA_ids}"
        print(f"✓ PASS: User A can see task assigned to them by User B (task_id: {task_id})")
    
    def test_common_tasks_visible_to_connections(self, api_client):
        """Common tasks from connections should be visible"""
        # Create User A and User B
        userA_email = f"userA_common_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        
        userB_email = f"userB_common_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        
        # User A invites User B and User B accepts
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"to_email": userB_email, "access_type": "full", "scope": "task"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        accept_response = api_client.put(f"{BASE_URL}/api/invitations/{invitation_id}/respond",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"action": "accept"}
        )
        assert accept_response.status_code == 200
        
        # User A creates a COMMON task
        common_task_text = f"Common_Task_{int(time.time())}"
        taskA_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"text": common_task_text, "assigned_to": "common"}
        )
        assert taskA_response.status_code == 200
        common_task_id = taskA_response.json()["task_id"]
        
        # User B gets their tasks - SHOULD see the common task from User A (they're connected)
        tasksB_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending",
            headers={"Authorization": f"Bearer {userB_token}"}
        )
        assert tasksB_response.status_code == 200
        tasksB = tasksB_response.json()
        taskB_ids = [t["task_id"] for t in tasksB]
        
        assert common_task_id in taskB_ids, f"BUG: User B cannot see common task from connected User A! Task ID: {common_task_id}, User B's tasks: {taskB_ids}"
        print(f"✓ PASS: User B can see common task from connected User A (task_id: {common_task_id})")


class TestExpenseVisibility:
    """Expense visibility tests - similar to tasks but no 'common' option"""
    
    def test_user_cannot_see_other_user_self_expenses(self, api_client):
        """CRITICAL: User A should NOT see User B's self-expenses"""
        # Create User A
        userA_email = f"userA_exp_vis_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        
        # Create User B
        userB_email = f"userB_exp_vis_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        
        # User B creates a SELF expense
        userB_expense_text = f"500 UserB_SELF_Expense_{int(time.time())}"
        expB_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"text": userB_expense_text, "assigned_to": "self"}
        )
        assert expB_response.status_code == 200
        expB_id = expB_response.json()["expense_id"]
        
        # User A gets their expenses - should NOT see User B's self-expense
        expensesA_response = api_client.get(f"{BASE_URL}/api/expenses?status=pending",
            headers={"Authorization": f"Bearer {userA_token}"}
        )
        assert expensesA_response.status_code == 200
        expensesA = expensesA_response.json()
        expenseA_ids = [e["expense_id"] for e in expensesA]
        
        assert expB_id not in expenseA_ids, f"CRITICAL BUG: User A can see User B's self-expense! Expense IDs in User A's list: {expenseA_ids}"
        print(f"✓ PASS: User A cannot see User B's self-expense (expense_id: {expB_id})")
    
    def test_user_can_see_expenses_assigned_to_them(self, api_client):
        """User A should see expenses assigned to them by User B"""
        # Create User A and User B
        userA_email = f"userA_exp_assigned_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        userA_id = verifyA_response.json()["user"]["user_id"]
        
        userB_email = f"userB_exp_assigned_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        
        # User B invites User A and User A accepts
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"to_email": userA_email, "access_type": "full", "scope": "expense"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        accept_response = api_client.put(f"{BASE_URL}/api/invitations/{invitation_id}/respond",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"action": "accept"}
        )
        assert accept_response.status_code == 200
        
        # User B creates an expense assigned to User A
        expense_text = f"750 Expense_for_UserA_{int(time.time())}"
        expB_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"text": expense_text, "assigned_to": userA_id}
        )
        assert expB_response.status_code == 200
        expense_id = expB_response.json()["expense_id"]
        
        # User A gets their expenses - SHOULD see the expense assigned to them
        expensesA_response = api_client.get(f"{BASE_URL}/api/expenses?status=pending",
            headers={"Authorization": f"Bearer {userA_token}"}
        )
        assert expensesA_response.status_code == 200
        expensesA = expensesA_response.json()
        expenseA_ids = [e["expense_id"] for e in expensesA]
        
        assert expense_id in expenseA_ids, f"BUG: User A cannot see expense assigned to them! Expense ID: {expense_id}, User A's expenses: {expenseA_ids}"
        print(f"✓ PASS: User A can see expense assigned to them by User B (expense_id: {expense_id})")


class TestSearch:
    """Search functionality tests"""

    def test_search_tasks(self, api_client, test_user_session):
        """Test searching tasks"""
        email, otp, session_token, user = test_user_session
        
        # Create a task with unique text
        unique_text = f"SEARCHTEST_{int(time.time())}"
        create_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": unique_text, "assigned_to": "self"}
        )
        assert create_response.status_code == 200
        
        # Search for it
        search_response = api_client.get(f"{BASE_URL}/api/search?q={unique_text}",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert search_response.status_code == 200
        
        data = search_response.json()
        assert "tasks" in data
        assert "expenses" in data
        assert len(data["tasks"]) > 0
        assert any(t["text"] == unique_text for t in data["tasks"])
        print(f"✓ Search found task: {unique_text}")

    def test_search_expenses(self, api_client, test_user_session):
        """Test searching expenses"""
        email, otp, session_token, user = test_user_session
        
        # Create expense with unique purpose
        unique_purpose = f"searchtest_{int(time.time())}"
        create_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"100 {unique_purpose}", "assigned_to": "self"}
        )
        assert create_response.status_code == 200
        
        # Search for it
        search_response = api_client.get(f"{BASE_URL}/api/search?q={unique_purpose}",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert search_response.status_code == 200
        
        data = search_response.json()
        assert "expenses" in data
        assert len(data["expenses"]) > 0
        assert any(e["purpose"] == unique_purpose for e in data["expenses"])
        print(f"✓ Search found expense: {unique_purpose}")



class TestTaskFilters:
    """Task filter functionality tests - NEW FEATURE"""
    
    def test_filter_self_tasks(self, api_client, test_user_session):
        """Test filter=self returns only self-assigned tasks"""
        email, otp, session_token, user = test_user_session
        
        # Create self task
        self_task_text = f"FILTER_SELF_{int(time.time())}"
        self_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": self_task_text, "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_task_id = self_response.json()["task_id"]
        
        # Create common task
        common_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"FILTER_COMMON_{int(time.time())}", "assigned_to": "common"}
        )
        assert common_response.status_code == 200
        common_task_id = common_response.json()["task_id"]
        
        # Get tasks with filter=self
        filter_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending&filter=self",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_tasks = filter_response.json()
        assert isinstance(filtered_tasks, list)
        
        # Verify self task is in results
        task_ids = [t["task_id"] for t in filtered_tasks]
        assert self_task_id in task_ids, f"Self task should be in filter=self results"
        
        # Verify common task is NOT in results
        assert common_task_id not in task_ids, f"Common task should NOT be in filter=self results"
        
        # Verify all tasks have assigned_to='self'
        for task in filtered_tasks:
            assert task["assigned_to"] == "self", f"All tasks should have assigned_to='self', got {task['assigned_to']}"
        
        print(f"✓ filter=self returned {len(filtered_tasks)} self-assigned tasks (verified self task present, common task absent)")
    
    def test_filter_common_tasks(self, api_client, test_user_session):
        """Test filter=common returns only common tasks"""
        email, otp, session_token, user = test_user_session
        
        # Create self task
        self_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"FILTER_SELF_{int(time.time())}", "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_task_id = self_response.json()["task_id"]
        
        # Create common task
        common_task_text = f"FILTER_COMMON_{int(time.time())}"
        common_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": common_task_text, "assigned_to": "common"}
        )
        assert common_response.status_code == 200
        common_task_id = common_response.json()["task_id"]
        
        # Get tasks with filter=common
        filter_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending&filter=common",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_tasks = filter_response.json()
        assert isinstance(filtered_tasks, list)
        
        # Verify common task is in results
        task_ids = [t["task_id"] for t in filtered_tasks]
        assert common_task_id in task_ids, f"Common task should be in filter=common results"
        
        # Verify self task is NOT in results
        assert self_task_id not in task_ids, f"Self task should NOT be in filter=common results"
        
        # Verify all tasks have assigned_to='common'
        for task in filtered_tasks:
            assert task["assigned_to"] == "common", f"All tasks should have assigned_to='common', got {task['assigned_to']}"
        
        print(f"✓ filter=common returned {len(filtered_tasks)} common tasks (verified common task present, self task absent)")
    
    def test_filter_by_user_id(self, api_client):
        """Test filter=<user_id> returns tasks assigned to that user"""
        # Create User A and User B
        userA_email = f"userA_filter_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        userA_id = verifyA_response.json()["user"]["user_id"]
        
        userB_email = f"userB_filter_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        userB_id = verifyB_response.json()["user"]["user_id"]
        
        # User A invites User B and User B accepts
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"to_email": userB_email, "access_type": "full", "scope": "task"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        accept_response = api_client.put(f"{BASE_URL}/api/invitations/{invitation_id}/respond",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"action": "accept"}
        )
        assert accept_response.status_code == 200
        
        # User A creates tasks: self, common, assigned to User B
        self_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"text": f"FILTER_SELF_{int(time.time())}", "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_task_id = self_response.json()["task_id"]
        
        common_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"text": f"FILTER_COMMON_{int(time.time())}", "assigned_to": "common"}
        )
        assert common_response.status_code == 200
        common_task_id = common_response.json()["task_id"]
        
        userB_task_text = f"FILTER_USERB_{int(time.time())}"
        userB_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"text": userB_task_text, "assigned_to": userB_id}
        )
        assert userB_response.status_code == 200
        userB_task_id = userB_response.json()["task_id"]
        
        # User A gets tasks with filter=<userB_id>
        filter_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending&filter={userB_id}",
            headers={"Authorization": f"Bearer {userA_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_tasks = filter_response.json()
        assert isinstance(filtered_tasks, list)
        
        # Verify task assigned to User B is in results
        task_ids = [t["task_id"] for t in filtered_tasks]
        assert userB_task_id in task_ids, f"Task assigned to User B should be in filter={userB_id} results"
        
        # Verify self and common tasks are NOT in results
        assert self_task_id not in task_ids, f"Self task should NOT be in filter={userB_id} results"
        assert common_task_id not in task_ids, f"Common task should NOT be in filter={userB_id} results"
        
        print(f"✓ filter={userB_id} returned {len(filtered_tasks)} tasks assigned to User B (verified User B task present, self/common absent)")
    
    def test_filter_works_with_completed_status(self, api_client, test_user_session):
        """Test filter works with completed tasks"""
        email, otp, session_token, user = test_user_session
        
        # Create and complete self task
        self_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"FILTER_SELF_COMPLETE_{int(time.time())}", "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_task_id = self_response.json()["task_id"]
        
        # Create and complete common task
        common_response = api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"FILTER_COMMON_COMPLETE_{int(time.time())}", "assigned_to": "common"}
        )
        assert common_response.status_code == 200
        common_task_id = common_response.json()["task_id"]
        
        # Complete both tasks
        complete_response = api_client.put(f"{BASE_URL}/api/tasks/complete",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"task_ids": [self_task_id, common_task_id]}
        )
        assert complete_response.status_code == 200
        
        # Get completed tasks with filter=self
        filter_response = api_client.get(f"{BASE_URL}/api/tasks?status=completed&filter=self",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_tasks = filter_response.json()
        task_ids = [t["task_id"] for t in filtered_tasks]
        
        # Verify self task is in results, common task is not
        assert self_task_id in task_ids, f"Completed self task should be in filter=self results"
        assert common_task_id not in task_ids, f"Completed common task should NOT be in filter=self results"
        
        print(f"✓ filter=self works with status=completed (verified self task present, common task absent)")


class TestExpenseFilters:
    """Expense filter functionality tests - NEW FEATURE"""
    
    def test_filter_self_expenses(self, api_client, test_user_session):
        """Test filter=self returns only self-assigned expenses"""
        email, otp, session_token, user = test_user_session
        user_id = user["user_id"]
        
        # Create self expense
        self_expense_text = f"100 FILTER_SELF_{int(time.time())}"
        self_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": self_expense_text, "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_expense_id = self_response.json()["expense_id"]
        
        # Get expenses with filter=self
        filter_response = api_client.get(f"{BASE_URL}/api/expenses?status=pending&filter=self",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_expenses = filter_response.json()
        assert isinstance(filtered_expenses, list)
        
        # Verify self expense is in results
        expense_ids = [e["expense_id"] for e in filtered_expenses]
        assert self_expense_id in expense_ids, f"Self expense should be in filter=self results"
        
        # Verify all expenses have assigned_to='self'
        for expense in filtered_expenses:
            assert expense["assigned_to"] == "self", f"All expenses should have assigned_to='self', got {expense['assigned_to']}"
        
        print(f"✓ filter=self returned {len(filtered_expenses)} self-assigned expenses")
    
    def test_filter_by_user_id_expenses(self, api_client):
        """Test filter=<user_id> returns expenses assigned to that user"""
        # Create User A and User B
        userA_email = f"userA_exp_filter_{int(time.time())}@example.com"
        otpA_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userA_email})
        assert otpA_response.status_code == 200
        time.sleep(0.5)

        otpA = get_otp_from_logs(userA_email)

        assert otpA, f"Failed to get OTP from logs for {userA_email}"
        verifyA_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userA_email, "otp": otpA})
        assert verifyA_response.status_code == 200
        userA_token = verifyA_response.json()["session_token"]
        userA_id = verifyA_response.json()["user"]["user_id"]
        
        userB_email = f"userB_exp_filter_{int(time.time())}@example.com"
        otpB_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": userB_email})
        assert otpB_response.status_code == 200
        time.sleep(0.5)

        otpB = get_otp_from_logs(userB_email)

        assert otpB, f"Failed to get OTP from logs for {userB_email}"
        verifyB_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": userB_email, "otp": otpB})
        assert verifyB_response.status_code == 200
        userB_token = verifyB_response.json()["session_token"]
        userB_id = verifyB_response.json()["user"]["user_id"]
        
        # User A invites User B and User B accepts
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"to_email": userB_email, "access_type": "full", "scope": "expense"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        accept_response = api_client.put(f"{BASE_URL}/api/invitations/{invitation_id}/respond",
            headers={"Authorization": f"Bearer {userB_token}"},
            json={"action": "accept"}
        )
        assert accept_response.status_code == 200
        
        # User A creates expenses: self and assigned to User B
        self_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"text": f"100 FILTER_SELF_{int(time.time())}", "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_expense_id = self_response.json()["expense_id"]
        
        userB_expense_text = f"200 FILTER_USERB_{int(time.time())}"
        userB_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {userA_token}"},
            json={"text": userB_expense_text, "assigned_to": userB_id}
        )
        assert userB_response.status_code == 200
        userB_expense_id = userB_response.json()["expense_id"]
        
        # User A gets expenses with filter=<userB_id>
        filter_response = api_client.get(f"{BASE_URL}/api/expenses?status=pending&filter={userB_id}",
            headers={"Authorization": f"Bearer {userA_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_expenses = filter_response.json()
        assert isinstance(filtered_expenses, list)
        
        # Verify expense assigned to User B is in results
        expense_ids = [e["expense_id"] for e in filtered_expenses]
        assert userB_expense_id in expense_ids, f"Expense assigned to User B should be in filter={userB_id} results"
        
        # Verify self expense is NOT in results
        assert self_expense_id not in expense_ids, f"Self expense should NOT be in filter={userB_id} results"
        
        print(f"✓ filter={userB_id} returned {len(filtered_expenses)} expenses assigned to User B (verified User B expense present, self absent)")
    
    def test_filter_works_with_updated_status(self, api_client, test_user_session):
        """Test filter works with updated expenses"""
        email, otp, session_token, user = test_user_session
        
        # Create and mark as updated self expense
        self_response = api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"300 FILTER_SELF_UPDATED_{int(time.time())}", "assigned_to": "self"}
        )
        assert self_response.status_code == 200
        self_expense_id = self_response.json()["expense_id"]
        
        # Mark as updated
        toggle_response = api_client.put(f"{BASE_URL}/api/expenses/toggle",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"expense_ids": [self_expense_id]}
        )
        assert toggle_response.status_code == 200
        
        # Get updated expenses with filter=self
        filter_response = api_client.get(f"{BASE_URL}/api/expenses?status=updated&filter=self",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert filter_response.status_code == 200
        
        filtered_expenses = filter_response.json()
        expense_ids = [e["expense_id"] for e in filtered_expenses]
        
        # Verify self expense is in results
        assert self_expense_id in expense_ids, f"Updated self expense should be in filter=self results"
        
        print(f"✓ filter=self works with status=updated (verified self expense present)")



class TestBackup:
    """Backup & Restore feature tests - WhatsApp-style encrypted backup"""
    
    def test_create_backup_success(self, api_client, test_user_session):
        """Test creating encrypted backup with password"""
        email, otp, session_token, user = test_user_session
        
        # Create some test data first
        api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"TEST_BACKUP_TASK_{int(time.time())}", "assigned_to": "self"}
        )
        api_client.post(f"{BASE_URL}/api/expenses",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": f"100 TEST_BACKUP_EXPENSE_{int(time.time())}", "assigned_to": "self"}
        )
        
        # Create backup
        response = api_client.post(f"{BASE_URL}/api/backup/create",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "test1234"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "backup_id" in data
        assert "size_kb" in data
        assert "task_count" in data
        assert "expense_count" in data
        assert "created_at" in data
        assert data["task_count"] >= 1, "Should have at least 1 task"
        assert data["expense_count"] >= 1, "Should have at least 1 expense"
        print(f"✓ Backup created: {data['backup_id']} ({data['size_kb']}KB, {data['task_count']} tasks, {data['expense_count']} expenses)")
    
    def test_create_backup_short_password(self, api_client, test_user_session):
        """Test creating backup with short password (should fail)"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.post(f"{BASE_URL}/api/backup/create",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "123"}
        )
        assert response.status_code == 400, f"Expected 400 for short password, got {response.status_code}"
        
        data = response.json()
        assert "detail" in data
        assert "at least 4 characters" in data["detail"].lower()
        print(f"✓ Short password correctly rejected: {data['detail']}")
    
    def test_list_backups(self, api_client, test_user_session):
        """Test listing backups (without data blob)"""
        email, otp, session_token, user = test_user_session
        
        # Create a backup first
        create_response = api_client.post(f"{BASE_URL}/api/backup/create",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "test1234"}
        )
        assert create_response.status_code == 200
        backup_id = create_response.json()["backup_id"]
        
        # List backups
        response = api_client.get(f"{BASE_URL}/api/backup/list",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert isinstance(data, list), "Should return list of backups"
        assert len(data) > 0, "Should have at least 1 backup"
        
        # Verify backup structure (no data blob)
        backup = data[0]
        assert "backup_id" in backup
        assert "size_kb" in backup
        assert "task_count" in backup
        assert "expense_count" in backup
        assert "created_at" in backup
        assert "uploaded_to_drive" in backup
        assert "data" not in backup, "CRITICAL: data blob should NOT be in list response"
        
        # Verify our backup is in the list
        backup_ids = [b["backup_id"] for b in data]
        assert backup_id in backup_ids, f"Created backup {backup_id} should be in list"
        print(f"✓ Listed {len(data)} backups (verified no data blob in response)")
    
    def test_restore_backup_success(self, api_client, test_user_session):
        """Test restoring backup with correct password"""
        email, otp, session_token, user = test_user_session
        
        # Create test data
        task_text = f"TEST_RESTORE_TASK_{int(time.time())}"
        api_client.post(f"{BASE_URL}/api/tasks",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"text": task_text, "assigned_to": "self"}
        )
        
        # Create backup
        backup_response = api_client.post(f"{BASE_URL}/api/backup/create",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "restore1234"}
        )
        assert backup_response.status_code == 200
        backup_id = backup_response.json()["backup_id"]
        task_count = backup_response.json()["task_count"]
        expense_count = backup_response.json()["expense_count"]
        
        # Delete all tasks (to verify restore works)
        tasks_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        tasks = tasks_response.json()
        if tasks:
            task_ids = [t["task_id"] for t in tasks]
            api_client.put(f"{BASE_URL}/api/tasks/complete",
                headers={"Authorization": f"Bearer {session_token}"},
                json={"task_ids": task_ids}
            )
        
        # Restore backup
        restore_response = api_client.post(f"{BASE_URL}/api/backup/restore",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "restore1234", "backup_id": backup_id}
        )
        assert restore_response.status_code == 200, f"Expected 200, got {restore_response.status_code}: {restore_response.text}"
        
        data = restore_response.json()
        assert "message" in data
        assert "tasks_restored" in data
        assert "expenses_restored" in data
        assert data["tasks_restored"] == task_count
        assert data["expenses_restored"] == expense_count
        
        # Verify data was restored
        verify_response = api_client.get(f"{BASE_URL}/api/tasks?status=pending",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        restored_tasks = verify_response.json()
        assert len(restored_tasks) == task_count, f"Should have {task_count} restored tasks"
        print(f"✓ Backup restored: {data['tasks_restored']} tasks, {data['expenses_restored']} expenses")
    
    def test_restore_backup_wrong_password(self, api_client, test_user_session):
        """Test restoring backup with wrong password (should fail)"""
        email, otp, session_token, user = test_user_session
        
        # Create backup
        backup_response = api_client.post(f"{BASE_URL}/api/backup/create",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "correct1234"}
        )
        assert backup_response.status_code == 200
        backup_id = backup_response.json()["backup_id"]
        
        # Try to restore with wrong password
        restore_response = api_client.post(f"{BASE_URL}/api/backup/restore",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"password": "wrong1234", "backup_id": backup_id}
        )
        assert restore_response.status_code == 400, f"Expected 400 for wrong password, got {restore_response.status_code}"
        
        data = restore_response.json()
        assert "detail" in data
        assert "wrong password" in data["detail"].lower() or "corrupted" in data["detail"].lower()
        print(f"✓ Wrong password correctly rejected: {data['detail']}")
    
    def test_get_schedule_default(self, api_client, test_user_session):
        """Test getting backup schedule (default: disabled)"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.get(f"{BASE_URL}/api/backup/schedule",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "enabled" in data
        assert "hour" in data
        assert "has_password" in data
        assert "last_auto_backup" in data
        assert isinstance(data["enabled"], bool)
        assert isinstance(data["hour"], int)
        assert isinstance(data["has_password"], bool)
        print(f"✓ Schedule retrieved: enabled={data['enabled']}, hour={data['hour']}, has_password={data['has_password']}")
    
    def test_set_schedule_enable(self, api_client, test_user_session):
        """Test setting daily backup schedule"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.put(f"{BASE_URL}/api/backup/schedule",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"enabled": True, "hour": 2, "password": "schedule1234"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "enabled" in data
        assert "hour" in data
        assert data["enabled"] == True
        assert data["hour"] == 2
        
        # Verify schedule was saved
        verify_response = api_client.get(f"{BASE_URL}/api/backup/schedule",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        verify_data = verify_response.json()
        assert verify_data["enabled"] == True
        assert verify_data["hour"] == 2
        assert verify_data["has_password"] == True
        print(f"✓ Schedule set: enabled={data['enabled']}, hour={data['hour']}")
    
    def test_auto_backup_not_scheduled(self, api_client, test_user_session):
        """Test auto-backup when not scheduled (should skip)"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.post(f"{BASE_URL}/api/backup/auto",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "backed_up" in data
        assert "reason" in data
        assert data["backed_up"] == False
        assert data["reason"] == "not_scheduled"
        print(f"✓ Auto-backup skipped (not scheduled): {data['reason']}")
    
    def test_auto_backup_too_recent(self, api_client, test_user_session):
        """Test auto-backup when last backup was recent (should skip)"""
        email, otp, session_token, user = test_user_session
        
        # Enable schedule with password
        api_client.put(f"{BASE_URL}/api/backup/schedule",
            headers={"Authorization": f"Bearer {session_token}"},
            json={"enabled": True, "hour": 2, "password": "auto1234"}
        )
        
        # Trigger auto-backup (should create backup)
        first_response = api_client.post(f"{BASE_URL}/api/backup/auto",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert first_response.status_code == 200
        first_data = first_response.json()
        assert first_data["backed_up"] == True, "First auto-backup should succeed"
        
        # Trigger again immediately (should skip - too recent)
        second_response = api_client.post(f"{BASE_URL}/api/backup/auto",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert second_response.status_code == 200
        second_data = second_response.json()
        assert second_data["backed_up"] == False
        assert second_data["reason"] == "too_recent"
        print(f"✓ Auto-backup skipped (too recent): {second_data['reason']}")
    
    def test_drive_status_not_configured(self, api_client, test_user_session):
        """Test Google Drive status (should be not configured)"""
        email, otp, session_token, user = test_user_session
        
        response = api_client.get(f"{BASE_URL}/api/drive/status",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "configured" in data
        assert "connected" in data
        assert data["configured"] == False, "Google Drive should not be configured (no GOOGLE_CLIENT_ID in .env)"
        assert data["connected"] == False
        print(f"✓ Drive status: configured={data['configured']}, connected={data['connected']}")
    
    def test_backup_max_10_per_user(self, api_client, test_user_session):
        """Test that only last 10 backups are kept per user"""
        email, otp, session_token, user = test_user_session
        
        # Create 12 backups
        backup_ids = []
        for i in range(12):
            response = api_client.post(f"{BASE_URL}/api/backup/create",
                headers={"Authorization": f"Bearer {session_token}"},
                json={"password": f"test{i}"}
            )
            assert response.status_code == 200
            backup_ids.append(response.json()["backup_id"])
            time.sleep(0.1)  # Small delay to ensure different timestamps
        
        # List backups
        list_response = api_client.get(f"{BASE_URL}/api/backup/list",
            headers={"Authorization": f"Bearer {session_token}"}
        )
        assert list_response.status_code == 200
        backups = list_response.json()
        
        # Should have max 10 backups
        assert len(backups) <= 10, f"Should have max 10 backups, got {len(backups)}"
        
        # First 2 backups should be deleted
        current_ids = [b["backup_id"] for b in backups]
        assert backup_ids[0] not in current_ids, "First backup should be deleted (oldest)"
        assert backup_ids[1] not in current_ids, "Second backup should be deleted"
        assert backup_ids[-1] in current_ids, "Last backup should be present (newest)"
        print(f"✓ Max 10 backups enforced: {len(backups)} backups kept, oldest 2 deleted")


# Fixtures
@pytest.fixture
def api_client():
    """Shared requests session"""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture
def test_user_session(api_client):
    """Create a test user and return session token - OTP from backend logs"""
    email = f"test_{int(time.time())}@example.com"
    
    # Send OTP
    otp_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": email})
    assert otp_response.status_code == 200, f"Failed to send OTP: {otp_response.text}"
    
    # Get OTP from backend logs
    time.sleep(0.5)  # Wait for log to be written
    otp = get_otp_from_logs(email)
    assert otp, f"Failed to get OTP from logs for {email}"
    assert len(otp) == 6, f"OTP should be 6 digits, got: {otp}"
    
    # Verify OTP
    verify_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": email, "otp": otp})
    assert verify_response.status_code == 200, f"Failed to verify OTP: {verify_response.text}"
    
    data = verify_response.json()
    session_token = data["session_token"]
    user = data["user"]
    
    return email, otp, session_token, user
