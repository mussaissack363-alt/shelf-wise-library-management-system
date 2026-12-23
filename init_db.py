import os
import sqlite3
from datetime import date, timedelta
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "library.db")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON")

    # 1. Drop tables for a clean reset
    cur.executescript("""
        DROP TABLE IF EXISTS loans;
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS members;
        DROP TABLE IF EXISTS books;
    """)

    # 2. Create tables
    cur.executescript("""
        CREATE TABLE members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            status TEXT DEFAULT 'active',
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('librarian','member')),
            member_id INTEGER,
            FOREIGN KEY (member_id) REFERENCES members(id)
        );

        CREATE TABLE books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            isbn TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL,
            total_copies INTEGER NOT NULL DEFAULT 1,
            available_copies INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            borrowed_at DATE NOT NULL,
            due_date DATE NOT NULL,
            returned_at DATE,
            fine_paid_tzs INTEGER DEFAULT 0,
            FOREIGN KEY (book_id) REFERENCES books(id),
            FOREIGN KEY (member_id) REFERENCES members(id)
        );
    """)

    # 3. Seed members
    members = [
        ("MEM-001", "Mussa Issack", "mussa@shelfwise.ac.tz", "+255700000001", "active"),
        ("MEM-002", "Amina Hassan", "amina@shelfwise.ac.tz", "+255700000002", "active"),
        ("MEM-003", "John Mwangi", "john@shelfwise.ac.tz", "+255700000003", "active"),
        ("MEM-004", "Neema Joseph", "neema@shelfwise.ac.tz", "+255700000004", "active"),
    ]
    cur.executemany(
        "INSERT INTO members (member_code, name, email, phone, status) VALUES (?, ?, ?, ?, ?)",
        members,
    )

    # Fetch member ids by code
    cur.execute("SELECT id, member_code FROM members")
    member_ids = {code: mid for mid, code in cur.fetchall()}

    # 4. Seed users (librarian + member accounts)
    users = [
        ("librarian", generate_password_hash("lib123"), "librarian", None),
        ("mussa", generate_password_hash("student123"), "member", member_ids["MEM-001"]),
        ("amina", generate_password_hash("student123"), "member", member_ids["MEM-002"]),
        ("john", generate_password_hash("student123"), "member", member_ids["MEM-003"]),
        ("neema", generate_password_hash("student123"), "member", member_ids["MEM-004"]),
    ]
    cur.executemany(
        "INSERT INTO users (username, password_hash, role, member_id) VALUES (?, ?, ?, ?)",
        users,
    )

    # 5. Seed books
    books = [
        ("Things Fall Apart", "Chinua Achebe", "978-0385474542", "Literature", 6),
        ("The River Between", "Ngugi wa Thiong'o", "978-0435908134", "Literature", 4),
        ("Introduction to Algorithms", "Thomas H. Cormen", "978-0262046305", "Computer Science", 4),
        ("Atomic Habits", "James Clear", "978-0735211292", "Self-Development", 6),
        ("Kiswahili Grammar", "Martha S. Zani", "978-9987080101", "Languages", 4),
        ("Physics for Scientists", "Raymond A. Serway", "978-1337553278", "Science", 5),
        ("A Doll's House", "Henrik Ibsen", "978-0486270620", "Literature", 3),
        ("Clean Code", "Robert C. Martin", "978-0132350884", "Computer Science", 3),
    ]
    cur.executemany(
        "INSERT INTO books (title, author, isbn, category, total_copies) VALUES (?, ?, ?, ?, ?)",
        books,
    )

    cur.execute("SELECT id, title FROM books")
    book_ids = {title: bid for bid, title in cur.fetchall()}

    # 6. Seed loans using dates relative to TODAY so fines stay accurate whenever demoed
    today = date.today()

    loans = [
        # Overdue loans
        (book_ids["Things Fall Apart"], member_ids["MEM-001"], today - timedelta(days=21), today - timedelta(days=7), None, 0),
        (book_ids["The River Between"], member_ids["MEM-002"], today - timedelta(days=20), today - timedelta(days=6), None, 0),
        (book_ids["Introduction to Algorithms"], member_ids["MEM-003"], today - timedelta(days=19), today - timedelta(days=5), None, 0),

        # Active normal loans
        (book_ids["Atomic Habits"], member_ids["MEM-001"], today - timedelta(days=7), today + timedelta(days=7), None, 0),
        (book_ids["Physics for Scientists"], member_ids["MEM-001"], today - timedelta(days=4), today + timedelta(days=10), None, 0),
        (book_ids["Kiswahili Grammar"], member_ids["MEM-002"], today - timedelta(days=5), today + timedelta(days=9), None, 0),
        (book_ids["Clean Code"], member_ids["MEM-004"], today - timedelta(days=2), today + timedelta(days=12), None, 0),

        # Returned history
        (book_ids["A Doll's House"], member_ids["MEM-004"], today - timedelta(days=30), today - timedelta(days=16), today - timedelta(days=18), 0),
    ]

    cur.executemany(
        "INSERT INTO loans (book_id, member_id, borrowed_at, due_date, returned_at, fine_paid_tzs) VALUES (?, ?, ?, ?, ?, ?)",
        loans,
    )

    # 7. Sync available_copies for each book based on active loans (returned_at IS NULL)
    cur.execute("""
        UPDATE books
        SET available_copies = total_copies - (
            SELECT COUNT(*) FROM loans
            WHERE loans.book_id = books.id AND loans.returned_at IS NULL
        )
    """)

    conn.commit()
    conn.close()
    print("Database initialized and seeded successfully at:", DB_PATH)


if __name__ == "__main__":
    init_db()
