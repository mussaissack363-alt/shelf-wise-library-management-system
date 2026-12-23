import os
import sqlite3
from datetime import date, timedelta
from functools import wraps

from flask import Flask, request, jsonify, session, send_file
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "library.db")

FINE_PER_DAY = 500
LOAN_DAYS = 14
MAX_ACTIVE_LOANS = 5

app = Flask(__name__)
app.secret_key = "shelfwise-secret-key-change-me"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def parse_date(s):
    if not s:
        return None
    if isinstance(s, date):
        return s
    return date.fromisoformat(str(s)[:10])


def loan_calc(row, today=None):
    today = today or date.today()
    due = parse_date(row["due_date"])
    returned = parse_date(row["returned_at"])
    end = returned or today
    days_overdue = max(0, (end - due).days)
    fine = days_overdue * FINE_PER_DAY

    if returned:
        status = "returned"
    elif due < today:
        status = "overdue"
    else:
        status = "active"

    return {
        "id": row["id"],
        "book_id": row["book_id"],
        "book_title": row["book_title"],
        "member_id": row["member_id"],
        "member_name": row["member_name"] if "member_name" in row.keys() else "",
        "member_code": row["member_code"] if "member_code" in row.keys() else "",
        "borrowed_at": str(row["borrowed_at"])[:10],
        "due_date": str(row["due_date"])[:10],
        "returned_at": str(row["returned_at"])[:10] if row["returned_at"] else None,
        "days_overdue": days_overdue,
        "fine_tzs": fine,
        "fine_paid_tzs": row["fine_paid_tzs"] or 0,
        "status": status,
    }


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    conn = get_db()
    row = conn.execute(
        "SELECT u.id, u.username, u.role, u.member_id, m.name, m.member_code "
        "FROM users u LEFT JOIN members m ON m.id = u.member_id WHERE u.id = ?",
        (uid,),
    ).fetchone()
    conn.close()
    return row


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"ok": False, "error": "Login required"}), 401
        return fn(*args, **kwargs)
    return wrapper


def librarian_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u:
            return jsonify({"ok": False, "error": "Login required"}), 401
        if u["role"] != "librarian":
            return jsonify({"ok": False, "error": "Librarian access required"}), 403
        return fn(*args, **kwargs)
    return wrapper


# ---------- PAGES ----------
@app.route("/")
def page_root():
    login_path = os.path.join(BASE_DIR, "login.html")
    if os.path.exists(login_path):
        return send_file(login_path)
    return "<h1>ShelfWise LMS</h1><p>login.html not found yet.</p>"


@app.route("/app")
def page_app():
    app_path = os.path.join(BASE_DIR, "index.html")
    if os.path.exists(app_path):
        return send_file(app_path)
    return "<h1>ShelfWise App</h1><p>index.html not found yet.</p>"


# ---------- AUTH ----------
@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    conn = get_db()
    u = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()

    if not u or not check_password_hash(u["password_hash"], password):
        return jsonify({"ok": False, "error": "Invalid username or password"}), 401

    session.clear()
    session["user_id"] = u["id"]

    member_name = ""
    member_code = ""
    if u["member_id"]:
        conn = get_db()
        m = conn.execute("SELECT name, member_code FROM members WHERE id = ?", (u["member_id"],)).fetchone()
        conn.close()
        if m:
            member_name = m["name"]
            member_code = m["member_code"]

    return jsonify({
        "ok": True,
        "user": {
            "id": u["id"],
            "username": u["username"],
            "role": u["role"],
            "member_id": u["member_id"],
            "name": member_name,
            "member_code": member_code,
        },
    })


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/me")
def api_me():
    u = current_user()
    if not u:
        return jsonify({"ok": False, "authenticated": False}), 200
    return jsonify({
        "ok": True,
        "authenticated": True,
        "user": {
            "id": u["id"],
            "username": u["username"],
            "role": u["role"],
            "member_id": u["member_id"],
            "name": u["name"] or "",
            "member_code": u["member_code"] or "",
        },
    })


