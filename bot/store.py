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
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    ism TEXT NOT NULL,
    familiya TEXT NOT NULL,
    telefon TEXT NOT NULL,
    viloyat TEXT NOT NULL,
    tuman TEXT NOT NULL,
    mahalla TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS savat (            -- ilovadagi savatcha (serverda: "N kishi savatiga qo'shdi" uchun)
    user_id INTEGER NOT NULL,
    pid INTEGER NOT NULL,
    qty INTEGER NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, pid)
);
CREATE INDEX IF NOT EXISTS savat_pid ON savat(pid, updated_at);
CREATE TABLE IF NOT EXISTS istak (            -- istaklar (♡ bosilgan mahsulotlar)
    user_id INTEGER NOT NULL,
    pid INTEGER NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (user_id, pid)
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
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(admins)")}
        if "rol" not in cols:   # eski bazalar: hamma mavjud yozuv admin bo'lib qoladi
            self.db.execute("ALTER TABLE admins ADD COLUMN rol TEXT NOT NULL DEFAULT 'admin'")
        if "manzil" not in {r[1] for r in self.db.execute("PRAGMA table_info(users)")}:
            # yetkazish manzili (JSON: viloyat, tuman, mahalla, kocha); bo'sh bo'lsa ro'yxatdagi manzil ishlatiladi
            self.db.execute("ALTER TABLE users ADD COLUMN manzil TEXT NOT NULL DEFAULT ''")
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

    # Ilovada ro'yxatdan o'tgan foydalanuvchilar (Telegram user ID bo'yicha)
    USER_FIELDS = ("ism", "familiya", "telefon", "viloyat", "tuman", "mahalla")

    def get_user(self, user_id: int) -> dict | None:
        row = self.db.execute(f"SELECT {', '.join(self.USER_FIELDS)} FROM users WHERE user_id=?", (user_id,)).fetchone()
        return dict(zip(self.USER_FIELDS, row)) if row else None

    def save_user(self, user_id: int, u: dict) -> None:
        now = time.time()
        self.db.execute(
            "INSERT INTO users(user_id, ism, familiya, telefon, viloyat, tuman, mahalla, created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET ism=excluded.ism, familiya=excluded.familiya, "
            "telefon=excluded.telefon, viloyat=excluded.viloyat, tuman=excluded.tuman, mahalla=excluded.mahalla, "
            "updated_at=excluded.updated_at",
            (user_id, *(u[k] for k in self.USER_FIELDS), now, now))
        self.db.commit()

    # Yetkazish manzili
    def get_manzil(self, user_id: int) -> dict | None:
        row = self.db.execute("SELECT manzil FROM users WHERE user_id=?", (user_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

    def set_manzil(self, user_id: int, manzil: dict) -> None:
        self.db.execute("UPDATE users SET manzil=? WHERE user_id=?", (json.dumps(manzil, ensure_ascii=False), user_id))
        self.db.commit()

    # Savatcha (ilova har o'zgarishda butun savatni yuboradi)
    SAVAT_DAYS = 30   # shundan eski savatlar "savatiga qo'shdi" soniga kirmaydi

    def set_savat(self, user_id: int, items: dict[int, int]) -> None:
        now = time.time()
        self.db.execute("DELETE FROM savat WHERE user_id=?", (user_id,))
        self.db.executemany("INSERT INTO savat(user_id, pid, qty, updated_at) VALUES(?,?,?,?)",
                            [(user_id, pid, qty, now) for pid, qty in items.items()])
        self.db.commit()

    def get_savat(self, user_id: int) -> dict[int, int]:
        return dict(self.db.execute("SELECT pid, qty FROM savat WHERE user_id=?", (user_id,)).fetchall())

    def savatdagilar(self, pid: int) -> int:
        """Shu mahsulot so'nggi 30 kunda nechta odamning savatida turibdi."""
        since = time.time() - self.SAVAT_DAYS * 86400
        return self.db.execute("SELECT COUNT(*) FROM savat WHERE pid=? AND updated_at>?", (pid, since)).fetchone()[0]

    # Istaklar
    def istaklar(self, user_id: int) -> list[int]:
        return [r[0] for r in self.db.execute("SELECT pid FROM istak WHERE user_id=? ORDER BY created_at DESC", (user_id,))]

    def set_istak(self, user_id: int, pid: int, on: bool) -> None:
        if on:
            self.db.execute("INSERT OR IGNORE INTO istak(user_id, pid, created_at) VALUES(?,?,?)", (user_id, pid, time.time()))
        else:
            self.db.execute("DELETE FROM istak WHERE user_id=? AND pid=?", (user_id, pid))
        self.db.commit()

    def users(self) -> list[dict]:
        """Ro'yxatdan o'tganlar, eng yangisi birinchi (Telegram nomi customers jadvalidan)."""
        rows = self.db.execute(
            f"SELECT u.user_id, {', '.join('u.' + k for k in self.USER_FIELDS)}, u.created_at, c.display "
            "FROM users u LEFT JOIN customers c ON c.chat_key = 'tg:' || u.user_id ORDER BY u.created_at DESC").fetchall()
        keys = ("user_id", *self.USER_FIELDS, "created_at", "telegram")
        return [dict(zip(keys, r)) for r in rows]

    # Panel jamoasi (Telegram user ID bo'yicha): rol "admin" (hammasi) yoki "xodim" (cheklangan bo'limlar)
    ROLLAR = ("admin", "xodim")

    def role(self, user_id: int) -> str | None:
        row = self.db.execute("SELECT rol FROM admins WHERE user_id=?", (user_id,)).fetchone()
        return row[0] if row else None

    def is_admin(self, user_id: int) -> bool:
        return self.role(user_id) == "admin"

    def is_staff(self, user_id: int) -> bool:
        """Admin yoki xodim: panelni ocha oladi."""
        return self.role(user_id) is not None

    def admins(self) -> list[dict]:
        rows = self.db.execute("SELECT user_id, name, added_by, added_at, rol FROM admins ORDER BY added_at").fetchall()
        return [{"user_id": r[0], "name": r[1], "added_by": r[2], "added_at": r[3], "rol": r[4]} for r in rows]

    def add_admin(self, user_id: int, name: str = "", added_by: int | None = None, rol: str = "admin") -> None:
        """Qo'shadi yoki rolini o'zgartiradi (bor bo'lsa ism bo'sh kelsa eskisi qoladi)."""
        if rol not in self.ROLLAR:
            raise ValueError(rol)
        self.db.execute("INSERT INTO admins(user_id, name, added_by, added_at, rol) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(user_id) DO UPDATE SET rol=excluded.rol, name=CASE WHEN excluded.name<>'' "
                        "THEN excluded.name ELSE admins.name END", (user_id, name, added_by, time.time(), rol))
        self.db.commit()

    def set_member_name(self, user_id: int, name: str) -> None:
        """Ismi bo'sh bo'lsa Telegram'dagi ismini yozib qo'yadi (rol o'zgarmaydi)."""
        self.db.execute("UPDATE admins SET name=? WHERE user_id=? AND name=''", (name, user_id))
        self.db.commit()

    def admin_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM admins WHERE rol='admin'").fetchone()[0]

    def remove_admin(self, user_id: int) -> None:
        self.db.execute("DELETE FROM admins WHERE user_id=?", (user_id,))
        self.db.commit()

    def link_staff_message(self, staff_message_id: int, chat_key: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO staff_messages VALUES(?,?)", (staff_message_id, chat_key))
        self.db.commit()

    def chat_for_staff_message(self, staff_message_id: int) -> str | None:
        row = self.db.execute("SELECT chat_key FROM staff_messages WHERE staff_message_id=?", (staff_message_id,)).fetchone()
        return row[0] if row else None
