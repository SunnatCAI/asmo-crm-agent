"""Mahalliy SQLite: suhbat tarixi, chat -> CRM mijoz bog'lanishi, xodimga o'tkazilgan chatlar."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    chat_key TEXT PRIMARY KEY,
    messages TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    chat_key TEXT PRIMARY KEY,
    person_id TEXT,
    chat_id INTEGER NOT NULL,
    business_connection_id TEXT,
    display TEXT
);
CREATE TABLE IF NOT EXISTS handoffs (
    chat_key TEXT PRIMARY KEY,
    paused_until REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    k TEXT PRIMARY KEY,
    v TEXT
);
CREATE TABLE IF NOT EXISTS staff_messages (
    staff_message_id INTEGER PRIMARY KEY,
    chat_key TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admins (
    user_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    added_by INTEGER,
    added_at REAL NOT NULL
);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        self.db.commit()
        from .katalog import Catalog
        self.catalog = Catalog(self.db, path.parent / "katalog")

    # Suhbat tarixi (append-only: faqat oxiriga qo'shiladi yoki butunlay yangidan boshlanadi)
    def load_conversation(self, chat_key: str, max_age_s: float, max_messages: int) -> list[dict]:
        row = self.db.execute("SELECT messages, updated_at FROM conversations WHERE chat_key=?", (chat_key,)).fetchone()
        if not row:
            return []
        messages, updated = json.loads(row[0]), row[1]
        if time.time() - updated > max_age_s or len(messages) > max_messages:
            return []
        return messages

    def save_conversation(self, chat_key: str, messages: list[dict]) -> None:
        self.db.execute(
            "INSERT INTO conversations(chat_key, messages, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(chat_key) DO UPDATE SET messages=excluded.messages, updated_at=excluded.updated_at",
            (chat_key, json.dumps(messages, ensure_ascii=False), time.time()),
        )
        self.db.commit()

    def reset_conversation(self, chat_key: str) -> None:
        self.db.execute("DELETE FROM conversations WHERE chat_key=?", (chat_key,))
        self.db.commit()

    # Mijoz
    def get_customer(self, chat_key: str) -> dict | None:
        row = self.db.execute(
            "SELECT person_id, chat_id, business_connection_id, display FROM customers WHERE chat_key=?", (chat_key,)
        ).fetchone()
        if not row:
            return None
        return {"person_id": row[0], "chat_id": row[1], "business_connection_id": row[2], "display": row[3]}

    def upsert_customer(self, chat_key: str, chat_id: int, business_connection_id: str | None, display: str,
                        person_id: str | None = None) -> None:
        self.db.execute(
            "INSERT INTO customers(chat_key, person_id, chat_id, business_connection_id, display) VALUES(?,?,?,?,?) "
            "ON CONFLICT(chat_key) DO UPDATE SET chat_id=excluded.chat_id, "
            "business_connection_id=excluded.business_connection_id, display=excluded.display, "
            "person_id=COALESCE(excluded.person_id, customers.person_id)",
            (chat_key, person_id, chat_id, business_connection_id, display),
        )
        self.db.commit()

    # Xodimga o'tkazish
    def pause(self, chat_key: str, hours: float) -> None:
        self.db.execute(
            "INSERT INTO handoffs(chat_key, paused_until) VALUES(?,?) "
            "ON CONFLICT(chat_key) DO UPDATE SET paused_until=excluded.paused_until",
            (chat_key, time.time() + hours * 3600),
        )
        self.db.commit()

    def resume(self, chat_key: str) -> None:
        self.db.execute("DELETE FROM handoffs WHERE chat_key=?", (chat_key,))
        self.db.commit()

    def is_paused(self, chat_key: str) -> bool:
        row = self.db.execute("SELECT paused_until FROM handoffs WHERE chat_key=?", (chat_key,)).fetchone()
        return bool(row and row[0] > time.time())

    def kv_get(self, k: str) -> str | None:
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return row[0] if row else None

    def kv_set(self, k: str, v: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, v))
        self.db.commit()

    # Adminlar (Telegram user ID bo'yicha)
    def is_admin(self, user_id: int) -> bool:
        return self.db.execute("SELECT 1 FROM admins WHERE user_id=?", (user_id,)).fetchone() is not None

    def admins(self) -> list[dict]:
        rows = self.db.execute("SELECT user_id, name, added_by, added_at FROM admins ORDER BY added_at").fetchall()
        return [{"user_id": r[0], "name": r[1], "added_by": r[2], "added_at": r[3]} for r in rows]

    def add_admin(self, user_id: int, name: str = "", added_by: int | None = None) -> None:
        self.db.execute("INSERT INTO admins(user_id, name, added_by, added_at) VALUES(?,?,?,?) "
                        "ON CONFLICT(user_id) DO UPDATE SET name=CASE WHEN excluded.name<>'' THEN excluded.name "
                        "ELSE admins.name END", (user_id, name, added_by, time.time()))
        self.db.commit()

    def remove_admin(self, user_id: int) -> None:
        self.db.execute("DELETE FROM admins WHERE user_id=?", (user_id,))
        self.db.commit()

    def link_staff_message(self, staff_message_id: int, chat_key: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO staff_messages VALUES(?,?)", (staff_message_id, chat_key))
        self.db.commit()

    def chat_for_staff_message(self, staff_message_id: int) -> str | None:
        row = self.db.execute("SELECT chat_key FROM staff_messages WHERE staff_message_id=?", (staff_message_id,)).fetchone()
        return row[0] if row else None