# ---------- DASHBOARD ----------
@app.route("/api/dashboard")
@login_required
def api_dashboard():
    u = current_user()
    conn = get_db()
    today = date.today()

    if u["role"] == "librarian":
        books = conn.execute("SELECT COUNT(*) AS c, COALESCE(SUM(total_copies),0) AS t, COALESCE(SUM(available_copies),0) AS a FROM books").fetchone()
        active_count = conn.execute("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL").fetchone()[0]
        members_count = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]

        loan_rows = conn.execute("""
            SELECT l.*, b.title AS book_title, m.name AS member_name, m.member_code
            FROM loans l
            JOIN books b ON b.id = l.book_id
            JOIN members m ON m.id = l.member_id
            WHERE l.returned_at IS NULL
            ORDER BY l.due_date ASC
        """).fetchall()

        all_loans = [loan_calc(r, today) for r in loan_rows]
        overdue = [x for x in all_loans if x["status"] == "overdue"]
        overdue_count = len(overdue)
        total_fines = sum(x["fine_tzs"] for x in overdue)

        conn.close()
        return jsonify({
            "role": "librarian",
            "stats": {
                "total_titles": books["c"],
                "total_copies": books["t"],
                "available_copies": books["a"],
                "active_loans": active_count,
                "overdue_loans": overdue_count,
                "total_members": members_count,
                "total_fines_tzs": total_fines,
            },
            "overdue": overdue,
        })

    # Member dashboard
    mid = u["member_id"]
    rows = conn.execute("""
        SELECT l.*, b.title AS book_title
        FROM loans l
        JOIN books b ON b.id = l.book_id
        WHERE l.member_id = ?
        ORDER BY l.due_date ASC
    """, (mid,)).fetchall()

    loans = [loan_calc(r, today) for r in rows]
    active = [x for x in loans if x["status"] in ("active", "overdue")]
    overdue = [x for x in active if x["status"] == "overdue"]
    fine = sum(x["fine_tzs"] for x in overdue)

    conn.close()
    return jsonify({
        "role": "member",
        "stats": {
            "active_loans": len(active),
            "max_loans": MAX_ACTIVE_LOANS,
            "overdue_loans": len(overdue),
            "fine_due_tzs": fine,
        },
        "overdue": overdue,
        "loans": loans,
    })


# ---------- BOOKS ----------
@app.route("/api/books")
@login_required
def api_books():
    q = (request.args.get("q") or "").strip().lower()
    conn = get_db()
    rows = conn.execute("SELECT * FROM books ORDER BY title ASC").fetchall()
    conn.close()

    items = []
    for r in rows:
        if q and q not in r["title"].lower() and q not in r["author"].lower() and q not in r["isbn"].lower() and q not in r["category"].lower():
            continue
        items.append({
            "id": r["id"],
            "title": r["title"],
            "author": r["author"],
            "isbn": r["isbn"],
            "category": r["category"],
            "total_copies": r["total_copies"],
            "available_copies": r["available_copies"],
            "available": r["available_copies"] > 0,
        })
    return jsonify({"books": items})


@app.route("/api/books", methods=["POST"])
@librarian_required
def api_add_book():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    author = (data.get("author") or "").strip()
    isbn = (data.get("isbn") or "").strip()
    category = (data.get("category") or "General").strip()
    total = int(data.get("total_copies") or 1)

    if not title or not author or not isbn or total < 1:
        return jsonify({"ok": False, "error": "title, author, isbn and total_copies>=1 required"}), 400

    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO books (title, author, isbn, category, total_copies, available_copies) VALUES (?, ?, ?, ?, ?, ?)",
            (title, author, isbn, category, total, total),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"ok": False, "error": "ISBN already exists"}), 409
    conn.close()
    return jsonify({"ok": True}), 201


@app.route("/api/books/<int:book_id>", methods=["DELETE"])
@librarian_required
def api_delete_book(book_id):
    conn = get_db()
    active = conn.execute("SELECT COUNT(*) FROM loans WHERE book_id=? AND returned_at IS NULL", (book_id,)).fetchone()[0]
    if active > 0:
        conn.close()
        return jsonify({"ok": False, "error": "Cannot delete book with active loans"}), 400
    conn.execute("DELETE FROM loans WHERE book_id=?", (book_id,))
    conn.execute("DELETE FROM books WHERE id=?", (book_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/books/<int:book_id>/issue", methods=["POST"])
@librarian_required
def api_issue_book(book_id):
    data = request.get_json(silent=True) or {}
    member_id = data.get("member_id")
    if not member_id:
        return jsonify({"ok": False, "error": "member_id required"}), 400

    conn = get_db()
    m = conn.execute("SELECT * FROM members WHERE id=?", (member_id,)).fetchone()
    b = conn.execute("SELECT * FROM books WHERE id=?", (book_id,)).fetchone()
    if not m or not b:
        conn.close()
        return jsonify({"ok": False, "error": "Member or book not found"}), 404
    if m["status"] != "active":
        conn.close()
        return jsonify({"ok": False, "error": "Member is suspended"}), 400
    if b["available_copies"] <= 0:
        conn.close()
        return jsonify({"ok": False, "error": "No available copies"}), 400

    active_count = conn.execute("SELECT COUNT(*) FROM loans WHERE member_id=? AND returned_at IS NULL", (member_id,)).fetchone()[0]
    if active_count >= MAX_ACTIVE_LOANS:
        conn.close()
        return jsonify({"ok": False, "error": f"Borrowing limit reached ({MAX_ACTIVE_LOANS})"}), 400

    dup = conn.execute("SELECT COUNT(*) FROM loans WHERE member_id=? AND book_id=? AND returned_at IS NULL", (member_id, book_id)).fetchone()[0]
    if dup > 0:
        conn.close()
        return jsonify({"ok": False, "error": "Member already has this book"}), 400

    today = date.today()
    due = today + timedelta(days=LOAN_DAYS)
    conn.execute(
        "INSERT INTO loans (book_id, member_id, borrowed_at, due_date, returned_at, fine_paid_tzs) VALUES (?, ?, ?, ?, NULL, 0)",
        (book_id, member_id, today.isoformat(), due.isoformat()),
    )
    conn.execute("UPDATE books SET available_copies = available_copies - 1 WHERE id=?", (book_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "due_date": due.isoformat()})


# ---------- MEMBERS ----------
@app.route("/api/members")
@librarian_required
def api_members():
    q = (request.args.get("q") or "").strip().lower()
    conn = get_db()
    rows = conn.execute("""
        SELECT m.*, (SELECT COUNT(*) FROM loans l WHERE l.member_id = m.id AND l.returned_at IS NULL) AS active_loans
        FROM members m ORDER BY m.member_code ASC
    """).fetchall()
    conn.close()
    items = []
    for r in rows:
        if q and q not in r["name"].lower() and q not in r["member_code"].lower() and q not in (r["email"] or "").lower():
            continue
        items.append({
            "id": r["id"],
            "member_code": r["member_code"],
            "name": r["name"],
            "email": r["email"],
            "phone": r["phone"],
            "status": r["status"],
            "active_loans": r["active_loans"],
            "max_loans": MAX_ACTIVE_LOANS,
        })
    return jsonify({"members": items})


@app.route("/api/members", methods=["POST"])
@librarian_required
def api_add_member():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    code = (data.get("member_code") or "").strip().upper()
    email = (data.get("email") or "").strip()
    phone = (data.get("phone") or "").strip()
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or "student123"

    if not name or not code:
        return jsonify({"ok": False, "error": "name and member_code required"}), 400
    if not username:
        username = code.replace("-", "").lower()

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO members (member_code, name, email, phone, status) VALUES (?, ?, ?, ?, 'active')",
            (code, name, email, phone),
        )
        mid = cur.lastrowid
        conn.execute(
            "INSERT INTO users (username, password_hash, role, member_id) VALUES (?, ?, 'member', ?)",
            (username, generate_password_hash(password), mid),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"ok": False, "error": "Member code or username already exists"}), 409
    conn.close()
    return jsonify({"ok": True, "member_id": mid, "username": username}), 201


