"""Ta'minotchilar (YesPOS: "Ta'minotchilar", "Ta'minotchiga to'lov", "Tovarni ta'minotchiga qaytarish").

Hisob-kitob daftari: har yozuv `amount` bilan, musbat = biz ta'minotchiga qarzdormiz (kirim),
manfiy = qarz kamaydi (to'lov yoki tovar qaytarish). Balans = yozuvlar yig'indisi.
Kirim hujjatidagi har tovar omborga qo'shiladi va o'rtacha tannarx yangilanadi.
"""
from __future__ import annotations

import json
import time

from .inventory import Inventory, StockError, warehouse_write

SUPPLIER_PAY_METHODS = frozenset({"cash", "card", "transfer"})   # transfer: bank o'tkazmasi

SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS supplier_entries (
    request_id TEXT PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
    kind TEXT NOT NULL CHECK (kind IN ('receive', 'payment', 'return')),
    amount INTEGER NOT NULL,
    items TEXT NOT NULL DEFAULT '[]',
    method TEXT,
    register_id INTEGER,
    note TEXT NOT NULL DEFAULT '',
    signature TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS supplier_entries_supplier ON supplier_entries(supplier_id, created_at);
"""


class Suppliers:
    def __init__(self, inventory: Inventory):
        self.stock = inventory
        self.db = inventory.db
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ---------- Ro'yxat ----------
    def _require(self, supplier: int) -> tuple[int, str]:
        row = self.db.execute("SELECT id, name FROM suppliers WHERE id=?", (supplier,)).fetchone()
        if not row:
            raise StockError("Ta'minotchi topilmadi")
        return row

    def balance(self, supplier: int) -> int:
        return self.db.execute("SELECT COALESCE(SUM(amount), 0) FROM supplier_entries WHERE supplier_id=?",
                               (supplier,)).fetchone()[0]

    def list(self, include_inactive: bool = False) -> list[dict]:
        rows = self.db.execute(
            "SELECT s.id, s.name, s.phone, s.note, s.active, COALESCE(SUM(e.amount), 0), MAX(e.created_at) "
            "FROM suppliers s LEFT JOIN supplier_entries e ON e.supplier_id=s.id "
            + ("" if include_inactive else "WHERE s.active=1 ") + "GROUP BY s.id ORDER BY s.name COLLATE NOCASE"
        ).fetchall()
        return [{"id": i, "name": n, "phone": p, "note": note, "active": bool(a), "balance": b, "updated_at": t}
                for i, n, p, note, a, b, t in rows]

    def save(self, supplier: int | None, name: str, phone: str = "", note: str = "",
             active: bool | None = None) -> dict:
        with self.db:
            if self.db.execute("SELECT 1 FROM suppliers WHERE LOWER(name)=LOWER(?) AND id<>?",
                               (name, supplier or 0)).fetchone():
                raise StockError("Bu nomdagi ta'minotchi bor")
            if supplier is None:
                supplier = self.db.execute("INSERT INTO suppliers(name, phone, note, created_at) VALUES (?, ?, ?, ?)",
                                           (name, phone, note, int(time.time()))).lastrowid
            else:
                self._require(supplier)
                self.db.execute("UPDATE suppliers SET name=?, phone=?, note=? WHERE id=?",
                                (name, phone, note, supplier))
                if active is not None:
                    self.db.execute("UPDATE suppliers SET active=? WHERE id=?", (int(active), supplier))
        return next(s for s in self.list(True) if s["id"] == supplier)

    def history(self, supplier: int, limit: int = 100) -> dict:
        sid, name = self._require(supplier)
        rows = self.db.execute(
            "SELECT request_id, kind, amount, items, method, register_id, note, created_at FROM supplier_entries "
            "WHERE supplier_id=? ORDER BY created_at DESC, rowid DESC LIMIT ?", (sid, limit)).fetchall()
        return {"supplier": next(s for s in self.list(True) if s["id"] == sid), "balance": self.balance(sid),
                "entries": [{"id": r, "kind": k, "amount": a, "items": json.loads(it), "method": m, "register": reg,
                             "note": note, "created_at": t} for r, k, a, it, m, reg, note, t in rows]}

    # ---------- Amallar ----------
    def _existing(self, request_id: str, signature: str) -> bool:
        old = self.db.execute("SELECT signature FROM supplier_entries WHERE request_id=?", (request_id,)).fetchone()
        if old and old[0] != signature:
            raise StockError("Bu amal raqami boshqa amal uchun ishlatilgan")
        return bool(old)

    def _cash_out(self, register: int | None, request_id: str, amount: int, note: str) -> None:
        """Naqd to'lov kassadan chiqqan pul sifatida smenaga yoziladi (Z hisobotda ko'rinadi)."""
        if register is None:
            raise StockError("Naqd to'lov uchun kassani tanlang")
        shift = self.stock.open_shift_row(register)
        if not shift:
            raise StockError("Naqd to'lash uchun avval smenani oching (yoki boshqa to'lov usulini tanlang)")
        current = self.stock.current_shift(register)
        if amount > current["expected_cash"]:
            raise StockError(f"Kassada buncha naqd pul yo‘q (hisob bo‘yicha {current['expected_cash']} so‘m)")
        self.db.execute("INSERT INTO cash_operations VALUES (?, ?, ?, 'out', ?, ?, ?)",
                        (f"supplier:{request_id}", register, shift[0], amount, note, int(time.time())))

    def _entry(self, request_id, supplier, kind, amount, items, method, register, note, signature) -> None:
        self.db.execute("INSERT INTO supplier_entries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (request_id, supplier, kind, amount, json.dumps(items, ensure_ascii=False), method,
                         register, note, signature, int(time.time())))

    def receive(self, supplier: int, request_id: str, register: int | None, lines: list[dict],
                paid: int = 0, method: str | None = None, note: str = "") -> dict:
        """Kirim hujjati: lines = [{id, qty, cost}] (cost: bir dona kelish narxi). paid: shu zahoti to'langani."""
        if not 1 <= len(lines) <= 200:
            raise StockError("Kirimda 1 dan 200 tagacha tovar bo'lsin")
        if len({line["id"] for line in lines}) != len(lines):
            raise StockError("Bir tovar kirimda ikki marta yozilgan")
        if paid and method not in SUPPLIER_PAY_METHODS:
            raise StockError("To'lov usulini tanlang")
        total = sum(line["qty"] * line["cost"] for line in lines)
        if paid > total:
            raise StockError("To'langan summa kirim summasidan oshmasin")
        signature = json.dumps([supplier, sorted((l["id"], l["qty"], l["cost"]) for l in lines), paid, method])
        sid, name = self._require(supplier)
        with warehouse_write(self.db):
            if self._existing(request_id, signature):
                return self.history(sid)
            items = []
            for line in lines:
                product = self.stock.catalog.get(line["id"])
                if not product:
                    raise StockError(f"Mahsulot topilmadi (№{line['id']})")
                self.db.execute("INSERT INTO inventory(product_id, quantity) VALUES (?, ?) "
                                "ON CONFLICT(product_id) DO UPDATE SET quantity=quantity+excluded.quantity",
                                (product.id, line["qty"]))
                self.stock._add_cost(product.id, line["qty"], line["cost"], f"supply:{request_id}")
                price = line.get("price")
                if price is not None and price != product.price:
                    # Kirimda yozilgan sotuv narxi (YesPOS: Tannarx + Marja % → Narxi) katalogga o'tadi;
                    # o'zgarish catalog_price_changes jurnaliga trigger orqali tushadi.
                    self.db.execute("UPDATE products SET price=?, updated_at=? WHERE id=?",
                                    (price, time.time(), product.id))
                self.stock._movement(product.id, line["qty"], f"supply:{request_id}:{product.id}", register, line["cost"])
                self.stock.add_lot(product.id, line["qty"], line.get("expires"), f"supply:{request_id}:{product.id}")
                items.append({"id": product.id, "name": product.name, "qty": line["qty"], "cost": line["cost"],
                              **({"price": line["price"]} if line.get("price") is not None else {}),
                              **({"expires": line["expires"]} if line.get("expires") else {})})
            self._entry(request_id, sid, "receive", total, items, None, register, note, signature)
            if paid:
                if method == "cash":
                    self._cash_out(register, request_id, paid, f"Ta'minotchi: {name}")
                self._entry(request_id + ":pay", sid, "payment", -paid, [], method, register,
                            "Kirim paytida to'landi", signature)
        return self.history(sid)

    def pay(self, supplier: int, request_id: str, register: int | None, amount: int, method: str,
            note: str = "") -> dict:
        if method not in SUPPLIER_PAY_METHODS:
            raise StockError("To'lov usuli noto'g'ri")
        signature = json.dumps([supplier, amount, method])
        sid, name = self._require(supplier)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self._existing(request_id, signature):
                return self.history(sid)
            balance = self.balance(sid)
            if amount > balance:
                raise StockError(f"To'lov qarzdan oshmasin (qarz: {max(balance, 0)} so'm)")
            if method == "cash":
                self._cash_out(register, request_id, amount, f"Ta'minotchi: {name}")
            self._entry(request_id, sid, "payment", -amount, [], method, register, note, signature)
        return self.history(sid)

    def return_goods(self, supplier: int, request_id: str, register: int | None, lines: list[dict],
                     note: str = "") -> dict:
        """Tovarni ta'minotchiga qaytarish: ombordan chiqadi, qarz qaytarilgan tannarxga kamayadi."""
        if not 1 <= len(lines) <= 200:
            raise StockError("Qaytariladigan tovarni tanlang")
        if len({line["id"] for line in lines}) != len(lines):
            raise StockError("Bir tovar ikki marta yozilgan")
        signature = json.dumps([supplier, sorted((l["id"], l["qty"], l["cost"]) for l in lines)])
        sid, _ = self._require(supplier)
        with warehouse_write(self.db):
            if self._existing(request_id, signature):
                return self.history(sid)
            available = self.stock.quantities()
            items = []
            for line in lines:
                product = self.stock.catalog.get(line["id"])
                if not product:
                    raise StockError(f"Mahsulot topilmadi (№{line['id']})")
                if line["qty"] > available.get(product.id, 0):
                    raise StockError(f"«{product.name}» dan omborda {max(available.get(product.id, 0), 0)} dona bor")
                self.db.execute("UPDATE inventory SET quantity=quantity-? WHERE product_id=?", (line["qty"], product.id))
                self.stock._movement(product.id, -line["qty"], f"supreturn:{request_id}:{product.id}", register,
                                     line["cost"])
                items.append({"id": product.id, "name": product.name, "qty": line["qty"], "cost": line["cost"]})
            total = sum(i["qty"] * i["cost"] for i in items)
            self._entry(request_id, sid, "return", -total, items, None, register, note, signature)
        return self.history(sid)
