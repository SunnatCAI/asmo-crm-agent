"""Drafts and atomic posting for warehouse operations."""
from __future__ import annotations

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
            "SELECT id, register_id, supplier_id, kind, state, version, updated_at, "
            "json_extract(payload, '$.note'), json_extract(payload, '$.mode'), json_array_length(snapshot) "
            "FROM warehouse_documents "
            "WHERE (? IS NULL OR register_id=?) AND (? IS NULL OR supplier_id=?) AND (? IS NULL OR kind=?) "
            "ORDER BY updated_at DESC, rowid DESC LIMIT 100", (register, register, supplier, supplier, kind, kind),
        )
        return [dict(id=doc_id, register=r, supplier=s, kind=k, state=state, version=v,
                     updated_at=t, note=note, mode=mode, lines=lines)
                for doc_id, r, s, k, state, v, t, note, mode, lines in rows]

    def save(self, doc_id: str, register: int, supplier: int | None, kind: str,
             version: int, payload: dict) -> dict:
        with warehouse_write(self.db):
            old = self.get(doc_id)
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
                if kind == "count":
                    current = self.stock.product(product)
                    if line["revision"] != current["revision"]:
                        raise StockError(f"«{product.name}» qoldig‘i o‘zgargan. Qoldiqni yangilab qayta sanang.")
                    entry.update(before=current["physical"] or 0, cost=current["avg_cost"])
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
