# Auth Testing Playbook for DailyAssist

## Step 1: Create Test User & Session
```bash
mongosh --eval "
use('test_database');
var userId = 'test-user-' + Date.now();
var sessionToken = 'test_session_' + Date.now();
db.users.insertOne({
  user_id: userId,
  email: 'test.user.' + Date.now() + '@example.com',
  name: 'Test User',
  short_name: 'Tester',
  picture: '',
  created_at: new Date().toISOString()
});
db.user_sessions.insertOne({
  user_id: userId,
  session_token: sessionToken,
  expires_at: new Date(Date.now() + 7*24*60*60*1000).toISOString(),
  created_at: new Date().toISOString()
});
print('Session token: ' + sessionToken);
print('User ID: ' + userId);
"
```

## Step 2: Test Backend API
```bash
# Test auth endpoint
curl -X GET "https://assist-manage-app.preview.emergentagent.com/api/auth/me" \
  -H "Authorization: Bearer YOUR_SESSION_TOKEN"

# Test task creation
curl -X POST "https://assist-manage-app.preview.emergentagent.com/api/tasks" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_SESSION_TOKEN" \
  -d '{"text": "Test Task", "assigned_to": "self"}'
```

## Step 3: Browser Testing
```python
# Set cookie and navigate
await page.context.add_cookies([{
    "name": "session_token",
    "value": "YOUR_SESSION_TOKEN",
    "domain": "assist-manage-app.preview.emergentagent.com",
    "path": "/",
    "httpOnly": True,
    "secure": True,
    "sameSite": "None"
}])
await page.goto("https://assist-manage-app.preview.emergentagent.com")
```

## Auth Flow for Mobile
1. User enters email on login screen
2. Backend generates mock OTP and returns it in response
3. User enters OTP on verification screen
4. Backend verifies OTP, creates/finds user, returns session_token
5. Frontend stores session_token in AsyncStorage
6. All subsequent API calls use Authorization: Bearer header
