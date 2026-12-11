"""Drafts and atomic posting for warehouse operations."""
from __future__ import annotations

import hashlib
import json
import time

from .inventory import Inventory, StockError, warehouse_write
from .suppliers import Suppliers, SUPPLIER_PAY_METHODS

SCHEMA = """
CREATE TABLE IF NOT EXISTS warehouse_documents (
    id TEXT PRIMARY KEY,
    register_id INTEGER NOT NULL REFERENCES registers(id),
    supplier_id INTEGER REFERENCES suppliers(id),
    kind TEXT NOT NULL CHECK (kind IN ('count', 'receive', 'return')),
    state TEXT NOT NULL CHECK (state IN ('draft', 'confirmed', 'cancelled')),
    version INTEGER NOT NULL,
    payload TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    confirmed_at INTEGER
);
CREATE INDEX IF NOT EXISTS warehouse_documents_recent ON warehouse_documents(updated_at, id);
"""


class WarehouseDocuments:
    def __init__(self, stock: Inventory, suppliers: Suppliers):
        self.stock = stock
        self.suppliers = suppliers
        self.db = stock.db
        self.db.executescript(SCHEMA)

    def get(self, doc_id: str) -> dict | None:
        row = self.db.execute(
            "SELECT register_id, supplier_id, kind, state, version, payload, snapshot, updated_at, confirmed_at "
            "FROM warehouse_documents WHERE id=?", (doc_id,),
        ).fetchone()
        if row is None:
            return None
        register, supplier, kind, state, version, body, snapshot, updated_at, confirmed_at = row
        return dict(id=doc_id, register=register, supplier=supplier, kind=kind, state=state, version=version,
                    payload=json.loads(body), items=json.loads(snapshot), updated_at=updated_at, confirmed_at=confirmed_at)

    def list(self, register: int | None, supplier: int | None, kind: str | None) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, register_id, supplier_id, kind, state, version, updated_at, confirmed_at, "
            "json_extract(payload, '$.note'), json_extract(payload, '$.mode'), json_array_length(snapshot), "
            "json_extract(payload, '$.staff.name') "
            "FROM warehouse_documents "
            "WHERE (? IS NULL OR register_id=?) AND (? IS NULL OR supplier_id=?) AND (? IS NULL OR kind=?) "
            "ORDER BY updated_at DESC, rowid DESC LIMIT 100", (register, register, supplier, supplier, kind, kind),
        )
        return [dict(id=doc_id, register=r, supplier=s, kind=k, state=state, version=v,
                     updated_at=t, confirmed_at=c, note=note, mode=mode, lines=lines, staff=staff)
                for doc_id, r, s, k, state, v, t, c, note, mode, lines, staff in rows]

    def journal(self, register: int | None, supplier: int | None, state: str | None,
                start: int | None, stop: int | None, limit: int = 500) -> dict:
        """Kirimlar jurnali (YesPOS «Tovarlarni qabul qilish»): barcha ta'minotchilar bo'yicha hujjatlar,
        har biri uchun tannarx va sotuv summasi, tepada Soni / Umumiy tannarx / Umumiy narx / Natsenka."""
        rows = self.db.execute(
            "SELECT d.id, d.register_id, r.name, d.supplier_id, s.name, d.state, d.version, d.updated_at, "
            "d.confirmed_at, d.snapshot, json_extract(d.payload, '$.note') "
            "FROM warehouse_documents d LEFT JOIN registers r ON r.id=d.register_id "
            "LEFT JOIN suppliers s ON s.id=d.supplier_id "
            "WHERE d.kind='receive' AND (? IS NULL OR d.register_id=?) AND (? IS NULL OR d.supplier_id=?) "
            "AND (? IS NULL OR d.state=?) AND (? IS NULL OR COALESCE(d.confirmed_at, d.updated_at)>=?) "
            "AND (? IS NULL OR COALESCE(d.confirmed_at, d.updated_at)<?) "
            "ORDER BY COALESCE(d.confirmed_at, d.updated_at) DESC, d.rowid DESC LIMIT ?",
            (register, register, supplier, supplier, state, state, start, start, stop, stop, limit),
        )
        documents = []
        for doc_id, reg, reg_name, sup, sup_name, st, version, updated, confirmed, snapshot, note in rows:
            items = json.loads(snapshot)
            cost = sum(i["qty"] * i["cost"] for i in items)
            price = sum(i["qty"] * (i.get("price") if i.get("price") is not None else (i.get("old_price") or 0))
                        for i in items)
            documents.append(dict(id=doc_id, register=reg, register_name=reg_name, supplier=sup,
                                  supplier_name=sup_name, state=st, version=version, updated_at=updated,
                                  confirmed_at=confirmed, note=note, lines=len(items),
                                  qty=sum(i["qty"] for i in items), cost=cost, price=price))
        counted = [d for d in documents if d["state"] != "cancelled"]
        total_cost = sum(d["cost"] for d in counted)
        total_price = sum(d["price"] for d in counted)
        return {"documents": documents, "count": len(counted), "cost": total_cost, "price": total_price,
                "markup": round((total_price - total_cost) / total_cost * 100, 2) if total_cost else None}

    def save(self, doc_id: str, register: int, supplier: int | None, kind: str,
             version: int, payload: dict) -> dict:
        with warehouse_write(self.db):
            old = self.get(doc_id)
            if old and "staff" in old["payload"]:
                # Hujjatni yaratgan xodim saqlanadi (keyin boshqa xodim davom ettirsa ham)
                payload = {**payload, "staff": old["payload"]["staff"]}
            if old:
                if (old["register"], old["supplier"], old["kind"]) != (register, supplier, kind):
                    raise StockError("Bu hujjat raqami boshqa amal uchun ishlatilgan")
                if old["version"] in (version, version + 1) and old["payload"] == payload:
                    return old
                if old["state"] != "draft" or old["version"] != version:
                    raise StockError("Hujjat o‘zgargan. Ro‘yxatdan qayta oching.")
            elif version:
                raise StockError("Ombor hujjati topilmadi")
            if supplier is not None:
                self.suppliers._require(supplier)
            lines = payload["items"]
            mode = payload.get("mode", "count")
            if old and old["payload"].get("mode", "count") != mode:
                raise StockError("Saqlangan hujjatning turini o‘zgartirib bo‘lmaydi")
            if len({line["id"] for line in lines}) != len(lines):
                raise StockError("Bitta mahsulot hujjatda ikki marta yozilgan")
            if kind == "receive" and payload["paid"]:
                if payload["method"] not in SUPPLIER_PAY_METHODS:
                    raise StockError("To‘lov usulini tanlang")
                if payload["paid"] > sum(line["cost"] * line["qty"] for line in lines):
                    raise StockError("To‘langan summa kirim summasidan oshmasin")
            snapshot = []
            for line in lines:
                product = self.stock.catalog.get(line["id"])
                if product is None:
                    raise StockError(f"Mahsulot topilmadi (№{line['id']})")
                entry = {**line, "name": product.name}
                if kind == "receive":
                    # Hujjat sahifasida «eski narx → yangi narx» va tasdiq xulosasi uchun
                    entry["old_price"] = product.price
                if kind == "count":
                    current = self.stock.product(product)
                    if line["revision"] != current["revision"]:
                        raise StockError(f"«{product.name}» qoldig‘i o‘zgargan. Qoldiqni yangilab qayta sanang.")
                    entry.update(before=current["physical"] or 0, cost=current["avg_cost"])
                    if mode == "count":
                        # Sanoq summalari hujjatdagi narx turi bo'yicha (ulgurji narx bo'lmasa chakana)
                        wholesale = payload.get("price_type") == "wholesale" and current["wholesale_price"]
                        entry["price"] = wholesale or product.price
                    if mode == "writeoff" and line["actual"] is not None and line["actual"] > (current["stock"] or 0):
                        raise StockError(f"«{product.name}» uchun ochiq qoldiq yetmaydi")
                    if mode == "revalue" and current["physical"] is None:
                        raise StockError(f"«{product.name}» uchun avval ombor qoldig‘ini kiriting")
                snapshot.append(entry)
            data = json.dumps(payload, ensure_ascii=False)
            items = json.dumps(snapshot, ensure_ascii=False)
            now = int(time.time())
            if old:
                self.db.execute("UPDATE warehouse_documents SET version=?, payload=?, snapshot=?, updated_at=? WHERE id=?",
                                (version + 1, data, items, now, doc_id))
            else:
                self.db.execute("INSERT INTO warehouse_documents VALUES (?, ?, ?, ?, 'draft', 1, ?, ?, ?, NULL)",
                                (doc_id, register, supplier, kind, data, items, now))
            return self.get(doc_id)

    def uncounted(self, request_id: str, register: int, doc_ids: list[str]) -> list[dict]:
        """YesPOS «Sanalmagan tovarlar»: tanlangan tasdiqlangan sanoqlarga kirmagan, lekin hisobda qoldig'i
        bor mahsulotlardan yangi sanoq qoralamasi (Fakt = 0). Buyurtmaga band tovar qatori bo'sh qoldiriladi.
        Mahsulot 1000 tadan ko'p bo'lsa bir nechta hujjat yaratiladi. Takroriy so'rov o'sha hujjatlarni qaytaradi."""
        def chunk_id(index: int) -> str:
            return hashlib.sha256(f"uncounted:{request_id}:{index}".encode()).hexdigest()[:32]
        with warehouse_write(self.db):
            existing = []
            while (doc := self.get(chunk_id(len(existing)))) is not None:
                existing.append(doc)
            if existing:
                return existing
            self.stock.require_register(register)
            counted: set[int] = set()
            numbers = []
            for doc_id in dict.fromkeys(doc_ids):
                doc = self.get(doc_id)
                if not doc or doc["kind"] != "count" or doc["payload"].get("mode", "count") != "count":
                    raise StockError("Faqat «Sanoq» hujjatlarini tanlang")
                if doc["state"] != "confirmed":
                    raise StockError("Faqat tasdiqlangan sanoq hujjatlarini tanlang")
                counted.update(line["id"] for line in doc["items"] if line.get("actual") is not None)
                numbers.append("№" + doc_id[:8].upper())
            if not numbers:
                raise StockError("Kamida bitta sanoq hujjatini tanlang")
            lines = []
            for product in self.stock.catalog.all():
                if product.id in counted:
                    continue
                current = self.stock.product(product)
                if not current["physical"]:
                    continue
                lines.append({"id": product.id, "revision": current["revision"],
                              "actual": None if current["reserved"] else 0})
            if not lines:
                raise StockError("Sanalmagan, qoldig‘i bor mahsulot topilmadi")
            parts = [lines[i:i + 1000] for i in range(0, len(lines), 1000)]
            note = ("Sanalmagan tovarlar (" + ", ".join(numbers) + ")")[:200]
            created = []
            for index, part in enumerate(parts):
                suffix = f" · {index + 1}/{len(parts)}" if len(parts) > 1 else ""
                created.append(self.save(chunk_id(index), register, None, "count", 0,
                                         {"note": note[:200 - len(suffix)] + suffix, "items": part}))
            return created

    def finalize(self, doc_id: str, version: int, action: str) -> dict:
        state = "confirmed" if action == "confirm" else "cancelled"
        with warehouse_write(self.db):
            doc = self.get(doc_id)
            if not doc:
                raise StockError("Ombor hujjati topilmadi")
            if doc["version"] != version or doc["state"] not in ("draft", state):
                raise StockError("Hujjat holati o‘zgargan. Ro‘yxatdan qayta oching.")
            if doc["state"] == state:
                return doc
            now = int(time.time())
            if action == "confirm":
                self._post(doc)
            self.db.execute("UPDATE warehouse_documents SET state=?, updated_at=?, confirmed_at=? WHERE id=?",
                            (state, now, now if action == "confirm" else None, doc_id))
            return self.get(doc_id)

    def _post(self, doc: dict) -> None:
        register, supplier, kind, payload = doc["register"], doc["supplier"], doc["kind"], doc["payload"]
        self.stock.require_register(register)
        ref = f"doc:{doc['id']}"
        if kind == "receive":
            self.suppliers.receive(supplier, ref, register, payload["items"], payload["paid"],
                                   payload["method"], payload["note"])
        elif kind == "return":
            self.suppliers.return_goods(supplier, ref, register, payload["items"], payload["note"])
        else:
            mode = payload.get("mode", "count")
            counted = [line for line in doc["items"] if line["actual"] is not None]
            if not counted:
                raise StockError("Tasdiqlash uchun kamida bitta qatorni to‘ldiring")
            for line in counted:
                pid, actual = line["id"], line["actual"]
                if mode == "revalue":
                    product = self.stock.catalog.get(pid)
                    current = self.stock.product(product) if product else None
                    if not current or current["revision"] != line["revision"] or current["avg_cost"] != line["cost"]:
                        raise StockError(f"«{line['name']}» qoldig‘i yoki tannarxi o‘zgargan. Hujjatni yangilang.")
                    self.db.execute("UPDATE inventory SET avg_cost=? WHERE product_id=?", (actual, pid))
                    self.stock._movement(pid, 0, f"revalue:{ref}:{pid}", register, actual)
                else:
                    target = line["before"] - actual if mode == "writeoff" else actual
                    self.stock.stock_count(pid, register, f"{ref}:{pid}", line["revision"], target,
                                           payload["note"], movement=mode)
