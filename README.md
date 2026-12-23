# ShelfWise LMS — Library Management System

> **Smart circulation, clear records, and automatic TZS fines — all in one local web app.**

ShelfWise LMS is a single-page Library Management System built with **Python (Flask)**, **SQLite**, and **Tailwind CSS**. It replaces manual book tracking with a clean, responsive web interface supporting two roles — **Librarian** and **Member** — with session-based authentication, live dashboards, borrowing workflows, and automatic overdue fine calculation.

---

## ✨ Features

### Authentication & Roles
- Session-based login with hashed passwords (`werkzeug`)
- Two roles: **Librarian** (full access) and **Member** (personal portal)
- Role-aware UI — member views hide librarian-only controls
- One-click logout from the top navbar

### Librarian Workspace
- **Dashboard**: live KPIs (total titles, available copies, active loans, overdue loans, pending fines in TZS)
- **Books catalog**: search, add, delete, issue copies
- **Members registry**: register new members, view active loans per member
- **Loans ledger**: filter by All / Active / Overdue / Returned, process returns
- **Overdue ledger** on dashboard with real-time TZS fines

### Member Portal
- View only own borrowing history and fines
- Visual borrowing limit (e.g. `3 / 5`)
- Overdue warnings with live fine amounts

### Business Rules (enforced server-side)
- **14-day** standard loan period
- **Maximum 5 active books** per member at any time
- **Overdue fine:** TZS 500 per day, calculated dynamically
- Cannot issue when `available_copies = 0`
- Cannot issue same book twice to the same member while active
- Cannot issue to a suspended member
- Cannot delete a book or member with active loans
- Copy count (`available_copies`) is automatically updated on issue/return

---

## 🛠 Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3, Flask |
| Database | SQLite3 (local file `library.db`) |
| Auth | Flask sessions + `werkzeug.security` password hashing |
| Frontend | HTML5, Tailwind CSS (CDN), Vanilla JavaScript |
| Styling | Custom amber-glass design system (Stitch export) |

---

## 🗄 Database Schema

**4 tables with foreign-key relationships:**

### `users`
| Column | Type | Notes |
|--------|------|-------|
| `id` | INTEGER PK | Auto-increment |
| `username` | TEXT UNIQUE | Login name |
| `password_hash` | TEXT | Werkzeug hash |
| `role` | TEXT | `librarian` or `member` |
| `member_id` | INTEGER FK | Links to `members.id` (nullable for librarian) |

### `members`
| Column | Type | Notes |
|--------|------|-------|
| `id` | INTEGER PK | Auto-increment |
| `member_code` | TEXT UNIQUE | e.g. `MEM-001` |
| `name` | TEXT | Full name |
| `email` | TEXT | Optional |
| `phone` | TEXT | Optional |
| `status` | TEXT | `active` / `suspended` |
| `joined_at` | TIMESTAMP | Default current time |

### `books`
| Column | Type | Notes |
|--------|------|-------|
| `id` | INTEGER PK | Auto-increment |
| `title` | TEXT | Book title |
| `author` | TEXT | Author name |
| `isbn` | TEXT UNIQUE | ISBN-13 |
| `category` | TEXT | Genre / subject |
| `total_copies` | INTEGER | Total owned copies |
| `available_copies` | INTEGER | Copies currently on shelf |

### `loans`
| Column | Type | Notes |
|--------|------|-------|
| `id` | INTEGER PK | Auto-increment |
| `book_id` | INTEGER FK | Links to `books.id` |
| `member_id` | INTEGER FK | Links to `members.id` |
| `borrowed_at` | DATE | ISO `YYYY-MM-DD` |
| `due_date` | DATE | `borrowed_at + 14 days` |
| `returned_at` | DATE NULL | NULL = active loan |
| `fine_paid_tzs` | INTEGER | Recorded on return |

**Loan status is computed dynamically:**
- `returned` if `returned_at` is set
- `overdue` if `due_date < today` and not returned
- `active` otherwise

---

## 🔌 API Endpoints

### Auth
- `POST /api/login` — `{ username, password }` → sets Flask session
- `POST /api/logout` — clears session
- `GET /api/me` — returns current user + role

### Dashboard
- `GET /api/dashboard` — role-aware stats + overdue ledger

### Books
- `GET /api/books?q=` — list/search catalog
- `POST /api/books` — add new book (librarian only)
- `DELETE /api/books/<id>` — remove book (blocked if active loans)
- `POST /api/books/<id>/issue` — `{ member_id }` → create loan

### Members
- `GET /api/members?q=` — list/search members (librarian only)
- `POST /api/members` — register new member + auto-create login
- `DELETE /api/members/<id>` — remove member (blocked if active loans)

### Loans
- `GET /api/loans?status=all|active|overdue|returned` — filter ledger
- `POST /api/loans/<id>/return` — return book + compute fine

---

## 🔐 Demo Accounts

| Role | Username | Password | Member |
|------|----------|----------|--------|
| Librarian | `librarian` | `lib123` | — |
| Member | `mussa` | `student123` | MEM-001 Mussa Issack |
| Member | `amina` | `student123` | MEM-002 Amina Hassan |
| Member | `john` | `student123` | MEM-003 John Mwangi |
| Member | `neema` | `student123` | MEM-004 Neema Joseph |

---

## 🚀 How to Run Locally

### 1. Install dependencies
```bash
pip install flask werkzeug
