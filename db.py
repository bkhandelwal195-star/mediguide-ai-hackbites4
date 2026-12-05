import hashlib
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path("data/mediguide.db")


def _hash_pin(pin: str) -> str:
    return hashlib.sha256(pin.strip().encode("utf-8")).hexdigest()


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_accounts (
                user_id TEXT PRIMARY KEY,
                pin_hash TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS patient_plans (
                user_id TEXT PRIMARY KEY,
                patient_name TEXT,
                clinic_name TEXT,
                follow_up_date TEXT,
                reminder_note TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checkins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                checkin_date TEXT,
                severity INTEGER,
                adherence TEXT,
                note TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                item TEXT,
                done INTEGER DEFAULT 0
            )
            """
        )
        conn.execute("INSERT OR IGNORE INTO user_accounts VALUES (?, ?)", ("demo_patient", _hash_pin("1234")))
        conn.execute("INSERT OR IGNORE INTO user_accounts VALUES (?, ?)", ("private_user_2", _hash_pin("5678")))

        existing = conn.execute("SELECT COUNT(*) FROM checkins WHERE user_id='demo_patient'").fetchone()[0]
        if existing == 0:
            today = date.today()
            conn.execute(
                "INSERT OR REPLACE INTO patient_plans VALUES (?, ?, ?, ?, ?)",
                ("demo_patient", "Ramesh K", "City Care Clinic", (today + timedelta(days=5)).isoformat(), "Repeat Hemoglobin & B12 review"),
            )
            samples = [
                ("demo_patient", (today - timedelta(days=3)).isoformat(), 4, "Yes", "Started morning tablets after breakfast"),
                ("demo_patient", (today - timedelta(days=2)).isoformat(), 4, "Yes", "Took dose + iron-rich lunch"),
                ("demo_patient", (today - timedelta(days=1)).isoformat(), 3, "Yes", "Feeling slightly less tired"),
                ("demo_patient", today.isoformat(), 2, "Yes", "Energy improving; continuing plan"),
            ]
            conn.executemany(
                "INSERT INTO checkins (user_id, checkin_date, severity, adherence, note) VALUES (?, ?, ?, ?, ?)",
                samples,
            )
            for task in ["Take prescribed tablets after breakfast", "Carry previous lab report to review visit"]:
                conn.execute("INSERT INTO checklist (user_id, item, done) VALUES (?, ?, 0)", ("demo_patient", task))


def verify_or_register_user(user_id: str, pin: str) -> tuple[bool, str]:
    clean_id = user_id.strip()
    clean_pin = pin.strip()
    if not clean_id or len(clean_pin) < 4:
        return False, "Enter a User ID and a 4+ digit PIN."
    with get_conn() as conn:
        row = conn.execute("SELECT pin_hash FROM user_accounts WHERE user_id=?", (clean_id,)).fetchone()
        if row is None:
            conn.execute("INSERT INTO user_accounts VALUES (?, ?)", (clean_id, _hash_pin(clean_pin)))
            return True, f"New account '{clean_id}' created and unlocked."
        if row["pin_hash"] == _hash_pin(clean_pin):
            return True, f"Account '{clean_id}' unlocked."
        return False, "Incorrect PIN for this account."


def get_plan(user_id: str) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM patient_plans WHERE user_id=?", (user_id,)).fetchone()
        if row:
            return dict(row)
        return {
            "user_id": user_id,
            "patient_name": "",
            "clinic_name": "",
            "follow_up_date": (date.today() + timedelta(days=7)).isoformat(),
            "reminder_note": "",
        }


def save_plan(user_id: str, patient_name: str, clinic_name: str, follow_up_date: str, reminder_note: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO patient_plans VALUES (?, ?, ?, ?, ?)",
            (user_id, patient_name, clinic_name, follow_up_date, reminder_note),
        )


def add_checkin(user_id: str, checkin_date: str, severity: int, adherence: str, note: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO checkins (user_id, checkin_date, severity, adherence, note) VALUES (?, ?, ?, ?, ?)",
            (user_id, checkin_date, severity, adherence, note),
        )


def get_checkins(user_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM checkins WHERE user_id=? ORDER BY checkin_date ASC, id ASC", (user_id,)).fetchall()
        return [dict(r) for r in rows]


def add_checklist_item(user_id: str, item: str):
    clean = item.strip()
    if not clean:
        return
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM checklist WHERE user_id=? AND LOWER(item)=LOWER(?)", (user_id, clean)).fetchone()
        if not exists:
            conn.execute("INSERT INTO checklist (user_id, item, done) VALUES (?, ?, 0)", (user_id, clean))


def get_checklist(user_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM checklist WHERE user_id=? ORDER BY id ASC", (user_id,)).fetchall()
        return [dict(r) for r in rows]


def toggle_checklist_item(item_id: int, done: bool):
    with get_conn() as conn:
        conn.execute("UPDATE checklist SET done=? WHERE id=?", (1 if done else 0, item_id))
