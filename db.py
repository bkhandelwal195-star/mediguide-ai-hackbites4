import hashlib
import json
import os
import sqlite3
from datetime import datetime

os.makedirs("data", exist_ok=True)
DB_PATH = "data/mediguide_v2.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def _hash_pin(pin: str) -> str:
    return hashlib.sha256((pin or "").strip().encode("utf-8")).hexdigest()


def init_db():
    conn = _connect()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            display_name TEXT NOT NULL,
            auth_provider TEXT NOT NULL,
            pin_hash TEXT NOT NULL,
            preferred_lang TEXT DEFAULT 'English',
            created_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vault_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            content_hash TEXT DEFAULT '',
            title TEXT NOT NULL,
            doc_category TEXT NOT NULL,
            is_medical INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            redacted_text TEXT,
            summary_text TEXT,
            triage_json TEXT,
            lab_rows_json TEXT,
            routine_json TEXT,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vault_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            record_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            attachment_name TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (record_id) REFERENCES vault_records(id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS lab_trends (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            record_id INTEGER NOT NULL,
            marker TEXT NOT NULL,
            value_num REAL NOT NULL,
            unit TEXT DEFAULT '',
            status TEXT DEFAULT '',
            recorded_at TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def create_or_login_user(email: str, display_name: str = "", pin: str = "1234", auth_provider: str = "google") -> dict:
    init_db()
    norm_email = (email or "").strip().lower()
    if not norm_email or "@" not in norm_email:
        raise ValueError("Please enter a valid email address.")

    clean_pin = (pin or "1234").strip()
    if len(clean_pin) < 4:
        raise ValueError("PIN must be at least 4 characters.")

    user_id = "usr_" + hashlib.sha256(norm_email.encode("utf-8")).hexdigest()[:16]
    clean_name = (display_name or "").strip() or norm_email.split("@")[0].replace(".", " ").title()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    conn = _connect()
    cur = conn.cursor()
    existing = cur.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if existing:
        if auth_provider != "google" and existing["pin_hash"] != _hash_pin(clean_pin):
            conn.close()
            raise PermissionError("Incorrect PIN for this account.")
        conn.close()
        return dict(existing)

    cur.execute(
        """
        INSERT INTO users (user_id, email, display_name, auth_provider, pin_hash, preferred_lang, created_at)
        VALUES (?, ?, ?, ?, ?, 'English', ?)
        """,
        (user_id, norm_email, clean_name, auth_provider, _hash_pin(clean_pin), now),
    )
    conn.commit()
    row = cur.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    conn.close()
    return dict(row)


def update_user_language(user_id: str, lang: str):
    init_db()
    conn = _connect()
    conn.execute("UPDATE users SET preferred_lang = ? WHERE user_id = ?", (lang, user_id))
    conn.commit()
    conn.close()


def save_vault_record(
    user_id: str,
    title: str,
    doc_category: str,
    is_medical: bool,
    redacted_text: str,
    summary_text: str,
    triage: dict,
    lab_rows: list[dict],
    routine_items: list[dict],
) -> tuple[int, bool]:
    init_db()
    c_hash = hashlib.sha256(f"{user_id}:{redacted_text.strip()}".encode("utf-8")).hexdigest()
    conn = _connect()
    cur = conn.cursor()

    dup = cur.execute(
        "SELECT id FROM vault_records WHERE user_id = ? AND content_hash = ?",
        (user_id, c_hash),
    ).fetchone()
    if dup:
        conn.close()
        return int(dup["id"]), False

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    cur.execute(
        """
        INSERT INTO vault_records (
            user_id, content_hash, title, doc_category, is_medical, created_at,
            redacted_text, summary_text, triage_json, lab_rows_json, routine_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            c_hash,
            title.strip() or "Untitled Health Record",
            doc_category,
            1 if is_medical else 0,
            now,
            redacted_text,
            summary_text,
            json.dumps(triage or {}),
            json.dumps(lab_rows or []),
            json.dumps(routine_items or []),
        ),
    )
    record_id = int(cur.lastrowid)

    if is_medical:
        for r in lab_rows or []:
            try:
                val_float = float(r.get("NumericValue"))
                cur.execute(
                    """
                    INSERT INTO lab_trends (user_id, record_id, marker, value_num, unit, status, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        record_id,
                        str(r.get("Marker", "")),
                        val_float,
                        str(r.get("Unit", "")),
                        str(r.get("Status", "")),
                        now,
                    ),
                )
            except (TypeError, ValueError):
                continue

    conn.commit()
    conn.close()
    return record_id, True


def update_vault_routine(user_id: str, record_id: int, routine_items: list[dict]):
    init_db()
    conn = _connect()
    conn.execute(
        "UPDATE vault_records SET routine_json = ? WHERE id = ? AND user_id = ?",
        (json.dumps(routine_items or []), record_id, user_id),
    )
    conn.commit()
    conn.close()


def list_user_vault_records(user_id: str) -> list[dict]:
    init_db()
    conn = _connect()
    rows = conn.execute(
        """
        SELECT id, title, doc_category, is_medical, created_at
        FROM vault_records
        WHERE user_id = ?
        ORDER BY id DESC
        """,
        (user_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def load_user_vault_record(user_id: str, record_id: int) -> dict | None:
    init_db()
    conn = _connect()
    rec = conn.execute(
        "SELECT * FROM vault_records WHERE id = ? AND user_id = ?",
        (record_id, user_id),
    ).fetchone()
    if not rec:
        conn.close()
        return None
    msgs = conn.execute(
        """
        SELECT role, content, attachment_name, created_at
        FROM vault_messages
        WHERE record_id = ? AND user_id = ?
        ORDER BY id ASC
        """,
        (record_id, user_id),
    ).fetchall()
    conn.close()
    data = dict(rec)
    data["triage"] = json.loads(data.get("triage_json") or "{}")
    data["lab_rows"] = json.loads(data.get("lab_rows_json") or "[]")
    data["routine_items"] = json.loads(data.get("routine_json") or "[]")
    data["messages"] = [dict(m) for m in msgs]
    return data


def append_user_message(user_id: str, record_id: int, role: str, content: str, attachment_name: str = ""):
    init_db()
    if not load_user_vault_record(user_id, record_id):
        raise PermissionError("Record does not belong to the active user.")
    conn = _connect()
    now = datetime.now().strftime("%H:%M")
    conn.execute(
        """
        INSERT INTO vault_messages (user_id, record_id, role, content, attachment_name, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, record_id, role, content, attachment_name, now),
    )
    conn.commit()
    conn.close()


def get_user_lab_trends(user_id: str) -> list[dict]:
    init_db()
    conn = _connect()
    rows = conn.execute(
        """
        SELECT marker, value_num, unit, status, recorded_at, record_id
        FROM lab_trends
        WHERE user_id = ?
        ORDER BY id ASC
        """,
        (user_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def export_user_vault_snapshot(user_id: str) -> str:
    records = []
    for item in list_user_vault_records(user_id):
        full = load_user_vault_record(user_id, item["id"])
        if full:
            records.append(full)
    return json.dumps({"exported_at": datetime.now().isoformat(), "records": records}, indent=2)


def import_user_vault_snapshot(user_id: str, snapshot_json: str) -> int:
    payload = json.loads(snapshot_json)
    restored = 0
    for rec in payload.get("records") or []:
        rec_id, is_new = save_vault_record(
            user_id=user_id,
            title=rec.get("title", "Restored Record"),
            doc_category=rec.get("doc_category", "medical_document"),
            is_medical=bool(rec.get("is_medical", 1)),
            redacted_text=rec.get("redacted_text", ""),
            summary_text=rec.get("summary_text", ""),
            triage=rec.get("triage") or {},
            lab_rows=rec.get("lab_rows") or [],
            routine_items=rec.get("routine_items") or [],
        )
        if is_new:
            for m in rec.get("messages") or []:
                append_user_message(
                    user_id=user_id,
                    record_id=rec_id,
                    role=m.get("role", "assistant"),
                    content=m.get("content", ""),
                    attachment_name=m.get("attachment_name", ""),
                )
            restored += 1
    return restored