@app.route("/api/members/<int:member_id>", methods=["DELETE"])
@librarian_required
def api_delete_member(member_id):
    conn = get_db()
    active = conn.execute("SELECT COUNT(*) FROM loans WHERE member_id=? AND returned_at IS NULL", (member_id,)).fetchone()[0]
    if active > 0:
        conn.close()
        return jsonify({"ok": False, "error": "Cannot delete member with active loans"}), 400
    conn.execute("DELETE FROM loans WHERE member_id=?", (member_id,))
    conn.execute("DELETE FROM users WHERE member_id=?", (member_id,))
    conn.execute("DELETE FROM members WHERE id=?", (member_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


# ---------- LOANS ----------
@app.route("/api/loans")
@login_required
def api_loans():
    u = current_user()
    flt = (request.args.get("status") or "all").lower()
    conn = get_db()
    if u["role"] == "librarian":
        rows = conn.execute("""
            SELECT l.*, b.title AS book_title, m.name AS member_name, m.member_code
            FROM loans l
            JOIN books b ON b.id = l.book_id
            JOIN members m ON m.id = l.member_id
            ORDER BY l.id DESC
        """).fetchall()
    else:
        rows = conn.execute("""
            SELECT l.*, b.title AS book_title, m.name AS member_name, m.member_code
            FROM loans l
            JOIN books b ON b.id = l.book_id
            JOIN members m ON m.id = l.member_id
            WHERE l.member_id = ?
            ORDER BY l.id DESC
        """, (u["member_id"],)).fetchall()
    conn.close()

    loans = [loan_calc(r) for r in rows]
    if flt != "all":
        loans = [x for x in loans if x["status"] == flt]
    return jsonify({"loans": loans})


@app.route("/api/loans/<int:loan_id>/return", methods=["POST"])
@login_required
def api_return_loan(loan_id):
    u = current_user()
    conn = get_db()
    row = conn.execute("SELECT * FROM loans WHERE id=?", (loan_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"ok": False, "error": "Loan not found"}), 404
    if u["role"] != "librarian" and row["member_id"] != u["member_id"]:
        conn.close()
        return jsonify({"ok": False, "error": "Not allowed"}), 403
    if row["returned_at"]:
        conn.close()
        return jsonify({"ok": False, "error": "Already returned"}), 400

    today = date.today()
    due = parse_date(row["due_date"])
    days_overdue = max(0, (today - due).days)
    fine = days_overdue * FINE_PER_DAY

    conn.execute(
        "UPDATE loans SET returned_at=?, fine_paid_tzs=? WHERE id=?",
        (today.isoformat(), fine, loan_id),
    )
    conn.execute("""
        UPDATE books
        SET available_copies = MIN(total_copies, available_copies + 1)
        WHERE id = ?
    """, (row["book_id"],))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "fine_tzs": fine, "days_overdue": days_overdue})


if __name__ == "__main__":
    app.run(debug=False, port=5000)