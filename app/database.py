
import sqlite3
from datetime import datetime

from app.config import DATABASE_PATH


def connect():
    conn = sqlite3.connect(
        DATABASE_PATH,
        check_same_thread=False
    )
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:

        # Tasks table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                reminder_sent INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)

        # Outreach drafts table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS outreach_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_email TEXT NOT NULL,
                recipient_name TEXT NOT NULL DEFAULT '',
                company TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                context TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending_review',
                gmail_draft_id TEXT,
                gmail_message_id TEXT,
                created_at TEXT NOT NULL,
                sent_at TEXT
            )
        """)

        # Automatically monitored emails
        conn.execute("""
            CREATE TABLE IF NOT EXISTS monitored_emails (
                email_id TEXT PRIMARY KEY,
                sender TEXT,
                subject TEXT,
                task_title TEXT,
                due_at TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )
        """)

        # Tracks whether initial inbox scan is complete
        conn.execute("""
            CREATE TABLE IF NOT EXISTS email_monitor_state (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                initialized INTEGER NOT NULL DEFAULT 0
            )
        """)

        conn.execute("""
            INSERT OR IGNORE INTO email_monitor_state (id, initialized)
            VALUES (1, 0)
        """)

        # AI Inbox Cleaner emails
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cleanup_emails (
                email_id TEXT PRIMARY KEY,
                sender TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                email_date TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending_review',
                created_at TEXT NOT NULL
            )
        """)

        # Safe migration: add Gmail draft ID to existing databases.
        draft_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(outreach_drafts)").fetchall()
        }
        if "gmail_draft_id" not in draft_columns:
            conn.execute(
                "ALTER TABLE outreach_drafts ADD COLUMN gmail_draft_id TEXT"
            )

        conn.commit()


# -------------------------
# TASK FUNCTIONS
# -------------------------

def create_task(title: str, due_at: str):
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO tasks
            (title, due_at, status, reminder_sent, created_at)
            VALUES (?, ?, 'pending', 0, ?)
            """,
            (
                title,
                due_at,
                datetime.now().isoformat(timespec="seconds")
            )
        )
        conn.commit()
        return cur.lastrowid


def list_tasks():
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tasks ORDER BY due_at ASC"
        ).fetchall()
        return [dict(row) for row in rows]


def due_tasks(now_iso: str):
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM tasks
            WHERE status = 'pending'
            AND reminder_sent = 0
            AND due_at <= ?
            """,
            (now_iso,)
        ).fetchall()
        return [dict(row) for row in rows]


def mark_reminder_sent(task_id: int):
    with connect() as conn:
        conn.execute(
            "UPDATE tasks SET reminder_sent = 1 WHERE id = ?",
            (task_id,)
        )
        conn.commit()


def complete_task(task_id: int):
    with connect() as conn:
        cur = conn.execute(
            "UPDATE tasks SET status = 'completed' WHERE id = ?",
            (task_id,)
        )
        conn.commit()
        return cur.rowcount > 0


# -------------------------
# OUTREACH DRAFT FUNCTIONS
# -------------------------

def create_draft(
    recipient_email,
    recipient_name,
    company,
    subject,
    body,
    context,
    gmail_draft_id=None
):
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO outreach_drafts
            (
                recipient_email,
                recipient_name,
                company,
                subject,
                body,
                context,
                status,
                gmail_draft_id,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'pending_review', ?, ?)
            """,
            (
                recipient_email,
                recipient_name,
                company,
                subject,
                body,
                context,
                gmail_draft_id,
                datetime.now().isoformat(timespec="seconds")
            )
        )
        conn.commit()
        return cur.lastrowid


def get_draft(draft_id: int):
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM outreach_drafts WHERE id = ?",
            (draft_id,)
        ).fetchone()

        return dict(row) if row else None


def list_drafts():
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM outreach_drafts ORDER BY id DESC"
        ).fetchall()

        return [dict(row) for row in rows]


def mark_draft_sent(draft_id: int, gmail_message_id: str):
    with connect() as conn:
        cur = conn.execute(
            """
            UPDATE outreach_drafts
            SET status = 'sent',
                gmail_message_id = ?,
                sent_at = ?
            WHERE id = ?
            AND status IN ('pending_review', 'approved')
            """,
            (
                gmail_message_id,
                datetime.now().isoformat(timespec="seconds"),
                draft_id
            )
        )
        conn.commit()
        return cur.rowcount > 0


# -------------------------
# AUTOMATIC EMAIL MONITORING
# -------------------------

def email_monitor_initialized():
    with connect() as conn:
        row = conn.execute(
            "SELECT initialized FROM email_monitor_state WHERE id = 1"
        ).fetchone()

        return bool(row["initialized"]) if row else False


def set_email_monitor_initialized():
    with connect() as conn:
        conn.execute(
            """
            UPDATE email_monitor_state
            SET initialized = 1
            WHERE id = 1
            """
        )
        conn.commit()


def is_email_monitored(email_id: str):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT email_id FROM monitored_emails
            WHERE email_id = ?
            """,
            (email_id,)
        ).fetchone()

        return row is not None


