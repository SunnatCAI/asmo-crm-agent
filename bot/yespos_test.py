"""YesPOS admin panelidan olingan bo'limlar: ta'minotchilar va boshqalar.
Ishga tushirish: python -m unittest bot.yespos_test"""
import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from aiohttp.test_utils import TestClient, TestServer

from .inventory import Inventory, StockError
from .pos import create_app
from .store import Store
from .suppliers import Suppliers
from .pos_reports import SHOP_TIMEZONE, day_bounds
from .tahlil import stock_on

MASTER = "bosh-parol-1234567890"


class YesposTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "agent.db"
        self.store = Store(self.path)
        self.inv = Inventory(self.store.catalog)

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def product(self, name="Archa", price=100000, qty=10, cost=60000):
        return self.inv.add_product(name, price, qty, 0, "", b"x", cost=cost)["id"]

    def stock_of(self, pid):
        return self.inv.product(self.store.catalog.get(pid))

    def test_product_history_price_and_document(self):
        """YesPOS «Tovar tarixi»: har harakatda hujjat raqami va o'sha paytdagi sotuv narxi."""
        pid = self.product("Pepsi", price=5000, qty=10, cost=4000)
        sale_id = uuid4().hex
        self.inv.sell(1, sale_id, [{"id": pid, "qty": 2, "price": 5000}], {"cash": 10000})
        self.store.db.execute("UPDATE inventory_movements SET created_at=created_at-10 WHERE product_id=?", (pid,))
        self.store.db.execute("UPDATE products SET price=6000 WHERE id=?", (pid,))
        self.store.db.commit()
        sale, initial = self.inv.movement_history(pid)
        self.assertEqual((sale["type"], sale["ref"], sale["price"], sale["before"], sale["actual"], sale["delta"]),
                         ("sale", sale_id, 5000, 10, 8, -2))
        self.assertEqual((initial["type"], initial["ref"], initial["price"]), ("initial", None, 5000))
        self.inv.receive(pid, 5, "kirim-1", 1, 4500)
        self.assertEqual(self.inv.movement_history(pid)[0]["price"], 6000)

    def test_uncounted_products_document(self):
        """YesPOS «Sanalmagan tovarlar»: tasdiqlangan sanoqlarga kirmagan, qoldig'i bor tovarlar Fakt = 0 bilan."""
        a, b, c = self.product("A", qty=10), self.product("B", qty=7), self.product("C", qty=4, cost=2500)
        empty = self.product("D", qty=0)

        async def scenario():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as client:
                headers = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}
                async def post(path, body, expected=200):
                    response = await client.post("/api/warehouse-docs" + path, headers=headers, json=body)
                    data = await response.json()
                    self.assertEqual(response.status, expected, data)
                    return data

                async def count(rows, confirm=True, mode=None):
                    body = {"id": uuid4().hex, "register": 1, "kind": "count", "note": "Bölim",
                            "items": [{"id": pid, "actual": actual, "revision": self.stock_of(pid)["revision"]}
                                      for pid, actual in rows]}
                    if mode:
                        body["mode"] = mode
                    doc = await post("", body)
                    if confirm:
                        doc = await post("/" + doc["id"] + "/confirm", {"version": doc["version"]})
                    return doc

                fruits = await count([(a, 9)])
                drinks = await count([(b, 7), (c, None)])
                draft = await count([(c, 1)], confirm=False)
                writeoff = await count([(b, 1)], mode="writeoff")
                await post("/uncounted", {"id": uuid4().hex, "register": 1, "docs": [fruits["id"], draft["id"]]}, 409)
                await post("/uncounted", {"id": uuid4().hex, "register": 1, "docs": [writeoff["id"]]}, 409)
                await post("/uncounted", {"id": uuid4().hex, "register": 1, "docs": []}, 400)

                request = {"id": uuid4().hex, "register": 1, "docs": [fruits["id"], drinks["id"]]}
                doc, = (await post("/uncounted", request))["documents"]
                self.assertEqual(doc["state"], "draft")
                self.assertIn("Sanalmagan tovarlar", doc["payload"]["note"])
                self.assertEqual([(l["id"], l["actual"], l["before"]) for l in doc["items"]], [(c, 0, 4)])
                self.assertNotIn(empty, [l["id"] for l in doc["items"]])
                again, = (await post("/uncounted", request))["documents"]
                self.assertEqual((again["id"], again["version"]), (doc["id"], doc["version"]))

                await post("/" + doc["id"] + "/confirm", {"version": doc["version"]})
                self.assertEqual(self.stock_of(c)["physical"], 0)
                self.assertEqual((self.stock_of(a)["physical"], self.stock_of(b)["physical"]), (9, 6))
                listed = await (await client.get("/api/warehouse-docs?kind=count", headers=headers)).json()
                mine = next(d for d in listed["documents"] if d["id"] == doc["id"])
                self.assertIsNotNone(mine["confirmed_at"])
                await post("/uncounted", {"id": uuid4().hex, "register": 1, "docs": [fruits["id"], drinks["id"]]}, 409)

        asyncio.run(scenario())

    def test_count_price_type_and_staff(self):
        """YesPOS «Yangi inventarizatsiya hujjati»: narx turi summalar uchun, hujjatni yaratgan xodim saqlanadi."""
        a, b = self.product("A", price=4500, qty=53, cost=3000), self.product("B", price=5000, qty=42, cost=4000)
        self.inv.edit_product(a, "A", 4500, 0, "", wholesale=(4000, 10))

        async def scenario():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as client:
                headers = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}
                async def post(path, body, expected=200):
                    response = await client.post("/api/warehouse-docs" + path, headers=headers, json=body)
                    data = await response.json()
                    self.assertEqual(response.status, expected, data)
                    return data

                def body(price_type, **extra):
                    return {"id": uuid4().hex, "register": 1, "kind": "count", "note": "Içimliklar",
                            "price_type": price_type, **extra,
                            "items": [{"id": pid, "actual": n, "revision": self.stock_of(pid)["revision"]}
                                      for pid, n in ((a, 52), (b, 40))]}

                wholesale = await post("", body("wholesale"))
                self.assertEqual(wholesale["payload"]["price_type"], "wholesale")
                # Ulgurji narxi bor tovar ulgurji, yo'q tovar chakana narxda
                self.assertEqual([l["price"] for l in wholesale["items"]], [4000, 5000])
                self.assertEqual(wholesale["payload"]["staff"], None)
                retail = await post("", body("retail"))
                self.assertEqual([l["price"] for l in retail["items"]], [4500, 5000])
                await post("", body("boshqa"), 400)
                done = await post("/" + retail["id"] + "/confirm", {"version": retail["version"]})
                self.assertEqual([l["price"] for l in done["items"]], [4500, 5000])
                self.assertEqual(self.stock_of(a)["physical"], 52)
                listed = await (await client.get("/api/warehouse-docs?kind=count", headers=headers)).json()
                self.assertIn("staff", listed["documents"][0])

        asyncio.run(scenario())

    def test_warehouse_documents_confirm_once_and_count_rolls_back(self):
        a, b = self.product("A", qty=10, cost=5000), self.product("B", qty=7, cost=8000)
        supplier = Suppliers(self.inv).save(None, "Ombor sinovi")["id"]

        async def scenario():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as client:
                headers = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}
                async def post(path, body, expected=200):
                    response = await client.post("/api/warehouse-docs" + path, headers=headers, json=body)
                    data = await response.json()
                    self.assertEqual(response.status, expected, data)
                    return data

                receipt = {"id": uuid4().hex, "register": 1, "kind": "receive", "supplier": supplier,
                           "items": [{"id": a, "qty": 2, "cost": 5000}], "note": "Faktura"}
                draft = await post("", receipt)
                self.assertEqual((draft["state"], self.stock_of(a)["physical"]), ("draft", 10))
                self.assertEqual((await post("", receipt))["version"], 1)
                confirm = "/" + draft["id"] + "/confirm"
                for _ in range(2):
                    self.assertEqual((await post(confirm, {"version": draft["version"]}))["state"], "confirmed")
                self.assertEqual(self.stock_of(a)["physical"], 12)
                self.assertEqual(Suppliers(self.inv).balance(supplier), 10000)

                rows = [{"id": a, "actual": 0, "revision": self.stock_of(a)["revision"]},
                        {"id": b, "actual": 6, "revision": self.stock_of(b)["revision"]}]
                count = {"id": uuid4().hex, "register": 1, "kind": "count", "note": "Sanoq", "items": rows}
                saved = await post("", count)
                self.inv.receive(b, 1, uuid4().hex)
                action = "/" + count["id"] + "/confirm"
                await post(action, {"version": saved["version"]}, 409)
                self.assertEqual(self.stock_of(a)["physical"], 12)
                self.assertEqual(self.stock_of(b)["physical"], 8)
                rows[1] = {"id": b, "actual": None, "revision": self.stock_of(b)["revision"]}
                edited = await post("", {**count, "version": saved["version"]})
                await post(action, {"version": saved["version"]}, 409)
                for _ in range(2):
                    self.assertEqual((await post(action, {"version": edited["version"]}))["state"], "confirmed")
                self.assertEqual(self.stock_of(a)["physical"], 0)
                self.assertEqual(self.stock_of(b)["physical"], 8)

                returned = await post("", {**receipt, "id": uuid4().hex, "kind": "return",
                                           "items": [{"id": b, "qty": 2, "cost": 1000}]})
                cancel = "/" + returned["id"] + "/cancel"
                self.assertEqual((await post(cancel, {"version": returned["version"]}))["state"], "cancelled")
                await post("/" + returned["id"] + "/confirm", {"version": returned["version"]}, 409)
                self.assertEqual(self.stock_of(b)["physical"], 8)
                returned = await post("", {**receipt, "id": uuid4().hex, "kind": "return",
                                           "items": [{"id": b, "qty": 2, "cost": 1000}]})
                await post("/" + returned["id"] + "/confirm", {"version": returned["version"]})
                self.assertEqual(self.stock_of(b)["physical"], 6)
                self.assertEqual(Suppliers(self.inv).balance(supplier), 8000)

                response = await client.get(f"/api/products/{b}/movements?kind=supreturn", headers=headers)
                move, = (await response.json())["movements"]
                self.assertEqual((move["before"], move["actual"], move["document"]), (8, 6, returned["id"]))

                async def assign(ids):
                    return await client.post("/api/products/category", headers=headers,
                                             json={"category": "Test toifasi", "ids": ids})
                self.assertEqual((await assign([a, 999_999_999])).status, 409)
                self.assertNotEqual(self.store.catalog.get(a).kategoriya, "Test toifasi")
                self.assertEqual(await (await assign([a, b, b])).json(), {"assigned": 2})
                self.assertEqual([self.store.catalog.get(pid).kategoriya for pid in (a, b)], ["Test toifasi"] * 2)

                async def draft_mode(mode, actual):
                    return await post("", {"id": uuid4().hex, "register": 1, "kind": "count", "mode": mode,
                                           "note": "Sinov sababi", "items": [{"id": b, "actual": actual,
                                                                              "revision": self.stock_of(b)["revision"]}]})
                revalue = await draft_mode("revalue", 9500)
                self.assertEqual(self.stock_of(b)["avg_cost"], 8000)
                writeoff = await draft_mode("writeoff", 2)
                for _ in range(2):
                    await post(f"/{revalue['id']}/confirm", {"version": revalue["version"]})
                self.assertEqual((self.stock_of(b)["physical"], self.stock_of(b)["avg_cost"]), (6, 9500))
                await post(f"/{writeoff['id']}/confirm", {"version": writeoff["version"]}, 409)
                writeoff = await draft_mode("writeoff", 2)
                for _ in range(2):
                    await post(f"/{writeoff['id']}/confirm", {"version": writeoff["version"]})
                self.assertEqual((self.stock_of(b)["physical"], self.stock_of(b)["avg_cost"]), (4, 9500))
                move, = self.inv.movement_history(b, kind="writeoff")
                self.assertEqual((move["before"], move["actual"], move["cost"], move["reason"]), (6, 4, 9500, "Sinov sababi"))

        asyncio.run(scenario())

    def test_historical_valuation_keeps_recorded_prices_and_marks_missing_cost(self):
        pid = self.product(qty=4, price=12000, cost=8000)
        today = datetime.now(SHOP_TIMEZONE).date()
        yesterday = today - timedelta(days=1)
        _, stop = day_bounds(yesterday, yesterday)
        db = self.store.db
        with db:
            db.execute("UPDATE inventory_movements SET created_at=? WHERE product_id=?", (stop - 1, pid))
            db.execute("UPDATE products SET price=15000 WHERE id=?", (pid,))
            db.execute("UPDATE inventory SET avg_cost=11000 WHERE product_id=?", (pid,))
        unknown = stock_on(db, yesterday)
        self.assertEqual((unknown["qty"], unknown["missing_cost"], unknown["price_value"]), (4, 1, 48000))
        with db:
            db.execute("UPDATE inventory_cost_history SET created_at=? WHERE product_id=? AND cost=8000", (stop - 1, pid))
        historical = stock_on(db, yesterday)
        self.assertEqual((historical["cost_value"], historical["missing_cost"]), (32000, 0))
        self.assertEqual((stock_on(db, today)["cost_value"], stock_on(db, today)["price_value"]), (44000, 60000))

    def test_product_card_mxik_unit_barcodes_and_archive(self):
        """YesPOS «MXIK kiritish» videosi: tovar kartasi maydonlari, bir nechta shtrix-kod, o'chirish."""
        a = self.inv.add_product("Ays tea 1.25L", 2400, 10, 0, "4780101732104", b"x", cost=2000)["id"]
        b = self.product("Boshqa")
        supplier = Suppliers(self.inv).save(None, "Ichimliklar")["id"]

        async def scenario():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as client:
                headers = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}
                async def edit(pid, body, expected=200):
                    response = await client.post(f"/api/products/{pid}", headers=headers, json=body)
                    data = await response.json()
                    self.assertEqual(response.status, expected, data)
                    return data

                card = {"name": "Ays tea 1.25L", "price": 2400, "weight_g": 0, "barcode": "4780101732104",
                        "mxik": "02202002004024061", "mxik_unit": "дона (пэт бутылка) 1,25 литр",
                        "unit": "dona", "pack_qty": "12", "supplier_id": supplier, "serial": False,
                        "online": True, "vat": True, "marked": False, "komitet": "  Sinov  ",
                        "barcodes": ["4780101732104", "4780101732111"]}
                data = await edit(a, card)
                self.assertEqual((data["mxik_unit"], data["pack_qty"], data["supplier_id"], data["vat"],
                                  data["komitet"], data["barcodes"]),
                                 ("дона (пэт бутылка) 1,25 литр", 12, supplier, True, "Sinov",
                                  ["4780101732104", "4780101732111"]))
                # qo'shimcha shtrix-kod bilan ham topiladi
                found = await (await client.get("/api/lookup?code=4780101732111", headers=headers)).json()
                self.assertEqual(found["id"], a)
                # boshqa tovarga shu kodni berib bo'lmaydi
                await edit(b, {"name": "Boshqa", "price": 1, "barcode": "4780101732111"}, 409)
                await edit(b, {"name": "Boshqa", "price": 1, "barcode": "", "unit": "kg",
                               "barcodes": ["4780101732111"]}, 409)
                # MXIK o'chirilsa uning birligi ham o'chadi; eski mijoz (unit yo'q) kartani o'zgartirmaydi
                data = await edit(a, {**card, "mxik": ""})
                self.assertEqual((data["mxik"], data["mxik_unit"]), (None, None))
                data = await edit(a, {"name": "Ays tea 1.25L", "price": 2500, "barcode": "4780101732104"})
                self.assertEqual((data["pack_qty"], data["barcodes"][1]), (12, "4780101732111"))
                await edit(a, {**card, "unit": "gramm"}, 400)
                await edit(a, {**card, "supplier_id": 999}, 400)
                # o'chirish: ro'yxatdan chiqadi, kodlar bo'shaydi
                archived = await client.post(f"/api/products/{a}/archive", headers=headers)
                self.assertEqual(archived.status, 200)
                ids = [p["id"] for p in (await (await client.get("/api/products", headers=headers)).json())["products"]]
                self.assertNotIn(a, ids)
                data = await edit(b, {"name": "Boshqa", "price": 1, "barcode": "4780101732111"})
                self.assertEqual(data["barcode"], "4780101732111")

        asyncio.run(scenario())

    def test_category_mxik_and_shared_retail_price_history(self):
        from aiohttp import FormData
        from PIL import Image
        from io import BytesIO

        photo = BytesIO()
        Image.new("RGB", (2, 2)).save(photo, "PNG")

        async def scenario():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as client:
                headers = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}
                form = FormData({"name": "Pazl", "price": "50000", "category": " Stol  o‘yinlari ",
                                 "mxik": "01234567890123456"})
                form.add_field("photo", photo.getvalue(), filename="test.png", content_type="image/png")
                created = await client.post("/api/products", data=form, headers=headers)
                self.assertEqual(created.status, 201)
                product = await created.json()
                self.assertEqual(product["kategoriya"], "Stol o‘yinlari")
                self.assertEqual(product["mxik"], "01234567890123456")

                url = f"/api/products/{product['id']}"
                for _ in range(2):
                    updated = await client.post(url, json={"name": "Pazl", "price": 55000}, headers=headers)
                    self.assertEqual(updated.status, 200)
                    data = await updated.json()
                    self.assertEqual(data["kategoriya"], product["kategoriya"])
                    self.assertEqual(data["mxik"], product["mxik"])
                self.store.catalog.set_price(product["id"], None)
                history = await (await client.get(url + "/prices", headers=headers)).json()
                self.assertEqual([(r["previous_price"], r["price"]) for r in history["changes"]],
                                 [(55000, None), (50000, 55000)])

        asyncio.run(scenario())

    def test_taminotchi_kirim_tolov_qaytarish(self):
        sup = Suppliers(self.inv)
        a, b = self.product("A", qty=10, cost=60000), self.product("B", 50000, qty=0, cost=None)
        s = sup.save(None, "Archa ulgurji", "+998 90 123 45 67")
        with self.assertRaises(StockError):
            sup.save(None, "archa ULGURJI")                       # takror nom
        rid = uuid4().hex
        lines = [{"id": a, "qty": 10, "cost": 80000}, {"id": b, "qty": 5, "cost": 30000}]   # 950 000
        h = sup.receive(s["id"], rid, None, lines, paid=200000, method="card")
        self.assertEqual(h["balance"], 750000)
        self.assertEqual(self.stock_of(a)["stock"], 20)
        self.assertEqual(self.stock_of(a)["avg_cost"], 70000)       # (10×60 000 + 10×80 000) / 20
        self.assertEqual(self.stock_of(b)["avg_cost"], 30000)
        # qayta yuborish: ikki marta qo'shilmaydi; boshqa tarkib bilan - rad
        sup.receive(s["id"], rid, None, lines, paid=200000, method="card")
        self.assertEqual(self.stock_of(a)["stock"], 20)
        with self.assertRaises(StockError):
            sup.receive(s["id"], rid, None, lines[:1])
        with self.assertRaises(StockError):                         # naqd: kassa va ochiq smena kerak
            sup.pay(s["id"], uuid4().hex, None, 1000, "cash")
        with self.assertRaises(StockError):                         # qarzdan ko'p to'lab bo'lmaydi
            sup.pay(s["id"], uuid4().hex, None, 800000, "transfer")
        # naqd to'lov smenadagi naqd puldan chiqadi
        self.inv.open_shift(1, uuid4().hex, 500000)
        with self.assertRaises(StockError):
            sup.pay(s["id"], uuid4().hex, 1, 600000, "cash")         # kassada 500 000 bor
        h = sup.pay(s["id"], uuid4().hex, 1, 300000, "cash")
        self.assertEqual(h["balance"], 450000)
        self.assertEqual(self.inv.current_shift(1)["expected_cash"], 200000)
        # qaytarish: ombordan chiqadi, qarz kamayadi
        with self.assertRaises(StockError):
            sup.return_goods(s["id"], uuid4().hex, None, [{"id": b, "qty": 6, "cost": 30000}])
        h = sup.return_goods(s["id"], uuid4().hex, None, [{"id": b, "qty": 2, "cost": 30000}])
        self.assertEqual((h["balance"], self.stock_of(b)["stock"]), (390000, 3))
        self.assertEqual([e["kind"] for e in h["entries"]], ["return", "payment", "payment", "receive"])
        self.assertEqual(sup.list()[0]["balance"], 390000)

    def test_abc_xyz_toifa_va_qoldiq(self):
        from datetime import datetime, timedelta
        from .pos_reports import SHOP_TIMEZONE
        from .tahlil import analysis, stock_on
        big = self.product("Katta", 1_000_000, qty=50, cost=700_000)
        mid = self.product("O'rta", 100_000, qty=50, cost=None)
        small = self.product("Kichik", 10_000, qty=50, cost=5_000)
        idle = self.product("Turib qolgan", 5_000, qty=7, cost=1_000)
        self.store.db.execute("UPDATE products SET kategoriya='Archa' WHERE id IN (?, ?)", (big, mid))
        self.store.db.commit()
        for pid, qty, price in ((big, 8, 1_000_000), (mid, 15, 100_000), (small, 10, 10_000)):
            self.inv.sell(1, uuid4().hex, [{"id": pid, "qty": qty, "price": price}], {"cash": qty * price})
        today = datetime.now(SHOP_TIMEZONE).date()
        data = analysis(self.store.db, today - timedelta(days=13), today)
        by = {r["id"]: r for r in data["products"]}
        self.assertEqual([by[big]["abc"], by[mid]["abc"], by[small]["abc"]], ["A", "B", "C"])   # 8M, 1.5M, 0.1M
        self.assertIsNone(by[mid]["profit"])                                  # tannarx noma'lum
        self.assertEqual(by[big]["profit"], 8 * 300_000)
        self.assertEqual(by[big]["xyz"], "Z")                                 # 2 haftaning faqat birida sotildi
        self.assertEqual([c["category"] for c in data["categories"]], ["Archa", "Boshqa"])
        self.assertEqual(data["categories"][0]["revenue"], 9_500_000)
        self.assertEqual([i["id"] for i in data["idle"]], [idle])
        self.assertEqual(data["summary"]["A"]["count"], 1)
        # bugungi qoldiq hozirgi bilan teng; kechagi qoldiqda bugungi sotuvlar hali ayrilmagan
        now = {r["id"]: r["qty"] for r in stock_on(self.store.db, today)["products"]}
        before = {r["id"]: r["qty"] for r in stock_on(self.store.db, today - timedelta(days=1))["products"]}
        self.assertEqual((now[big], before.get(big, 0)), (42, 0))            # kecha mahsulot hali yo'q edi
        with self.assertRaises(ValueError):
            stock_on(self.store.db, today + timedelta(days=3))

    def test_yaroqlilik_muddati(self):
        a = self.product("Sut", 12000, qty=0, cost=None)
        self.inv.receive(a, 10, uuid4().hex, expires_on="2026-01-10")          # eski partiya
        self.inv.receive(a, 5, uuid4().hex, expires_on="2026-03-01")           # yangi partiya
        lots = self.inv.expiring("2026-12-31")
        self.assertEqual([(l["expires_on"], l["qty"]) for l in lots], [("2026-01-10", 10), ("2026-03-01", 5)])
        # 12 dona sotildi: eski partiyadan ketadi (FIFO) -> eski partiyadan 0, yangi partiyadan 3 qoldi
        self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 12, "price": 12000}], {"cash": 144000})
        lots = self.inv.expiring("2026-12-31")
        self.assertEqual([(l["expires_on"], l["qty"]) for l in lots], [("2026-03-01", 3)])
        self.assertEqual(self.inv.expiring("2026-02-01"), [])
        # ta'minotchi kirimida ham muddat yoziladi
        sup = Suppliers(self.inv)
        s = sup.save(None, "Sut zavodi")
        sup.receive(s["id"], uuid4().hex, None, [{"id": a, "qty": 4, "cost": 9000, "expires": "2026-01-20"}])
        self.assertEqual(self.inv.expiring("2026-01-31")[0]["qty"], 4)

    def test_ulgurji_narx(self):
        a = self.product("Shar", 30000, qty=100, cost=15000)
        self.inv.edit_product(a, "Shar", 30000, 0, "", wholesale=(25000, 10))
        self.assertEqual((self.stock_of(a)["wholesale_price"], self.stock_of(a)["wholesale_min"]), (25000, 10))
        with self.assertRaises(StockError):          # 5 dona: chegaradan kam va chek ulgurji emas
            self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 5, "price": 25000}], {"cash": 125000})
        sale = self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 10, "price": 25000}], {"cash": 250000})
        self.assertEqual(sale["items"][0]["price_type"], "ulgurji")
        sale = self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 2, "price": 25000}], {"cash": 50000}, wholesale=True)
        self.assertEqual(sale["total"], 50000)
        with self.assertRaises(StockError):          # boshqa narx baribir rad etiladi
            self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 2, "price": 20000}], {"cash": 40000}, wholesale=True)
        self.assertNotIn("price_type", self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 1, "price": 30000}],
                                                     {"cash": 30000})["items"][0])
        self.inv.edit_product(a, "Shar", 30000, 0, "", wholesale=(None, None))
        with self.assertRaises(StockError):
            self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 10, "price": 25000}], {"cash": 250000})

    def test_http_taminotchilar(self):
        a = self.product("A")
        self.store.db.close()

        async def scenario():
            client = TestClient(TestServer(create_app(self.path, MASTER)))
            await client.start_server()
            try:
                h = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}
                r = await client.post("/api/suppliers", json={"name": "Optom"}, headers=h)
                self.assertEqual(r.status, 201)
                sid = (await r.json())["id"]
                r = await client.post(f"/api/suppliers/{sid}/receive", headers=h, json={
                    "request_id": uuid4().hex, "items": [{"id": a, "qty": 3, "cost": 50000}]})
                self.assertEqual((await r.json())["balance"], 150000)
                r = await client.post(f"/api/suppliers/{sid}/pay", headers=h, json={
                    "request_id": uuid4().hex, "amount": 50000, "method": "card"})
                self.assertEqual((await r.json())["balance"], 100000)
                r = await client.post(f"/api/suppliers/{sid}/receive", headers=h, json={
                    "request_id": "yomon", "items": [{"id": a, "qty": 1, "cost": 1}]})
                self.assertEqual(r.status, 400)
                r = await client.get("/api/suppliers", headers=h)
                self.assertEqual((await r.json())["suppliers"][0]["balance"], 100000)
                r = await client.get("/api/products", headers=h)
                self.assertEqual(next(p for p in (await r.json())["products"] if p["id"] == a)["stock"], 13)
            finally:
                await client.close()

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
