"""
DailyAssist Backend API Tests
Tests: Auth (OTP flow), Tasks (CRUD), Expenses (CRUD), Invitations, Search
"""
import pytest
import requests
import os
import time
from pathlib import Path
from dotenv import load_dotenv

# Load frontend .env to get EXPO_PUBLIC_BACKEND_URL
frontend_env = Path(__file__).parent.parent.parent / 'frontend' / '.env'
if frontend_env.exists():
    load_dotenv(frontend_env)

BASE_URL = os.environ.get('EXPO_PUBLIC_BACKEND_URL', '').rstrip('/')
if not BASE_URL:
    raise ValueError("EXPO_PUBLIC_BACKEND_URL not set. Check /app/frontend/.env")

class TestAuth:
    """Authentication flow tests - Mock OTP"""

    def test_send_otp_success(self, api_client):
        """Test sending OTP to email"""
        response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={
            "email": "test.user.auth@example.com"
        })
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        
        data = response.json()
        assert "mock_otp" in data, "Response should contain mock_otp"
        assert "message" in data
        assert "email_sent" in data, "Response should contain email_sent field (Resend integration)"
        assert isinstance(data["email_sent"], bool), "email_sent should be boolean"
        assert len(data["mock_otp"]) == 6, "OTP should be 6 digits"
        print(f"✓ OTP sent successfully: {data['mock_otp']}, email_sent: {data['email_sent']}")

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

    def test_invitation_flow_accept(self, api_client):
        """Test full invitation flow: send -> receive -> accept"""
        # User 1 creates account and sends invitation
        user1_email = f"user1_{int(time.time())}@example.com"
        otp1_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": user1_email})
        assert otp1_response.status_code == 200
        otp1 = otp1_response.json()["mock_otp"]
        
        verify1_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": user1_email, "otp": otp1})
        assert verify1_response.status_code == 200
        user1_token = verify1_response.json()["session_token"]
        
        # User 1 sends invitation to User 2
        user2_email = f"user2_{int(time.time())}@example.com"
        invite_response = api_client.post(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {user1_token}"},
            json={"to_email": user2_email, "access_type": "view", "scope": "task"}
        )
        assert invite_response.status_code == 200
        invitation_id = invite_response.json()["invitation_id"]
        
        # User 2 creates account
        otp2_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": user2_email})
        assert otp2_response.status_code == 200
        otp2 = otp2_response.json()["mock_otp"]
        
        verify2_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": user2_email, "otp": otp2})
        assert verify2_response.status_code == 200
        user2_token = verify2_response.json()["session_token"]
        
        # User 2 should see the invitation (auto-accepted on signup)
        inv_response = api_client.get(f"{BASE_URL}/api/invitations",
            headers={"Authorization": f"Bearer {user2_token}"}
        )
        assert inv_response.status_code == 200
        
        # Check connections
        conn_response = api_client.get(f"{BASE_URL}/api/connections",
            headers={"Authorization": f"Bearer {user2_token}"}
        )
        assert conn_response.status_code == 200
        connections = conn_response.json()
        assert len(connections) > 0
        print(f"✓ Invitation flow completed: sent -> auto-accepted on signup -> {len(connections)} connections")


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


# Fixtures
@pytest.fixture
def api_client():
    """Shared requests session"""
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    return session


@pytest.fixture
def test_user_session(api_client):
    """Create a test user and return session token"""
    email = f"test_{int(time.time())}@example.com"
    
    # Send OTP
    otp_response = api_client.post(f"{BASE_URL}/api/auth/send-otp", json={"email": email})
    assert otp_response.status_code == 200, f"Failed to send OTP: {otp_response.text}"
    otp = otp_response.json()["mock_otp"]
    
    # Verify OTP
    verify_response = api_client.post(f"{BASE_URL}/api/auth/verify-otp", json={"email": email, "otp": otp})
    assert verify_response.status_code == 200, f"Failed to verify OTP: {verify_response.text}"
    
    data = verify_response.json()
    session_token = data["session_token"]
    user = data["user"]
    
    return email, otp, session_token, user
