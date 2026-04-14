# DailyAssist - Product Requirements Document

## Overview
DailyAssist is a mobile app for managing daily tasks and expenses with collaboration features.

## Tech Stack
- **Frontend**: React Native with Expo SDK 54, expo-router, AsyncStorage
- **Backend**: FastAPI with MongoDB (motor async driver)
- **Auth**: Email + Mock OTP (Resend-ready for production)

## Features

### Authentication
- Email-based login with OTP verification (currently mock - OTP returned in API response)
- Session-based auth with Bearer tokens (7-day expiry)
- Profile management with customizable short name

### Tasks
- Create tasks via bottom input bar
- Assign tasks to: Self, Connected Users, or Common (everyone)
- Pending/Completed tab views with sort toggle (asc/desc)
- Multi-select and bulk mark as complete
- Search across all task statuses
- Tracks creation time, completion time, and who completed

### Expenses
- Record expenses in text format: "amount purpose" (e.g., "250 food")
- Auto-parsing of amount and purpose from text
- Assign expenses to Self or Connected Users
- Pending/Updated tab views with sort toggle
- Select and mark as "Updated" to move from Pending to Updated list
- Search across all expense statuses

### User Collaboration
- Invite other users by email with configurable access:
  - Access type: View or Full
  - Scope: Task, Expense, or Both
- Auto-accept invitations when invited user signs up
- View received/sent invitations and active connections

### Search
- Search tasks by text content
- Search expenses by purpose or amount
- Searches across all statuses (pending + completed/updated)

## API Endpoints
- POST /api/auth/send-otp - Send mock OTP
- POST /api/auth/verify-otp - Verify OTP, create session
- GET /api/auth/me - Get current user
- POST /api/auth/logout - End session
- PUT /api/auth/profile - Update short name
- GET /api/tasks - List tasks (status, sort, search params)
- POST /api/tasks - Create task
- PUT /api/tasks/complete - Bulk complete tasks
- GET /api/expenses - List expenses (status, sort, search params)
- POST /api/expenses - Create expense
- PUT /api/expenses/toggle - Toggle expense status
- POST /api/invitations - Send invitation
- GET /api/invitations - List received/sent invitations
- PUT /api/invitations/{id}/respond - Accept/reject invitation
- GET /api/connections - List active connections
- GET /api/search - Search across tasks and expenses

## Database Collections
- users, user_sessions, otp_codes, tasks, expenses, invitations
