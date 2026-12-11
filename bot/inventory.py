"""Stock shared by the local registers and the Mini App."""
import hashlib
import hmac
import json
import os
import time
from collections import Counter, defaultdict
from contextlib import contextmanager

from .katalog import Catalog, Product

PAYMENT_METHODS = frozenset({"cash", "card", "click", "payme", "debt"})   # debt: nasiya (mijoz qarzi)
DEBT_PAY_METHODS = frozenset({"cash", "card", "click", "payme"})            # nasiyani nima bilan to'lash mumkin


@contextmanager
def warehouse_write(db):
    """Join the document transaction when the caller already holds its write lock."""
    if db.in_transaction:
        yield
    else:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield


def line_amount(item: dict) -> int:
    """Chekdagi qatorning haqiqiy summasi: sotuvda chegirma ayrilgan, qaytarishda qaytarilgan pul."""
    if "amount" in item:
        return item["amount"]
    return item["qty"] * item["price"] - item.get("discount", 0)


def spread_discount(amounts: list[int], discount: int) -> list[int]:
    """Chek chegirmasini qatorlarga summasiga mutanosib bo'ladi (butun so'm, yig'indisi aynan discount)."""
    gross = sum(amounts)
    if not discount or not gross:
        return [0] * len(amounts)
    shares = [discount * a // gross for a in amounts]
    rest = discount - sum(shares)
    order = sorted(range(len(amounts)), key=lambda i: -(discount * amounts[i] % gross))
    for i in order[:rest]:
        shares[i] += 1
    return shares

SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory (
    product_id INTEGER PRIMARY KEY REFERENCES products(id),
    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    weight_g INTEGER NOT NULL DEFAULT 0 CHECK (weight_g >= 0),
    barcode TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS inventory_movements (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    delta INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS inventory_movements_product ON inventory_movements(product_id, id);
CREATE TABLE IF NOT EXISTS stock_thresholds (
    product_id INTEGER PRIMARY KEY REFERENCES products(id),
    minimum INTEGER NOT NULL CHECK (minimum >= 0)
);
CREATE TABLE IF NOT EXISTS inventory_counts (
    request_id TEXT PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    register_id INTEGER NOT NULL CHECK (register_id >= 1),
    expected_revision INTEGER NOT NULL,
    previous_quantity INTEGER NOT NULL,
    actual_quantity INTEGER NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS register_receipts (
    request_id TEXT PRIMARY KEY,
    register_id INTEGER NOT NULL CHECK (register_id >= 1),
    items TEXT NOT NULL,
    receipt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS register_returns (
    request_id TEXT PRIMARY KEY,
    sale_id TEXT NOT NULL REFERENCES register_receipts(request_id),
    signature TEXT NOT NULL,
    receipt TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS register_returns_sale ON register_returns(sale_id);
CREATE TABLE IF NOT EXISTS shop_holds (
    id TEXT PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    signature TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'accepted', 'cancelled', 'fulfilled')),
    crm_id TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS shop_hold_items (
    hold_id TEXT NOT NULL REFERENCES shop_holds(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (hold_id, product_id)
);
CREATE INDEX IF NOT EXISTS shop_hold_items_product ON shop_hold_items(product_id);
CREATE VIEW IF NOT EXISTS available_inventory AS
SELECT inventory.product_id, inventory.weight_g, inventory.barcode, inventory.quantity - COALESCE((
    SELECT SUM(items.quantity)
    FROM shop_hold_items AS items JOIN shop_holds AS holds ON holds.id = items.hold_id
    WHERE items.product_id = inventory.product_id AND holds.state IN ('pending', 'accepted')
      AND holds.expires_at > CAST(strftime('%s', 'now') AS INTEGER)
), 0) AS quantity
FROM inventory;
"""


EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS registers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    pw_hash TEXT,                 -- NULL: faqat bosh parol (POS_PASSWORD) bilan kiriladi
    active INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pos_staff (
    id INTEGER PRIMARY KEY,
    register_id INTEGER NOT NULL REFERENCES registers(id),
    login TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    pw_hash TEXT NOT NULL,
    max_discount INTEGER NOT NULL CHECK (max_discount BETWEEN 0 AND 100),
    can_return INTEGER NOT NULL CHECK (can_return IN (0, 1)),
    active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS pos_staff_register ON pos_staff(register_id);
CREATE TABLE IF NOT EXISTS stock_conflicts (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL,
    register_id INTEGER,
    request_id TEXT NOT NULL,
    kind TEXT NOT NULL,           -- qoldiq: oflayn sotuvda qoldiq yetmadi | narx: oflayn paytda narx o'zgargan
    expected INTEGER,
    actual INTEGER,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_reports (day TEXT PRIMARY KEY, sent_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS register_shifts (   -- smena: ochilganidan yopilguncha (Z hisobot = report)
    id INTEGER PRIMARY KEY,
    register_id INTEGER NOT NULL,
    request_id TEXT NOT NULL UNIQUE,
    opened_at INTEGER NOT NULL,
    opening_cash INTEGER NOT NULL DEFAULT 0,
    closed_at INTEGER,
    counted_cash INTEGER,
    report TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS register_shifts_open ON register_shifts(register_id) WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS cash_operations (   -- inkassatsiya: kassaga pul qo'yish / kassadan olish
    request_id TEXT PRIMARY KEY,
    register_id INTEGER NOT NULL,
    shift_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('in', 'out')),
    amount INTEGER NOT NULL CHECK (amount > 0),
    note TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS debt_entries (      -- nasiya daftari: + qarz berildi, - qarz to'landi/qaytarildi
    request_id TEXT PRIMARY KEY,
    phone TEXT NOT NULL,
    name TEXT NOT NULL,
    amount INTEGER NOT NULL,
    method TEXT,
    register_id INTEGER,
    sale_id TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS debt_entries_phone ON debt_entries(phone, created_at);
CREATE TABLE IF NOT EXISTS register_customers (
    phone TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    last_seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS deleted_checks (    -- kassir savatdan o'chirgan qator yoki butun chek (nazorat uchun)
    request_id TEXT PRIMARY KEY,
    register_id INTEGER NOT NULL,
    shift_id INTEGER,
    kind TEXT NOT NULL CHECK (kind IN ('line', 'check')),
    items TEXT NOT NULL,
    total INTEGER NOT NULL CHECK (total >= 0),
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS deleted_checks_shift ON deleted_checks(shift_id);
CREATE TABLE IF NOT EXISTS expiry_lots (       -- yaroqlilik muddati: har kirim partiyasi (YesPOS: muddat nazorati)
    request_id TEXT PRIMARY KEY,
    product_id INTEGER NOT NULL,
    expires_on TEXT NOT NULL,     -- YYYY-MM-DD
    qty INTEGER NOT NULL CHECK (qty > 0),
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS expiry_lots_product ON expiry_lots(product_id, created_at);
CREATE TABLE IF NOT EXISTS product_barcodes (   -- qo'shimcha shtrix-kodlar (asosiysi inventory.barcode)
    code TEXT PRIMARY KEY,
    product_id INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS product_barcodes_product ON product_barcodes(product_id);
"""


def migrate(db) -> None:
    """Eski bazani yangilaydi: kassalar soni cheklanmagan, harakatlarda kassa va tannarx, o'rtacha tannarx."""
    db.executescript(SCHEMA + EXTRA_SCHEMA)
    for table in ("inventory_counts", "register_receipts"):
        sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()[0]
        if "IN (1, 2)" in sql:   # local-pos'da faqat 2 ta kassa edi: jadval chekovsiz qayta quriladi
            with db:
                body = sql[sql.index("("):]   # ustunlar qismi (sqlite_master'da "IF NOT EXISTS" saqlanmaydi)
                db.execute(f"CREATE TABLE {table}_yangi "
                           + body.replace("CHECK (register_id IN (1, 2))", "CHECK (register_id >= 1)"))
                db.execute(f"INSERT INTO {table}_yangi SELECT * FROM {table}")
                db.execute(f"DROP TABLE {table}")
                db.execute(f"ALTER TABLE {table}_yangi RENAME TO {table}")
    for table, col, ddl in (("inventory", "avg_cost", "INTEGER"),          # o'rtacha tannarx (dona, so'm)
                            ("inventory_movements", "register_id", "INTEGER"),
                            ("inventory_movements", "unit_cost", "INTEGER"),
                            ("inventory", "mxik", "TEXT"),
                            ("inventory", "wholesale_price", "INTEGER"),   # ulgurji narx (YesPOS: narx turlari)
                            ("inventory", "wholesale_min", "INTEGER"),
                            # Tovar kartasi (YesPOS tartibi): o'lchov, blok, ta'minotchi, belgilar, MXIK birligi
                            ("inventory", "unit", "TEXT"),             # dona/kg/litr/metr/blok; NULL = dona
                            ("inventory", "pack_qty", "INTEGER"),      # 1 blokda necha dona
                            ("inventory", "supplier_id", "INTEGER"),   # asosiy yetkazib beruvchi
                            ("inventory", "serial", "INTEGER NOT NULL DEFAULT 0"),
                            ("inventory", "online", "INTEGER NOT NULL DEFAULT 1"),
                            ("inventory", "vat", "INTEGER NOT NULL DEFAULT 0"),      # QQS solinadi
                            ("inventory", "marked", "INTEGER NOT NULL DEFAULT 0"),   # markirovkali
                            ("inventory", "mxik_unit", "TEXT"),        # MXIK o'lchov birligi (katalogdagi nomi)
                            ("inventory", "komitet", "TEXT"),
                            ("register_shifts", "opened_by", "TEXT"),
                            ("deleted_checks", "staff", "TEXT")):
        if col not in [r[1] for r in db.execute(f"PRAGMA table_info({table})")]:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    if not db.execute("SELECT 1 FROM registers").fetchone():
        db.executemany("INSERT INTO registers(id, name, created_at) VALUES (?, ?, ?)",
                       [(1, "Kassa 1", int(time.time())), (2, "Kassa 2", int(time.time()))])
    db.commit()
    db.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS inventory_cost_history (
            id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, cost INTEGER, created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS inventory_cost_history_product ON inventory_cost_history(product_id, created_at, id);
        -- O'rtacha tannarx qanday chiqqani (YesPOS «O'rtacha tannarx» videosi): har kirimdagi hisob
        CREATE TABLE IF NOT EXISTS inventory_cost_calc (
            id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, before_qty INTEGER NOT NULL, before_cost INTEGER,
            qty INTEGER NOT NULL, cost INTEGER NOT NULL, new_cost INTEGER NOT NULL, ref TEXT, created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS inventory_cost_calc_product ON inventory_cost_calc(product_id, id);
        INSERT INTO inventory_cost_history(product_id, cost, created_at)
        SELECT i.product_id, i.avg_cost, unixepoch() FROM inventory i
        WHERE NOT EXISTS (SELECT 1 FROM inventory_cost_history h WHERE h.product_id=i.product_id);
        CREATE TRIGGER IF NOT EXISTS inventory_cost_insert AFTER INSERT ON inventory BEGIN
            INSERT INTO inventory_cost_history(product_id, cost, created_at)
            VALUES (NEW.product_id, NEW.avg_cost, unixepoch());
        END;
        CREATE TRIGGER IF NOT EXISTS inventory_cost_change AFTER UPDATE OF avg_cost ON inventory
        WHEN OLD.avg_cost IS NOT NEW.avg_cost BEGIN
            INSERT INTO inventory_cost_history(product_id, cost, created_at)
            VALUES (NEW.product_id, NEW.avg_cost, unixepoch());
        END;
        COMMIT;
    """)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return salt.hex() + "$" + digest.hex()


def password_ok(password: str, stored: str | None) -> bool:
    if not stored or "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
    return hmac.compare_digest(got.hex(), digest)


class StockError(ValueError):
    pass


class HoldExpired(StockError):
    pass


class Inventory:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.db = catalog.db
        migrate(self.db)

    # ---------- Kassalar ----------
    def registers(self, include_inactive: bool = False) -> list[dict]:
        rows = self.db.execute("SELECT id, name, pw_hash IS NOT NULL, active FROM registers "
                               + ("" if include_inactive else "WHERE active=1 ") + "ORDER BY id").fetchall()
        return [{"id": i, "name": n, "has_password": bool(h), "active": bool(a)} for i, n, h, a in rows]

    def register_name(self, register: int) -> str:
        row = self.db.execute("SELECT name FROM registers WHERE id=?", (register,)).fetchone()
        return row[0] if row else f"Kassa {register}"

    def require_register(self, register: int) -> int:
        if not self.db.execute("SELECT 1 FROM registers WHERE id=? AND active=1", (register,)).fetchone():
            raise StockError("Bunday kassa yo'q yoki o'chirilgan")
        return register

    def check_register_password(self, register: int, password: str) -> bool:
        row = self.db.execute("SELECT pw_hash FROM registers WHERE id=? AND active=1", (register,)).fetchone()
        return bool(row) and password_ok(password, row[0])

    def staff_required(self, register: int) -> bool:
        return self.db.execute("SELECT 1 FROM pos_staff WHERE register_id=? LIMIT 1", (register,)).fetchone() is not None

    def staff_accounts(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, register_id, login, name, max_discount, can_return, active FROM pos_staff ORDER BY name, id"
        )
        return [dict(id=pid, register=register, login=login, name=name, max_discount=limit,
                     can_return=bool(can_return), active=bool(active)) for pid, register, login, name, limit, can_return, active in rows]

    def save_staff(self, pid: int | None, register: int, login: str, name: str, password: str | None,
                   max_discount: int, can_return: bool, active: bool) -> dict:
        encoded = hash_password(password) if password else None
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM pos_staff WHERE login=? AND id IS NOT ?", (login, pid)).fetchone():
                raise StockError("Bu login band")
            if pid is None:
                self.require_register(register)
                if not encoded:
                    raise StockError("PIN yoki parolni yozing")
                insert = self.db.execute(
                    "INSERT INTO pos_staff(register_id, login, name, pw_hash, max_discount, can_return, active) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)", (register, login, name, encoded, max_discount, can_return, active)
                )
                pid = insert.lastrowid
            else:
                updated = self.db.execute(
                    "UPDATE pos_staff SET name=?, pw_hash=COALESCE(?, pw_hash), max_discount=?, can_return=?, active=? "
                    "WHERE id=? AND register_id=? AND login=?",
                    (name, encoded, max_discount, can_return, active, pid, register, login),
                )
                if not updated.rowcount:
                    raise StockError("Xodim topilmadi yoki uning kassasi va logini o‘zgartirilgan")
        return next(account for account in self.staff_accounts() if account["id"] == pid)

    def add_register(self, name: str, password: str | None) -> dict:
        with self.db:
            new_id = (self.db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM registers").fetchone()[0])
            self.db.execute("INSERT INTO registers(id, name, pw_hash, created_at) VALUES (?, ?, ?, ?)",
                            (new_id, name, hash_password(password) if password else None, int(time.time())))
        return next(r for r in self.registers(True) if r["id"] == new_id)

    def update_register(self, register: int, name: str | None = None, password: str | None = None,
                        active: bool | None = None) -> dict:
        with self.db:
            if not self.db.execute("SELECT 1 FROM registers WHERE id=?", (register,)).fetchone():
                raise StockError("Kassa topilmadi")
            if name is not None:
                self.db.execute("UPDATE registers SET name=? WHERE id=?", (name, register))
            if password is not None:
                self.db.execute("UPDATE registers SET pw_hash=? WHERE id=?",
                                (hash_password(password) if password else None, register))
            if active is not None:
                if not active and self.db.execute("SELECT COUNT(*) FROM registers WHERE active=1 AND id<>?",
                                                  (register,)).fetchone()[0] == 0:
                    raise StockError("Oxirgi faol kassani o'chirib bo'lmaydi")
                self.db.execute("UPDATE registers SET active=? WHERE id=?", (int(active), register))
        return next(r for r in self.registers(True) if r["id"] == register)

    def conflicts(self, since: int = 0) -> list[dict]:
        rows = self.db.execute(
            "SELECT c.product_id, COALESCE(p.name, '?'), c.register_id, c.kind, c.expected, c.actual, c.created_at "
            "FROM stock_conflicts c LEFT JOIN products p ON p.id=c.product_id WHERE c.created_at>=? ORDER BY c.id DESC",
            (since,)).fetchall()
        return [{"product_id": a, "name": b, "register": c, "kind": d, "expected": e, "actual": f, "created_at": g}
                for a, b, c, d, e, f, g in rows]

    def _conflict(self, pid: int, register: int, request_id: str, kind: str, expected, actual, at: int) -> None:
        self.db.execute("INSERT INTO stock_conflicts(product_id, register_id, request_id, kind, expected, actual, "
                        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (pid, register, request_id, kind, expected, actual, at))

    def quantities(self) -> dict[int, int]:
        return dict(self.db.execute("SELECT product_id, quantity FROM available_inventory"))

    def product(self, p: Product) -> dict:
        details = self.db.execute(
            "SELECT available.quantity, available.weight_g, available.barcode, inventory.quantity, "
            "threshold.minimum, COALESCE((SELECT MAX(id) FROM inventory_movements m WHERE m.product_id=inventory.product_id), 0), "
            "inventory.avg_cost, inventory.mxik, inventory.wholesale_price, inventory.wholesale_min, "
            "inventory.unit, inventory.pack_qty, inventory.supplier_id, inventory.serial, inventory.online, "
            "inventory.vat, inventory.marked, inventory.mxik_unit, inventory.komitet, "
            "(SELECT group_concat(code, char(10)) FROM (SELECT code FROM product_barcodes b "
            "WHERE b.product_id=inventory.product_id ORDER BY rowid)) "
            "FROM inventory JOIN available_inventory available USING (product_id) "
            "LEFT JOIN stock_thresholds threshold USING (product_id) WHERE inventory.product_id=?", (p.id,)
        ).fetchone()
        (quantity, weight, barcode, physical, minimum, revision, cost, mxik, wholesale, wholesale_min,
         unit, pack_qty, supplier, serial, online, vat, marked, mxik_unit, komitet, extra) = details or (
            None, 0, None, None, None, 0, None, None, None, None, None, None, None, 0, 1, 0, 0, None, None, None)
        return {**p.public(), "stock": quantity, "weight_g": weight,
                "barcode": barcode, "qr": f"ASMO-POS:{p.id}", "physical": physical,
                "reserved": physical - quantity if physical is not None else 0,
                "minimum": minimum, "revision": revision, "avg_cost": cost, "mxik": mxik,
                "wholesale_price": wholesale, "wholesale_min": wholesale_min,
                "unit": unit or "dona", "pack_qty": pack_qty, "supplier_id": supplier,
                "serial": bool(serial), "online": bool(online), "vat": bool(vat), "marked": bool(marked),
                "mxik_unit": mxik_unit, "komitet": komitet,
                "barcodes": [barcode, *(extra.split("\n") if extra else [])] if barcode else
                            (extra.split("\n") if extra else [])}

    def set_threshold(self, pid: int, minimum: int | None) -> dict:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            p = self.catalog.get(pid)
            if not p:
                raise StockError("Mahsulot topilmadi")
            if minimum is None:
                self.db.execute("DELETE FROM stock_thresholds WHERE product_id=?", (pid,))
            else:
                if self.product(p)["physical"] is None:
                    raise StockError("Avval mahsulot qoldig‘ini kiriting yoki sanang")
                self.db.execute("INSERT INTO stock_thresholds VALUES (?, ?) "
                                "ON CONFLICT(product_id) DO UPDATE SET minimum=excluded.minimum", (pid, minimum))
            return self.product(p)

    def stock_count(self, pid: int, register: int, request_id: str, expected_revision: int,
                    actual: int, reason: str, *, movement: str = "count") -> dict:
        with warehouse_write(self.db):
            p = self.catalog.get(pid)
            if not p:
                raise StockError("Mahsulot topilmadi")
            previous = self.db.execute(
                "SELECT product_id, register_id, expected_revision, actual_quantity, reason "
                "FROM inventory_counts WHERE request_id=?", (request_id,)
            ).fetchone()
            if previous:
                if previous != (pid, register, expected_revision, actual, reason):
                    raise StockError("Bu inventarizatsiya raqami boshqa yozuvga tegishli")
                return self.product(p)
            current = self.product(p)
            if current["revision"] != expected_revision:
                raise StockError("Sanash davomida qoldiq o‘zgardi. Yangilangan qoldiq bilan qayta sanang.")
            if actual < current["reserved"]:
                raise StockError(f"{current['reserved']} dona buyurtmaga band. Sanoqni saqlashdan oldin bandni tekshiring.")
            before = current["physical"] or 0
            self.db.execute(
                "INSERT INTO inventory(product_id, quantity) VALUES (?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET quantity=excluded.quantity", (pid, actual)
            )
            self.db.execute("INSERT INTO inventory_counts VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (request_id, pid, register, expected_revision, before, actual, reason))
            self._movement(pid, actual - before, f"{movement}:{request_id}", register, current["avg_cost"])
            return self.product(p)

    def movement_history(self, pid: int, *, start: int = 0, stop: int = 0, before: int = 0,
                         kind: str = "", limit: int = 50) -> list[dict]:
        rows = self.db.execute(
            "WITH history AS (SELECT m.*, i.quantity - COALESCE(SUM(m.delta) OVER (ORDER BY m.id DESC "
            "ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS balance "
            "FROM inventory_movements m LEFT JOIN inventory i ON i.product_id=m.product_id WHERE m.product_id=?) "
            "SELECT m.id, m.delta, m.created_at, m.request_id, c.reason, "
            "COALESCE(c.previous_quantity, m.balance-m.delta), COALESCE(c.actual_quantity, m.balance), "
            "m.register_id, m.unit_cost "
            "FROM history m LEFT JOIN inventory_counts c ON c.request_id=substr(m.request_id, instr(m.request_id, ':')+1) "
            "AND substr(m.request_id, 1, instr(m.request_id, ':')-1) IN ('count', 'writeoff') "
            "WHERE (?=0 OR m.id<?) AND (?=0 OR m.created_at>=?) AND (?=0 OR m.created_at<?) "
            "AND (?='' OR substr(m.request_id, 1, instr(m.request_id, ':')-1)=?) "
            "ORDER BY m.id DESC LIMIT ?", (pid, before, before, start, start, stop, stop, kind, kind, limit),
        ).fetchall()
        movements = []
        for mid, delta, ts, key, reason, previous, actual, register, cost in rows:
            parts = key.split(":")
            document = parts[2] if len(parts) >= 4 and parts[1] == "doc" else None
            # YesPOS «Tovar tarixi»: «Hujjat» ustuni. Chek, qaytarish va boshqa amallarning o'z raqami bor.
            ref = document or (parts[1] if len(parts) >= 2 and parts[0] != "initial" else None)
            movements.append(dict(id=mid, delta=delta, created_at=ts, type=parts[0], reason=reason,
                                  before=previous, actual=actual, register=register, cost=cost,
                                  document=document, ref=ref, price=self._price_at(pid, key, ts)))
        return movements

    def _price_at(self, pid: int, key: str, ts: int) -> int | None:
        """Harakat paytidagi sotuv narxi: sotuvda chekdagi narx, boshqalarida o'sha kungi chakana narx."""
        kind, _, request_id = key.partition(":")
        if kind == "sale":
            row = self.db.execute("SELECT receipt FROM register_receipts WHERE request_id=?", (request_id,)).fetchone()
            if row:
                for item in json.loads(row[0]).get("items", []):
                    if item.get("id") == pid and item.get("price") is not None:
                        return item["price"]
        later = self.db.execute("SELECT previous_price FROM catalog_price_changes WHERE product_id=? AND created_at>? "
                                "ORDER BY id LIMIT 1", (pid, ts)).fetchone()
        if later:
            return later[0]
        row = self.db.execute("SELECT price FROM products WHERE id=?", (pid,)).fetchone()
        return row[0] if row else None

    def lookup(self, code: str) -> dict | None:
        if code.startswith("ASMO-POS:"):
            digits = code.removeprefix("ASMO-POS:")
            pid = int(digits) if digits.isascii() and digits.isdecimal() and len(digits) <= 18 else None
        else:
            match = self.db.execute("SELECT product_id FROM inventory WHERE barcode=? UNION ALL "
                                    "SELECT product_id FROM product_barcodes WHERE code=? LIMIT 1",
                                    (code, code)).fetchone()
            pid = match[0] if match else None
        product = self.catalog.get(pid) if pid is not None else None
        return self.product(product) if product else None

    def _movement(self, pid: int, delta: int, request_id: str, register: int | None = None,
                  unit_cost: int | None = None, at: int | None = None) -> None:
        self.db.execute(
            "INSERT INTO inventory_movements(product_id, delta, request_id, created_at, register_id, unit_cost) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (pid, delta, request_id, at or int(time.time()), register, unit_cost),
        )

    def _add_cost(self, pid: int, qty: int, cost: int | None, ref: str | None = None) -> None:
        """Kirimdan keyin o'rtacha tannarx: (eski qoldiq × eski tannarx + kirim × kelish narxi) / jami.
        Hisob `inventory_cost_calc` ga yoziladi: tovar kartasida «qanday chiqdi» ko'rsatiladi."""
        if cost is None:
            return
        have, avg = self.db.execute("SELECT quantity, avg_cost FROM inventory WHERE product_id=?", (pid,)).fetchone()
        before = max(0, have - qty)   # kirim allaqachon qo'shilgan
        new_avg = cost if avg is None or before == 0 else round((before * avg + qty * cost) / (before + qty))
        self.db.execute("UPDATE inventory SET avg_cost=? WHERE product_id=?", (new_avg, pid))
        self.db.execute("INSERT INTO inventory_cost_calc(product_id, before_qty, before_cost, qty, cost, new_cost, ref, "
                        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (pid, before, None if avg is None or before == 0 else avg, qty, cost, new_avg, ref,
                         int(time.time())))

    def cost_calcs(self, pid: int, limit: int = 20) -> list[dict]:
        """Oxirgi kirimlarda o'rtacha tannarx hisobi (yangisi birinchi)."""
        rows = self.db.execute(
            "SELECT before_qty, before_cost, qty, cost, new_cost, ref, created_at FROM inventory_cost_calc "
            "WHERE product_id=? ORDER BY id DESC LIMIT ?", (pid, limit))
        return [dict(before_qty=bq, before_cost=bc, qty=q, cost=c, new_cost=n, ref=r, created_at=t)
                for bq, bc, q, c, n, r, t in rows]

    def add_product(self, name: str, price: int, qty: int, weight: int, barcode: str, photo: bytes,
                    cost: int | None = None, register: int | None = None, *, category: str = "",
                    mxik: str | None = None) -> dict:
        if barcode.startswith("ASMO-POS:"):
            raise StockError("Bu kod tizimning ichki QR kodlari uchun ajratilgan")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if barcode and self._code_owner(barcode, 0):
                raise StockError("Kod boshqa mahsulotga biriktirilgan")
            p = self.catalog.insert(name, price, "", category)
            self.db.execute("INSERT INTO inventory(product_id, quantity, weight_g, barcode, avg_cost, mxik) "
                            "VALUES (?, ?, ?, ?, ?, ?)", (p.id, qty, weight, barcode or None, cost, mxik or None))
            self._movement(p.id, qty, f"initial:{p.id}", register, cost)
            original = self.catalog.original_path(p.id)
            original.parent.mkdir(parents=True, exist_ok=True)
            original.write_bytes(photo)
            self.catalog.photo_path(p.id).write_bytes(photo)
            return self.product(p)

    def edit_product(self, pid: int, name: str, price: int, weight: int, barcode: str,
                     mxik: str | None = None, wholesale: tuple[int | None, int | None] | None = None,
                     *, category: str | None = None, card: dict | None = None) -> dict:
        """wholesale: (ulgurji narx, necha donadan avtomatik) yoki None (o'zgartirilmaydi).
        card: tovar kartasining qo'shimcha maydonlari (CARD_FIELDS va "barcodes") yoki None."""
        if barcode.startswith("ASMO-POS:"):
            raise StockError("Bu kod tizimning ichki QR kodlari uchun ajratilgan")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.catalog.get(pid):
                raise StockError("Mahsulot topilmadi")
            if barcode and self._code_owner(barcode, pid):
                raise StockError("Kod boshqa mahsulotga biriktirilgan")
            self.db.execute("UPDATE products SET name=?, price=?, kategoriya=COALESCE(?, kategoriya), updated_at=? WHERE id=?",
                            (name, price, category, time.time(), pid))
            self.db.execute(
                "INSERT INTO inventory(product_id, weight_g, barcode) VALUES (?, ?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET weight_g=excluded.weight_g, barcode=excluded.barcode",
                (pid, weight, barcode or None),
            )
            if mxik is not None:   # None: o'zgartirilmaydi (eski mijozlar maydonni yubormaydi)
                self.db.execute("UPDATE inventory SET mxik=? WHERE product_id=?", (mxik or None, pid))
            if wholesale is not None:
                self.db.execute("UPDATE inventory SET wholesale_price=?, wholesale_min=? WHERE product_id=?",
                                (*wholesale, pid))
            if card is not None:
                self._save_card(pid, barcode, card)
            return self.product(self.catalog.get(pid))

    CARD_FIELDS = ("unit", "pack_qty", "supplier_id", "serial", "online", "vat", "marked", "mxik_unit", "komitet")

    def _code_owner(self, code: str, pid: int) -> int | None:
        """Kod (asosiy yoki qo'shimcha shtrix-kod) boshqa mahsulotniki bo'lsa, o'sha mahsulot raqami."""
        row = self.db.execute("SELECT product_id FROM inventory WHERE barcode=? AND product_id<>? UNION ALL "
                              "SELECT product_id FROM product_barcodes WHERE code=? AND product_id<>? LIMIT 1",
                              (code, pid, code, pid)).fetchone()
        return row[0] if row else None

    def _save_card(self, pid: int, barcode: str, card: dict) -> None:
        fields = [f for f in self.CARD_FIELDS if f in card]
        if fields:
            self.db.execute(f"UPDATE inventory SET {', '.join(f + '=?' for f in fields)} WHERE product_id=?",
                            (*(card[f] for f in fields), pid))
        if "barcodes" in card:
            extra = [c for c in dict.fromkeys(card["barcodes"]) if c and c != barcode]
            for code in extra:
                if code.startswith("ASMO-POS:"):
                    raise StockError("Bu kod tizimning ichki QR kodlari uchun ajratilgan")
                if self._code_owner(code, pid):
                    raise StockError(f"{code} kodi boshqa mahsulotga biriktirilgan")
            self.db.execute("DELETE FROM product_barcodes WHERE product_id=?", (pid,))
            self.db.executemany("INSERT INTO product_barcodes(code, product_id) VALUES (?, ?)",
                                [(code, pid) for code in extra])

    def archive_product(self, pid: int) -> None:
        """Tovar kartasidagi «O'chirish»: tovar ro'yxatdan olinadi, savdo va ombor tarixi saqlanadi."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            p = self.catalog.get(pid)
            if not p:
                raise StockError("Mahsulot topilmadi")
            if self.product(p)["reserved"]:
                raise StockError("Tovar Telegram buyurtmasida band: avval buyurtmani yakunlang")
            self.db.execute("UPDATE products SET active=0, updated_at=? WHERE id=?", (time.time(), pid))
            self.db.execute("DELETE FROM product_barcodes WHERE product_id=?", (pid,))
            self.db.execute("UPDATE inventory SET barcode=NULL WHERE product_id=?", (pid,))

    def set_product_categories(self, ids: list[int], category: str) -> int:
        with warehouse_write(self.db):
            for pid in ids:
                if not self.catalog.get(pid):
                    raise StockError(f"Mahsulot topilmadi (№{pid})")
            now = time.time()
            self.db.executemany("UPDATE products SET kategoriya=?, updated_at=? WHERE id=? AND kategoriya IS NOT ?",
                                [(category, now, pid, category) for pid in ids])
            return len(ids)

    def add_lot(self, pid: int, qty: int, expires_on: str | None, key: str) -> None:
        """Kirim partiyasining yaroqlilik muddati (tranzaksiya ichida chaqiriladi)."""
        if expires_on:
            self.db.execute("INSERT OR IGNORE INTO expiry_lots VALUES (?, ?, ?, ?, ?)",
                            (key, pid, expires_on, qty, int(time.time())))

    def expiring(self, until: str) -> list[dict]:
        """Muddati `until` gacha tugaydigan, hali omborda turgan partiyalar.
        Sotuv eng eski partiyadan ketadi deb olinadi (FIFO): qoldiq eng yangi partiyalarga taqsimlanadi."""
        out = []
        stock = dict(self.db.execute("SELECT product_id, quantity FROM inventory"))
        lots = defaultdict(list)
        for key, pid, exp, qty, at in self.db.execute(
                "SELECT request_id, product_id, expires_on, qty, created_at FROM expiry_lots "
                "ORDER BY created_at DESC, rowid DESC"):
            lots[pid].append((exp, qty, at))
        for pid, rows in lots.items():
            left = stock.get(pid, 0)
            product = self.catalog.get(pid)
            for exp, qty, at in rows:
                if left <= 0:
                    break
                in_stock = min(qty, left)
                left -= in_stock
                if exp <= until and product:
                    out.append({"id": pid, "name": product.name, "price": product.price, "expires_on": exp,
                                "qty": in_stock, "received_at": at})
        return sorted(out, key=lambda r: (r["expires_on"], r["name"]))

    def receive(self, pid: int, qty: int, request_id: str, register: int | None = None,
                cost: int | None = None, expires_on: str | None = None) -> dict:
        """Kirim. cost: bir dona kelish (xarid) narxi; berilsa o'rtacha tannarx yangilanadi."""
        receipt_id = f"receive:{request_id}"
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            p = self.catalog.get(pid)
            if not p:
                raise StockError("Mahsulot topilmadi")
            previous = self.db.execute(
                "SELECT product_id, delta FROM inventory_movements WHERE request_id=?", (receipt_id,)
            ).fetchone()
            if previous:
                if previous != (pid, qty):
                    raise StockError("Bu kirim raqami boshqa amal uchun ishlatilgan")
                return self.product(p)
            self.db.execute(
                "INSERT INTO inventory(product_id, quantity) VALUES (?, ?) "
                "ON CONFLICT(product_id) DO UPDATE SET quantity=quantity+excluded.quantity", (pid, qty)
            )
            self._add_cost(pid, qty, cost, receipt_id)
            self._movement(pid, qty, receipt_id, register, cost)
            self.add_lot(pid, qty, expires_on, receipt_id)
            return self.product(p)

    def begin_hold(self, hold_id: str, customer: int, signature: str, items: list[tuple[int, int, str]],
                   lifetime: int) -> dict:
        now = int(time.time())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute(
                "SELECT customer_id, signature, expires_at, state, crm_id, "
                "EXISTS (SELECT 1 FROM shop_hold_items WHERE hold_id=shop_holds.id) "
                "FROM shop_holds WHERE id=?", (hold_id,)
            ).fetchone()
            if old:
                uid, previous_signature, expiry, state, crm, tracked = old
                if (uid, previous_signature) != (customer, signature):
                    raise StockError("Bu buyurtma raqami boshqa so‘rovga tegishli")
                if state in {"accepted", "fulfilled"}:
                    return {"crm_id": crm, "expires_at": expiry if tracked and state == "accepted" and expiry > now else None}
                if state == "pending" and expiry > now:
                    raise StockError("Buyurtma tekshirilmoqda. Birozdan so‘ng shu so‘rovni qayta yuboring.")
                raise HoldExpired("Buyurtma bandi faol emas. Savatni tekshirib, qayta yuboring.")

            stock = self.quantities()
            tracked = []
            for pid, qty, name in items:
                if pid not in stock:
                    continue  # Existing made-to-order catalog entries have no physical inventory.
                if qty > stock[pid]:
                    raise StockError(f"«{name}» tugagan." if stock[pid] <= 0 else
                                     f"«{name}» dan omborda faqat {stock[pid]} ta qoldi. Sonini kamaytiring.")
                tracked.append((hold_id, pid, qty))
            expiry = now + lifetime
            self.db.execute(
                "INSERT INTO shop_holds(id, customer_id, signature, expires_at) VALUES (?, ?, ?, ?)",
                (hold_id, customer, signature, expiry),
            )
            self.db.executemany("INSERT INTO shop_hold_items VALUES (?, ?, ?)", tracked)
            return {"crm_id": None, "expires_at": expiry if tracked else None}

    def accept_hold(self, hold_id: str, crm_id: str) -> None:
        with self.db:
            self.db.execute("UPDATE shop_holds SET crm_id=?, state='accepted' WHERE id=? AND state='pending'",
                            (crm_id, hold_id))

    def release_pending(self, hold_id: str) -> None:
        """Buyurtma CRM'ga yozilmay qolsa: band darhol bo'shaydi (mijoz yangi so'rov bilan qayta yuboradi)."""
        with self.db:
            self.db.execute("UPDATE shop_holds SET state='cancelled' WHERE id=? AND state='pending'", (hold_id,))

    def hold_statuses(self) -> dict:
        now = int(time.time())
        return {crm: {"state": "expired" if state == "accepted" and expiry <= now else state,
                      "expires_at": expiry if state == "accepted" and expiry > now else None}
                for crm, state, expiry in self.db.execute(
                    "SELECT crm_id, state, expires_at FROM shop_holds WHERE crm_id IS NOT NULL "
                    "AND EXISTS (SELECT 1 FROM shop_hold_items WHERE hold_id=shop_holds.id)"
                )}

    def change_hold(self, crm_id: str, target: str) -> None:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            existing = self.db.execute(
                "SELECT id, state, expires_at FROM shop_holds WHERE crm_id=?", (crm_id,)
            ).fetchone()
            if not existing:
                return
            hold_id, state, expiry = existing
            if state == target:
                return
            if state in {"cancelled", "fulfilled"}:
                raise StockError("Bu buyurtma omborda yakunlangan. Qoldiqni o‘zgartirish uchun yangi amal kerak.")
            if target == "fulfilled":
                lines = self.db.execute(
                    "SELECT product_id, quantity FROM shop_hold_items WHERE hold_id=?", (hold_id,)
                ).fetchall()
                if lines and expiry <= int(time.time()):
                    raise StockError("Band qilish muddati tugagan. Mahsulotni qayta band qilish kerak.")
                for pid, qty in lines:
                    self.db.execute("UPDATE inventory SET quantity=quantity-? WHERE product_id=?", (qty, pid))
                    self._movement(pid, -qty, f"shop:{hold_id}")
            self.db.execute("UPDATE shop_holds SET state=? WHERE id=?", (target, hold_id))

    def last_receipt(self, register: int) -> dict | None:
        row = self.db.execute(
            "SELECT receipt FROM register_receipts WHERE register_id=? ORDER BY rowid DESC LIMIT 1", (register,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def receipt_history(self, register: int, before: int, limit: int = 25, number: str = "") -> dict:
        """number: chekdagi raqamning boshi (masalan "3F2A9C"), katta-kichik harf farqi yo'q."""
        rows = self.db.execute(
            "SELECT rowid, receipt FROM register_receipts WHERE (?=0 OR register_id=?) AND (?=0 OR rowid<?) "
            "AND request_id LIKE ? ORDER BY rowid DESC LIMIT ?",
            (register, register, before, before, number.lower() + "%", limit + 1)
        ).fetchall()
        return {"receipts": [json.loads(row[1]) for row in rows[:limit]],
                "next": rows[limit - 1][0] if len(rows) > limit else None}

    def receipt_details(self, sale_id: str) -> dict | None:
        row = self.db.execute("SELECT receipt FROM register_receipts WHERE request_id=?", (sale_id,)).fetchone()
        if not row:
            return None
        returns = [json.loads(receipt) for (receipt,) in self.db.execute(
            "SELECT receipt FROM register_returns WHERE sale_id=? ORDER BY rowid", (sale_id,)
        )]
        return {"sale": json.loads(row[0]), "returns": returns}

    def return_sale(self, register: int, sale_id: str, request_id: str, lines: list[dict],
                    payments: dict[str, int], reason: str, *, staff: dict | None = None) -> dict:
        requested = {item["id"]: item for item in lines}
        if len(requested) != len(lines):
            raise StockError("Qaytarishda bir mahsulotni faqat bir marta kiriting")
        signature = json.dumps([register, sale_id, sorted(lines, key=lambda x: x["id"]), payments, reason], sort_keys=True)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous = self.db.execute(
                "SELECT signature, receipt FROM register_returns WHERE request_id=?", (request_id,)
            ).fetchone()
            if previous:
                prior = json.loads(previous[1])
                if previous[0] != signature or (staff and (prior.get("staff") or {}).get("id") != staff["id"]):
                    raise StockError("Qaytarish raqami boshqa amal uchun ishlatilgan")
                return prior

            details = self.receipt_details(sale_id)
            if details is None:
                raise StockError("Asl sotuv cheki topilmadi")
            sale = details["sale"]
            if staff and sale["register"] != register:
                raise StockError("Bu chek boshqa kassaga tegishli")
            sold = {item["id"]: item for item in sale["items"]}
            returned, refunded, refunded_lines = Counter(), Counter(), Counter()
            for receipt in details["returns"]:
                returned.update({item["id"]: item["qty"] for item in receipt["items"]})
                refunded_lines.update({item["id"]: line_amount(item) for item in receipt["items"]})
                refunded.update(receipt["payments"])
            original_payments = sale.get("payments", {"cash": sale["total"]})
            total, products = 0, []
            for pid, line in requested.items():
                original = sold.get(pid)
                left = original["qty"] - returned[pid] if original else 0
                if not original or line["qty"] > left:
                    raise StockError("Qaytariladigan miqdor chekdagi qolgan miqdordan oshdi")
                # Chegirmali qatorda pul chegirma ayrilgan narxda qaytadi; oxirgi donada qoldiq so'm aniq yopiladi.
                net = line_amount(original)
                amount = (net - refunded_lines[pid] if line["qty"] == left
                          else net * line["qty"] // original["qty"])
                total += amount
                item = {k: v for k, v in original.items() if k != "discount"}
                products.append({**item, "qty": line["qty"], "restock": line["restock"], "amount": amount})
            if sum(payments.values()) != total:
                raise StockError("Qaytarish to‘lovlari qaytariladigan summaga teng bo‘lishi kerak")
            if any(amount > original_payments.get(method, 0) - refunded[method] for method, amount in payments.items()):
                raise StockError("Tanlangan to‘lov usulida qaytarish mumkin bo‘lgan summa yetarli emas")

            now = int(time.time())
            for item in products:
                if item["restock"]:
                    updated = self.db.execute("UPDATE inventory SET quantity=quantity+? WHERE product_id=?",
                                              (item["qty"], item["id"]))
                    if updated.rowcount != 1:
                        raise StockError("Qaytarilayotgan mahsulot omborda topilmadi")
                    self._movement(item["id"], item["qty"], f"return:{request_id}", register, item.get("cost"))
            receipt = {"id": request_id, "sale_id": sale_id, "kind": "return", "register": register,
                       "items": products, "total": total, "payments": payments, "reason": reason,
                       "created_at": now}
            if staff:
                receipt["staff"] = staff
            if sale.get("customer"):
                receipt["customer"] = sale["customer"]
            if payments.get("debt"):   # nasiyaga sotilgan tovar qaytdi: qarz kamayadi
                customer = sale["customer"]
                self.db.execute("INSERT INTO debt_entries(request_id, phone, name, amount, method, register_id, "
                                "sale_id, note, created_at) VALUES (?, ?, ?, ?, 'return', ?, ?, ?, ?)",
                                (f"return:{request_id}", customer["phone"], customer["name"], -payments["debt"],
                                 register, sale_id, "Tovar qaytarildi", now))
            self.db.execute("INSERT INTO register_returns VALUES (?, ?, ?, ?)",
                            (request_id, sale_id, signature, json.dumps(receipt)))
            return receipt

    def sell(self, register: int, request_id: str, lines: list[dict],
             payments: dict[str, int] | None = None, offline: bool = False, sold_at: int | None = None,
             discount: int = 0, customer: dict | None = None, wholesale: bool = False,
             *, staff: dict | None = None, max_discount: int = 100) -> dict:
        """Kassa sotuvi.

        wholesale=True: ulgurji chek, tovarning ulgurji narxi qabul qilinadi. Ulgurji narx "necha donadan"
        chegarasiga yetgan qatorda chek ulgurji bo'lmasa ham qabul qilinadi.

        offline=True: sotuv internet/server yo'q paytda qilingan, pul allaqachon olingan. Bunday sotuv rad
        etilmaydi: qoldiq yetmasa yoki narx o'zgargan bo'lsa ham yoziladi, farq stock_conflicts ga tushadi
        (kunlik hisobotda "qayta sanang" bo'lib chiqadi). sold_at: kassada sotilgan vaqt (oxirgi 7 kun ichida).
        discount: butun chekka chegirma (so'm), qatorlarga mutanosib bo'linadi.
        Qatorda "discount" (so'm) bo'lsa, u shu mahsulotga qo'yilgan qator chegirmasi (YesPOS'dagi kabi).
        customer: {"name", "phone"}: nasiya (payments["debt"]) uchun majburiy.
        """
        now = int(time.time())
        at = min(now, max(now - 7 * 86400, int(sold_at))) if offline and sold_at else now
        items, prices, line_discounts = Counter(), {}, Counter()
        for line in lines:
            pid, qty, price = line["id"], line["qty"], line["price"]
            if pid in prices and prices[pid] != price:
                raise StockError("Bitta mahsulot uchun ikki xil narx kiritilgan")
            items[pid] += qty
            prices[pid] = price
            line_discounts[pid] += line.get("discount", 0)
        if any(line_discounts[pid] > qty * prices[pid] for pid, qty in items.items()):
            raise StockError("Qator chegirmasi mahsulot summasidan oshmasin")
        signature = json.dumps(sorted((pid, qty, prices[pid]) for pid, qty in items.items()))
        if any(line_discounts.values()):
            signature += "|qator:" + json.dumps(sorted((pid, d) for pid, d in line_discounts.items() if d))
        if discount:
            signature += f"|chegirma:{discount}"
        gross = sum(qty * prices[pid] for pid, qty in items.items())
        after_lines = gross - sum(line_discounts.values())
        if not 0 <= discount <= after_lines:
            raise StockError("Chegirma chek summasidan oshmasin")
        expected_total = after_lines - discount
        if payments is None:
            payments = {"cash": expected_total} if expected_total else {}
        if (any(method not in PAYMENT_METHODS or type(amount) is not int or amount <= 0
                for method, amount in payments.items()) or sum(payments.values()) != expected_total):
            raise StockError("To‘lovlar yig‘indisi savat summasiga teng bo‘lishi kerak")
        if payments.get("debt") and not customer:
            raise StockError("Nasiya uchun mijoz ismi va telefonini yozing")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous = self.db.execute(
                "SELECT register_id, items, receipt FROM register_receipts WHERE request_id=?", (request_id,)
            ).fetchone()
            if previous:
                if previous[:2] != (register, signature):
                    raise StockError("Bu sotuv raqami boshqa savat uchun ishlatilgan")
                receipt = json.loads(previous[2])
                if staff and (receipt.get("staff") or {}).get("id") != staff["id"]:
                    raise StockError("Bu sotuv raqami boshqa kassirga tegishli")
                original_payments = receipt.get("payments", {"cash": receipt["total"]} if receipt["total"] else {})
                if original_payments != payments:
                    raise StockError("Bu sotuv raqami boshqa to‘lov uchun ishlatilgan")
                if receipt.get("customer") != customer:
                    raise StockError("Bu chek raqami boshqa mijoz uchun ishlatilgan")
                return receipt

            if (gross - expected_total) * 100 > gross * max_discount:
                raise StockError(f"Kassir chegirma limiti: {max_discount}%")

            products = []
            for pid, qty in items.items():
                p = self.catalog.get(pid)
                if not p or (p.price is None and not offline):
                    raise StockError("Mahsulot yoki uning sotuv narxi topilmadi")
                wholesale_row = self.db.execute("SELECT wholesale_price, wholesale_min FROM inventory "
                                                "WHERE product_id=?", (pid,)).fetchone() or (None, None)
                is_wholesale = (wholesale_row[0] is not None and prices[pid] == wholesale_row[0] != p.price
                                and (wholesale or (wholesale_row[1] and qty >= wholesale_row[1])))
                if p.price != prices[pid] and not is_wholesale:
                    if not offline:
                        raise StockError(f"{p.name} narxi o‘zgargan. Savatga qayta qo‘shing.")
                    self._conflict(pid, register, request_id, "narx", p.price, prices[pid], at)
                result = self.db.execute(
                    "UPDATE inventory SET quantity=quantity-? WHERE product_id=? "
                    "AND (SELECT quantity FROM available_inventory WHERE product_id=?) >= ?", (qty, pid, pid, qty)
                )
                if result.rowcount != 1:
                    if not offline:
                        raise StockError(f"{p.name} uchun qoldiq yetarli emas")
                    # Tovar qo'lda sotilgan: hisobdagi qoldiq noto'g'ri bo'lgan. Fizik qoldiq 0 dan pastga tushmaydi,
                    # yetmagan qismi ziddiyat sifatida yoziladi (xodim qayta sanaydi).
                    row = self.db.execute("SELECT i.quantity, a.quantity FROM inventory i JOIN available_inventory a "
                                          "USING (product_id) WHERE i.product_id=?", (pid,)).fetchone()
                    physical, available = row if row else (0, 0)
                    self.db.execute("INSERT INTO inventory(product_id, quantity) VALUES (?, 0) ON CONFLICT(product_id) "
                                    "DO UPDATE SET quantity=MAX(0, quantity-?)", (pid, qty))
                    self._conflict(pid, register, request_id, "qoldiq", available, qty, at)
                    taken = min(qty, physical)
                else:
                    taken = qty
                cost = self.db.execute("SELECT avg_cost FROM inventory WHERE product_id=?", (pid,)).fetchone()
                cost = cost[0] if cost else None
                self._movement(pid, -taken, f"sale:{request_id}", register, cost, at)
                products.append({"id": pid, "name": p.name, "qty": qty, "price": prices[pid], "cost": cost,
                                 **({"price_type": "ulgurji"} if is_wholesale else {})})
            for item in products:
                if line_discounts[item["id"]]:
                    item["discount"] = line_discounts[item["id"]]
            if discount:
                shares = spread_discount([i["qty"] * i["price"] - i.get("discount", 0) for i in products], discount)
                for item, share in zip(products, shares):
                    if share:
                        item["discount"] = item.get("discount", 0) + share

            receipt = {"id": request_id, "register": register, "items": products, "total": expected_total,
                       "payments": payments, "created_at": at}
            if staff:
                receipt["staff"] = staff
            if gross != expected_total:
                receipt.update(subtotal=gross, discount=gross - expected_total)
            if customer:
                receipt["customer"] = customer
                self.db.execute(
                    "INSERT INTO register_customers(phone, name, last_seen) VALUES (?, ?, ?) "
                    "ON CONFLICT(phone) DO UPDATE SET name=excluded.name, last_seen=excluded.last_seen "
                    "WHERE excluded.last_seen>=register_customers.last_seen",
                    (customer["phone"], customer["name"], at),
                )
            shift = self.open_shift_row(register)
            if shift:
                receipt["shift"] = shift[0]
            if offline:
                receipt["offline"] = True
            if payments.get("debt"):
                self.db.execute("INSERT INTO debt_entries(request_id, phone, name, amount, method, register_id, "
                                "sale_id, note, created_at) VALUES (?, ?, ?, ?, 'sale', ?, ?, '', ?)",
                                (f"sale:{request_id}", customer["phone"], customer["name"], payments["debt"],
                                 register, request_id, at))
            self.db.execute("INSERT INTO register_receipts VALUES (?, ?, ?, ?)",
                            (request_id, register, signature, json.dumps(receipt)))
            return receipt

    # ---------- Smena (X/Z hisobot) va inkassatsiya ----------
    def open_shift_row(self, register: int):
        return self.db.execute("SELECT id, opened_at, opening_cash, request_id FROM register_shifts "
                               "WHERE register_id=? AND closed_at IS NULL", (register,)).fetchone()

    def _shift_report(self, register: int, shift_id: int, opened_at: int, opening_cash: int, stop: int) -> dict:
        from .pos_reports import shift_totals
        deleted = self.db.execute("SELECT COUNT(*), COALESCE(SUM(total), 0) FROM deleted_checks WHERE shift_id=?",
                                  (shift_id,)).fetchone()
        opened_by = self.db.execute("SELECT opened_by FROM register_shifts WHERE id=?", (shift_id,)).fetchone()
        return {"shift": shift_id, "register": register, "register_name": self.register_name(register),
                "opened_at": opened_at, "opening_cash": opening_cash,
                **({"opened_by": json.loads(opened_by[0])} if opened_by and opened_by[0] else {}),
                "deleted": {"count": deleted[0], "total": deleted[1]},
                **shift_totals(self.db, register, shift_id, opened_at, stop, opening_cash)}

    def current_shift(self, register: int) -> dict | None:
        row = self.open_shift_row(register)
        if not row:
            return None
        shift_id, opened_at, opening_cash, _ = row
        return self._shift_report(register, shift_id, opened_at, opening_cash, int(time.time()) + 1)

    def open_shift(self, register: int, request_id: str, opening_cash: int, *, staff: dict | None = None) -> dict:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.open_shift_row(register)
            if row:
                if row[3] == request_id:
                    return self.current_shift(register)
                raise StockError("Bu kassada smena allaqachon ochiq")
            if self.db.execute("SELECT 1 FROM register_shifts WHERE request_id=?", (request_id,)).fetchone():
                raise StockError("Bu smena raqami allaqachon ishlatilgan")
            self.db.execute("INSERT INTO register_shifts(register_id, request_id, opened_at, opening_cash, opened_by) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (register, request_id, int(time.time()), opening_cash, json.dumps(staff) if staff else None))
        return self.current_shift(register)

    def close_shift(self, register: int, shift_id: int, counted_cash: int | None, *, staff: dict | None = None) -> dict:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT opened_at, opening_cash, closed_at, report FROM register_shifts "
                                  "WHERE id=? AND register_id=?", (shift_id, register)).fetchone()
            if not row:
                raise StockError("Smena topilmadi")
            opened_at, opening_cash, closed_at, stored = row
            if closed_at is not None:
                return json.loads(stored)   # qayta yuborilgan yopish so'rovi: o'sha Z hisobot
            now = int(time.time())
            report = self._shift_report(register, shift_id, opened_at, opening_cash, now + 1)
            report.update(closed_at=now, counted_cash=counted_cash,
                          difference=None if counted_cash is None else counted_cash - report["expected_cash"])
            if staff:
                report["closed_by"] = staff
            self.db.execute("UPDATE register_shifts SET closed_at=?, counted_cash=?, report=? WHERE id=?",
                            (now, counted_cash, json.dumps(report), shift_id))
            return report

    def log_deleted(self, register: int, request_id: str, kind: str, items: list[dict], *, staff: dict | None = None) -> dict:
        """Savatdan o'chirilgan qator yoki butun chekni jurnalga yozadi (takror yuborilsa bir marta)."""
        total = sum(i["qty"] * i["price"] for i in items)
        shift = self.open_shift_row(register)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO deleted_checks "
                            "(request_id, register_id, shift_id, kind, items, total, created_at, staff) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (request_id, register, shift[0] if shift else None, kind, json.dumps(items),
                             total, int(time.time()), json.dumps(staff) if staff else None))
        return {"ok": True, "total": total}

    def deleted_history(self, register: int, before: int = 0, limit: int = 30) -> dict:
        rows = self.db.execute(
            "SELECT rowid, register_id, shift_id, kind, items, total, created_at, staff FROM deleted_checks "
            "WHERE (?=0 OR register_id=?) AND (?=0 OR rowid<?) ORDER BY rowid DESC LIMIT ?",
            (register, register, before, before, limit + 1)).fetchall()
        return {"deleted": [{"register": r, "register_name": self.register_name(r), "shift": sh, "kind": k,
                             "items": json.loads(it), "total": t, "created_at": at,
                             **({"staff": json.loads(staff)} if staff else {})}
                            for _, r, sh, k, it, t, at, staff in rows[:limit]],
                "next": rows[limit - 1][0] if len(rows) > limit else None}

    def shift_history(self, register: int, before: int = 0, limit: int = 20) -> dict:
        rows = self.db.execute(
            "SELECT id, report FROM register_shifts WHERE closed_at IS NOT NULL AND (?=0 OR register_id=?) "
            "AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?", (register, register, before, before, limit + 1)).fetchall()
        return {"shifts": [json.loads(r) for _, r in rows[:limit]],
                "next": rows[limit - 1][0] if len(rows) > limit else None}

    def cash_operation(self, register: int, request_id: str, kind: str, amount: int, note: str) -> dict:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute("SELECT register_id, kind, amount, note FROM cash_operations WHERE request_id=?",
                                  (request_id,)).fetchone()
            if old:
                if old != (register, kind, amount, note):
                    raise StockError("Bu amal raqami boshqa amal uchun ishlatilgan")
            else:
                shift = self.open_shift_row(register)
                if not shift:
                    raise StockError("Avval smenani oching")
                if kind == "out":
                    current = self.current_shift(register)
                    if amount > current["expected_cash"]:
                        raise StockError("Kassada buncha naqd pul yo‘q (hisob bo‘yicha "
                                         f"{current['expected_cash']} so‘m)")
                self.db.execute("INSERT INTO cash_operations VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (request_id, register, shift[0], kind, amount, note, int(time.time())))
        return self.current_shift(register)

    # ---------- Nasiya ----------
    def find_customers(self, query: str, digits: str) -> list[dict]:
        rows = self.db.execute(
            """
            WITH contacts AS (
                SELECT phone, name, last_seen, 1 AS priority FROM register_customers
                UNION ALL
                SELECT d.phone, d.name, d.created_at, 0
                FROM debt_entries d
                WHERE d.rowid=(SELECT n.rowid FROM debt_entries n WHERE n.phone=d.phone
                              ORDER BY n.created_at DESC, n.rowid DESC LIMIT 1)
            ), latest AS (
                SELECT phone, name, last_seen,
                       ROW_NUMBER() OVER (PARTITION BY phone ORDER BY last_seen DESC, priority DESC) AS rank
                FROM contacts
            )
            SELECT phone, name FROM latest
            WHERE rank=1 AND (?='' OR instr(lower(name), lower(?))>0 OR (?<>'' AND instr(phone, ?)>0))
            ORDER BY last_seen DESC, phone LIMIT 20
            """,
            (query, query, digits, digits),
        ).fetchall()
        return [{"phone": phone, "name": name} for phone, name in rows]

    def debts(self, query: str = "") -> list[dict]:
        like = "%" + query.lower() + "%"
        rows = self.db.execute(
            "SELECT phone, (SELECT name FROM debt_entries n WHERE n.phone=d.phone ORDER BY created_at DESC, rowid DESC "
            "LIMIT 1), SUM(amount), MAX(created_at) FROM debt_entries d GROUP BY phone "
            "HAVING SUM(amount) <> 0 AND (?='%%' OR phone LIKE ? OR LOWER(MAX(name)) LIKE ?) ORDER BY SUM(amount) DESC",
            (like, like, like)).fetchall()
        return [{"phone": p, "name": n, "balance": b, "updated_at": t} for p, n, b, t in rows]

    def debt_balance(self, phone: str) -> int:
        return self.db.execute("SELECT COALESCE(SUM(amount), 0) FROM debt_entries WHERE phone=?", (phone,)).fetchone()[0]

    def debt_history(self, phone: str) -> dict:
        rows = self.db.execute("SELECT name, amount, method, register_id, sale_id, note, created_at FROM debt_entries "
                               "WHERE phone=? ORDER BY created_at DESC, rowid DESC LIMIT 100", (phone,)).fetchall()
        return {"phone": phone, "balance": self.debt_balance(phone),
                "entries": [{"name": n, "amount": a, "method": m, "register": r, "sale_id": s, "note": note,
                             "created_at": t} for n, a, m, r, s, note, t in rows]}

    def pay_debt(self, register: int, request_id: str, phone: str, amount: int, method: str, note: str = "") -> dict:
        if method not in DEBT_PAY_METHODS:
            raise StockError("Nasiya to‘lovi usuli noto‘g‘ri")
        key = f"pay:{request_id}"
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute("SELECT phone, amount, method FROM debt_entries WHERE request_id=?", (key,)).fetchone()
            if old:
                if old != (phone, -amount, method):
                    raise StockError("Bu to‘lov raqami boshqa amal uchun ishlatilgan")
            else:
                balance = self.debt_balance(phone)
                if balance <= 0:
                    raise StockError("Bu mijozda nasiya yo‘q")
                if amount > balance:
                    raise StockError(f"To‘lov qarzdan ({balance} so‘m) oshmasin")
                name = self.db.execute("SELECT name FROM debt_entries WHERE phone=? ORDER BY created_at DESC, rowid DESC "
                                       "LIMIT 1", (phone,)).fetchone()[0]
                self.db.execute("INSERT INTO debt_entries(request_id, phone, name, amount, method, register_id, note, "
                                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (key, phone, name, -amount, method, register, note, int(time.time())))
        return self.debt_history(phone)
