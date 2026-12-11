"""Kassalar, tannarx/foyda, oflayn sotuv, kunlik hisobot va kommentariya qoldig'i.
Ishga tushirish: python -m unittest bot.kassa_test"""
import asyncio
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from aiohttp.test_utils import TestClient, TestServer

from .inventory import Inventory, StockError
from .pos import create_app
from .pos_reports import SHOP_TIMEZONE
from .store import Store

MASTER = "bosh-parol-1234567890"


class KassaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "agent.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_eski_ikki_kassali_baza_kochadi(self):
        db = sqlite3.connect(self.path)   # local-pos'dagi eski tuzilish: faqat 1 va 2-kassa
        db.executescript("""
            CREATE TABLE register_receipts (request_id TEXT PRIMARY KEY,
                register_id INTEGER NOT NULL CHECK (register_id IN (1, 2)), items TEXT NOT NULL, receipt TEXT NOT NULL);
            CREATE TABLE inventory_counts (request_id TEXT PRIMARY KEY, product_id INTEGER NOT NULL,
                register_id INTEGER NOT NULL CHECK (register_id IN (1, 2)), expected_revision INTEGER NOT NULL,
                previous_quantity INTEGER NOT NULL, actual_quantity INTEGER NOT NULL, reason TEXT NOT NULL);
            INSERT INTO register_receipts VALUES ('a', 2, '[]', '{"id":"a","register":2,"items":[],"total":0}');
        """)
        db.commit(); db.close()
        store = Store(self.path)
        inv = Inventory(store.catalog)
        self.assertEqual(store.db.execute("SELECT register_id FROM register_receipts").fetchone(), (2,))
        r3 = inv.add_register("Kassa 3", "parol123")
        self.assertEqual(r3["id"], 3)
        p = store.catalog.create("Archa 1.5 m", 300000, "", "")
        store.catalog.set_qoldiq(p.id, 5)
        receipt = inv.sell(3, uuid4().hex, [{"id": p.id, "qty": 1, "price": 300000}])   # 3-kassa ishlaydi
        self.assertEqual(receipt["register"], 3)
        store.db.close()

    def test_tannarx_va_foyda(self):
        store = Store(self.path)
        inv = Inventory(store.catalog)
        pid = inv.add_product("Archa 1.8 m", 400000, 2, 0, "", b"x", cost=250000)["id"]
        inv.receive(pid, 2, uuid4().hex, cost=310000)              # (2×250000 + 2×310000) / 4 = 280000
        self.assertEqual(inv.product(store.catalog.get(pid))["avg_cost"], 280000)
        inv.receive(pid, 1, uuid4().hex)                            # narxsiz kirim: tannarx o'zgarmaydi
        self.assertEqual(inv.product(store.catalog.get(pid))["avg_cost"], 280000)
        sale = inv.sell(1, uuid4().hex, [{"id": pid, "qty": 2, "price": 400000}])
        self.assertEqual(sale["items"][0]["cost"], 280000)
        from .pos_reports import register_report
        today = datetime.now(SHOP_TIMEZONE).date()
        rep = register_report(store.db, today, today, 0)
        self.assertEqual(rep["totals"]["profit"], 2 * 120000)
        inv.return_sale(1, sale["id"], uuid4().hex, [{"id": pid, "qty": 1, "restock": True}], {"cash": 400000}, "")
        rep = register_report(store.db, today, today, 0)
        self.assertEqual(rep["totals"]["profit"], 120000)
        self.assertEqual(rep["totals"]["net"], 400000)
        store.db.close()

    def test_oflayn_sotuv_rad_etilmaydi(self):
        store = Store(self.path)
        inv = Inventory(store.catalog)
        pid = inv.add_product("Archa 1.2 m", 200000, 1, 0, "", b"x")["id"]
        inv.sell(1, uuid4().hex, [{"id": pid, "qty": 1, "price": 200000}])
        with self.assertRaises(StockError):                          # onlayn: qoldiq yo'q -> rad
            inv.sell(2, uuid4().hex, [{"id": pid, "qty": 1, "price": 200000}])
        sold_at = int(time.time()) - 3600
        rid = uuid4().hex
        r = inv.sell(2, rid, [{"id": pid, "qty": 1, "price": 190000}], offline=True, sold_at=sold_at)
        self.assertEqual(r["created_at"], sold_at)                  # haqiqiy sotilgan vaqt
        self.assertTrue(r["offline"])
        kinds = sorted(c["kind"] for c in inv.conflicts())
        self.assertEqual(kinds, ["narx", "qoldiq"])
        self.assertEqual(store.catalog.get(pid).qoldiq, 0)          # manfiy bo'lmaydi
        # qayta yuborilsa ikki marta yozilmaydi
        self.assertEqual(inv.sell(2, rid, [{"id": pid, "qty": 1, "price": 190000}], offline=True)["id"], rid)
        self.assertEqual(len(inv.conflicts()), 2)
        store.db.close()

    def test_kassa_paroli_http(self):
        async def run():
            store = Store(self.path)
            inv = Inventory(store.catalog)
            inv.update_register(1, password="kassir1pw")
            inv.update_register(2, password="kassir2pw")
            store.db.close()
            async with TestClient(TestServer(create_app(self.path, MASTER))) as pos:
                regs = await (await pos.get("/registers")).json()
                self.assertEqual([r["name"] for r in regs["registers"]], ["Kassa 1", "Kassa 2"])
                k1 = {"Authorization": "Bearer kassir1pw", "X-Register": "1"}
                self.assertEqual((await pos.get("/api/products", headers=k1)).status, 200)
                bad = {"Authorization": "Bearer kassir1pw", "X-Register": "2"}
                self.assertEqual((await pos.get("/api/products", headers=bad)).status, 401)
                # kassir boshqa kassa nomidan sota olmaydi
                sale = {"register": 2, "request_id": uuid4().hex, "items": [{"id": 1, "qty": 1, "price": 1}]}
                self.assertEqual((await pos.post("/api/sale", headers=k1, json=sale)).status, 403)
                # kassir kassa qo'sha olmaydi, admin qo'sha oladi
                self.assertEqual((await pos.post("/api/registers", headers=k1, json={"name": "Kassa 3"})).status, 403)
                admin = {"Authorization": f"Bearer {MASTER}", "X-Register": "1"}
                added = await pos.post("/api/registers", headers=admin, json={"name": "Kassa 3", "password": "kassir3pw"})
                self.assertEqual(added.status, 201)
                k3 = {"Authorization": "Bearer kassir3pw", "X-Register": "3"}
                self.assertEqual((await pos.get("/api/products", headers=k3)).status, 200)
                self.assertEqual((await pos.post("/api/registers/3", headers=admin, json={"active": False})).status, 200)
                self.assertEqual((await pos.get("/api/products", headers=k3)).status, 401)
                self.assertEqual((await pos.get("/sw.js")).status, 200)
        asyncio.run(run())

    def test_kunlik_hisobot_fayllari(self):
        from .kunlik import collect, to_pdf, to_xlsx
        store = Store(self.path)
        inv = Inventory(store.catalog)
        pid = inv.add_product("Ёлка / Archa 1.5 m ‘yashil’", 300000, 3, 0, "", b"x", cost=200000)["id"]
        inv.sell(1, uuid4().hex, [{"id": pid, "qty": 1, "price": 300000}], {"click": 100000, "cash": 200000})
        inv.sell(2, uuid4().hex, [{"id": pid, "qty": 5, "price": 300000}], offline=True)
        data = collect(store.db, datetime.now(SHOP_TIMEZONE).date())
        self.assertEqual(data["summary"]["totals"]["sales"], 2)
        self.assertEqual(len(data["ziddiyat"]), 1)
        self.assertEqual(data["kirim"][0]["jami"], 600000)
        xlsx, pdf = to_xlsx(data), to_pdf(data)
        self.assertTrue(xlsx.startswith(b"PK"))
        self.assertTrue(pdf.startswith(b"%PDF"))
        store.db.close()

    def test_kommentariyada_qoldiq_narxsiz(self):
        from .ai import Agent
        store = Store(self.path)
        inv = Inventory(store.catalog)
        a = inv.add_product("Archa 1.5 m", 300000, 4, 0, "", b"x")["id"]
        b = inv.add_product("Archa 1.8 m", 400000, 0, 0, "", b"x")["id"]
        store.catalog.set_raqam(a, 41)
        store.catalog.set_raqam(b, 42)
        agent = Agent.__new__(Agent)
        agent.store = store
        text = agent._post_products("Yangi archalar! №041 va #42 bor, №999 yo'q")
        self.assertIn("№041 Archa 1.5 m — 4 dona qoldi", text)
        self.assertIn("№042 Archa 1.8 m — tugagan", text)
        self.assertNotIn("300", text)
        store.db.close()


if __name__ == "__main__":
    unittest.main()