def save_monitored_email(
    email_id,
    sender="",
    subject="",
    task_title=None,
    due_at=None,
    reason="",
    status="no_task"
):
    with connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO monitored_emails
            (
                email_id,
                sender,
                subject,
                task_title,
                due_at,
                reason,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email_id,
                sender,
                subject,
                task_title,
                due_at,
                reason,
                status,
                datetime.now().isoformat(timespec="seconds")
            )
        )
        conn.commit()


def list_pending_email_tasks():
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM monitored_emails
            WHERE status IN ('pending_approval', 'needs_deadline')
            ORDER BY created_at DESC
            """
        ).fetchall()

        return [dict(row) for row in rows]


def get_monitored_email(email_id: str):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM monitored_emails
            WHERE email_id = ?
            """,
            (email_id,)
        ).fetchone()

        return dict(row) if row else None


def update_monitored_email_status(email_id: str, status: str):
    with connect() as conn:
        cur = conn.execute(
            """
            UPDATE monitored_emails
            SET status = ?
            WHERE email_id = ?
            """,
            (status, email_id)
        )
        conn.commit()
        return cur.rowcount > 0


# -------------------------
# AI INBOX CLEANER FUNCTIONS
# -------------------------

def is_cleanup_email_scanned(email_id: str):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT email_id FROM cleanup_emails
            WHERE email_id = ?
            """,
            (email_id,)
        ).fetchone()

        return row is not None


def save_cleanup_email(
    email_id,
    sender="",
    subject="",
    email_date="",
    category="",
    reason="",
    status="pending_review"
):
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO cleanup_emails
            (
                email_id,
                sender,
                subject,
                email_date,
                category,
                reason,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email_id,
                sender,
                subject,
                email_date,
                category,
                reason,
                status,
                datetime.now().isoformat(timespec="seconds")
            )
        )
        conn.commit()
        return cur.rowcount > 0


def list_pending_cleanup_emails():
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM cleanup_emails
            WHERE status = 'pending_review'
            ORDER BY created_at DESC
            """
        ).fetchall()

        return [dict(row) for row in rows]


def get_cleanup_email(email_id: str):
    with connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM cleanup_emails
            WHERE email_id = ?
            """,
            (email_id,)
        ).fetchone()

        return dict(row) if row else None


def update_cleanup_email_status(email_id: str, status: str):
    with connect() as conn:
        cur = conn.execute(
            """
            UPDATE cleanup_emails
            SET status = ?
            WHERE email_id = ?
            """,
            (status, email_id)
        )
        conn.commit()
        return cur.rowcount > 0


def get_cleanup_statistics():
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS total
            FROM cleanup_emails
            GROUP BY status
            """
        ).fetchall()

        stats = {
            "total_scanned": 0,
            "pending_review": 0,
            "moved_to_trash": 0,
            "kept": 0,
            "failed": 0
        }

        for row in rows:
            status = row["status"]
            total = row["total"]

            stats["total_scanned"] += total

            if status == "pending_review":
                stats["pending_review"] = total
            elif status == "moved_to_trash":
                stats["moved_to_trash"] = total
            elif status == "kept":
                stats["kept"] = total
            elif status == "failed":
                stats["failed"] = total

        return stats
