"""Smena (X/Z hisobot), inkassatsiya, chegirma, nasiya va MXIK.
Ishga tushirish: python -m unittest bot.smena_test"""
import asyncio
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from aiohttp.test_utils import TestClient, TestServer

from .inventory import Inventory, StockError, spread_discount
from .pos import create_app
from .pos_reports import SHOP_TIMEZONE, register_report
from .store import Store

MASTER = "bosh-parol-1234567890"


class SmenaTest(unittest.TestCase):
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

    def test_chegirma_bolinishi(self):
        self.assertEqual(spread_discount([100, 200], 30), [10, 20])
        self.assertEqual(sum(spread_discount([333, 333, 334], 100)), 100)
        self.assertEqual(spread_discount([0, 0], 0), [0, 0])

    def test_chegirmali_sotuv_va_qaytarish(self):
        a, b = self.product("A", 100000), self.product("B", 50000)
        lines = [{"id": a, "qty": 3, "price": 100000}, {"id": b, "qty": 2, "price": 50000}]   # 400 000
        with self.assertRaises(StockError):          # to'lov chegirmasiz summaga teng emas
            self.inv.sell(1, uuid4().hex, lines, {"cash": 400000}, discount=40000)
        with self.assertRaises(StockError):          # chegirma chekdan katta
            self.inv.sell(1, uuid4().hex, lines, {"cash": 1}, discount=500000)
        rid = uuid4().hex
        sale = self.inv.sell(1, rid, lines, {"cash": 360000}, discount=40000)
        self.assertEqual((sale["total"], sale["subtotal"], sale["discount"]), (360000, 400000, 40000))
        self.assertEqual([i["discount"] for i in sale["items"]], [30000, 10000])
        # qayta yuborish: o'sha chek; boshqa chegirma bilan - rad
        self.assertEqual(self.inv.sell(1, rid, lines, {"cash": 360000}, discount=40000)["id"], rid)
        with self.assertRaises(StockError):
            self.inv.sell(1, rid, lines, {"cash": 370000}, discount=30000)
        # A: 3 dona 270 000 ga sotilgan. 1 donasi 90 000, qolgan 2 donasi aniq 180 000
        r1 = self.inv.return_sale(1, rid, uuid4().hex, [{"id": a, "qty": 1, "restock": True}], {"cash": 90000}, "")
        self.assertEqual(r1["items"][0]["amount"], 90000)
        with self.assertRaises(StockError):          # chegirmasiz narxda qaytarib bo'lmaydi
            self.inv.return_sale(1, rid, uuid4().hex, [{"id": a, "qty": 2, "restock": True}], {"cash": 200000}, "")
        r2 = self.inv.return_sale(1, rid, uuid4().hex, [{"id": a, "qty": 2, "restock": True}], {"cash": 180000}, "")
        self.assertEqual(r2["total"], 180000)
        today = datetime.now(SHOP_TIMEZONE).date()
        totals = register_report(self.store.db, today, today, 0)["totals"]
        self.assertEqual(totals["net"], 90000)       # faqat B qoldi: 100 000 - 10 000 chegirma
        self.assertEqual(totals["discount"], 40000)
        self.assertEqual(totals["profit"], 90000 - 2 * 60000)

    def test_nasiya(self):
        a = self.product("A", 100000)
        lines = [{"id": a, "qty": 2, "price": 100000}]
        with self.assertRaises(StockError):
            self.inv.sell(1, uuid4().hex, lines, {"debt": 200000})
        customer = {"name": "Ali", "phone": "998901234567"}
        rid = uuid4().hex
        self.inv.sell(1, rid, lines, {"cash": 50000, "debt": 150000}, customer=customer)
        self.assertEqual(self.inv.debts(), [{"phone": "998901234567", "name": "Ali", "balance": 150000,
                                             "updated_at": self.inv.debts()[0]["updated_at"]}])
        self.assertEqual(self.inv.debts("ali")[0]["balance"], 150000)
        self.assertEqual(self.inv.debts("vali"), [])
        with self.assertRaises(StockError):
            self.inv.pay_debt(1, uuid4().hex, "998901234567", 200000, "cash")
        pay = uuid4().hex
        self.assertEqual(self.inv.pay_debt(1, pay, "998901234567", 50000, "cash")["balance"], 100000)
        self.assertEqual(self.inv.pay_debt(1, pay, "998901234567", 50000, "cash")["balance"], 100000)  # takror
        # 1 dona qaytdi, pul nasiyadan ayriladi
        self.inv.return_sale(1, rid, uuid4().hex, [{"id": a, "qty": 1, "restock": True}], {"debt": 100000}, "")
        self.assertEqual(self.inv.debt_balance("998901234567"), 0)
        self.assertEqual(self.inv.debts(), [])

    def test_smena_x_z(self):
        a = self.product("A", 100000)
        self.assertIsNone(self.inv.current_shift(1))
        with self.assertRaises(StockError):
            self.inv.cash_operation(1, uuid4().hex, "in", 1000, "test")
        opened = self.inv.open_shift(1, uuid4().hex, 200000)
        with self.assertRaises(StockError):
            self.inv.open_shift(1, uuid4().hex, 0)
        self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 2, "price": 100000}], {"cash": 150000, "card": 50000})
        self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 1, "price": 100000}], {"debt": 100000},
                      customer={"name": "Vali", "phone": "998911112233"})
        self.inv.pay_debt(1, uuid4().hex, "998911112233", 40000, "cash")
        self.inv.cash_operation(1, uuid4().hex, "out", 100000, "inkassatsiya")
        self.inv.cash_operation(1, uuid4().hex, "in", 10000, "maydalash")
        with self.assertRaises(StockError):           # kassada yo'q pulni olib bo'lmaydi
            self.inv.cash_operation(1, uuid4().hex, "out", 10_000_000, "xato")
        x = self.inv.current_shift(1)
        self.assertEqual(x["shift"], opened["shift"])
        self.assertEqual(x["sales"], 2)
        self.assertEqual(x["methods"]["debt"]["net"], 100000)
        self.assertEqual(x["expected_cash"], 200000 + 150000 + 40000 - 100000 + 10000)
        z = self.inv.close_shift(1, x["shift"], 290000)
        self.assertEqual(z["difference"], -10000)
        self.assertIsNone(self.inv.current_shift(1))
        self.assertEqual(self.inv.close_shift(1, x["shift"], 1)["counted_cash"], 290000)   # takror yopish
        self.assertEqual([s["shift"] for s in self.inv.shift_history(1)["shifts"]], [x["shift"]])

    def test_qator_chegirmasi(self):
        a, b = self.product("A", 100000), self.product("B", 50000)
        lines = [{"id": a, "qty": 2, "price": 100000, "discount": 20000}, {"id": b, "qty": 1, "price": 50000}]
        with self.assertRaises(StockError):          # qator chegirmasi qator summasidan katta
            self.inv.sell(1, uuid4().hex, [{"id": b, "qty": 1, "price": 50000, "discount": 60000}], {"cash": 1})
        rid = uuid4().hex
        # 250 000 - 20 000 (A qatori) = 230 000, yana 23 000 chek chegirmasi (A 180 000 / B 50 000 ulushida)
        sale = self.inv.sell(1, rid, lines, {"cash": 207000}, discount=23000)
        self.assertEqual((sale["subtotal"], sale["discount"], sale["total"]), (250000, 43000, 207000))
        self.assertEqual([i["discount"] for i in sale["items"]], [20000 + 18000, 5000])
        with self.assertRaises(StockError):          # o'sha raqam, boshqa qator chegirmasi
            self.inv.sell(1, rid, [{**lines[0], "discount": 0}, lines[1]], {"cash": 207000}, discount=23000)
        r = self.inv.return_sale(1, rid, uuid4().hex, [{"id": a, "qty": 2, "restock": True}], {"cash": 162000}, "")
        self.assertEqual(r["total"], 162000)

    def test_ochirilganlar_va_chek_raqami(self):
        self.inv.open_shift(1, uuid4().hex, 0)
        rid = uuid4().hex
        items = [{"id": 1, "name": "A", "qty": 2, "price": 1000}]
        self.assertEqual(self.inv.log_deleted(1, rid, "check", items)["total"], 2000)
        self.inv.log_deleted(1, rid, "check", items)                       # takror: bitta yozuv
        self.inv.log_deleted(1, uuid4().hex, "line", items[:1])
        log = self.inv.deleted_history(1)["deleted"]
        self.assertEqual([d["kind"] for d in log], ["line", "check"])
        self.assertEqual(self.inv.current_shift(1)["deleted"], {"count": 2, "total": 4000})
        a = self.product("A", 1000)
        sale = self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 1, "price": 1000}], {"cash": 1000})
        self.inv.sell(1, uuid4().hex, [{"id": a, "qty": 1, "price": 1000}], {"cash": 1000})
        found = self.inv.receipt_history(0, 0, number=sale["id"][:10].upper())["receipts"]
        self.assertEqual([r["id"] for r in found], [sale["id"]])

    def test_staff_permissions_discount_limit_and_audit(self):
        pid = self.product("A", 100000)
        self.inv.update_register(1, password="legacy-pass")

        async def run():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as pos:
                admin = {"Authorization": f"Bearer {MASTER}", "X-Register": "1"}
                legacy = {**admin, "Authorization": "Bearer legacy-pass"}
                self.assertEqual((await pos.get("/api/products", headers=legacy)).status, 200)
                data = {"name": "Dilnoza", "login": "dilnoza", "register": 1, "password": "980321",
                        "max_discount": 10, "can_return": False}
                created = await pos.post("/api/staff", headers=admin, json=data)
                self.assertEqual(created.status, 201)
                account = await created.json()
                self.assertNotIn("pw_hash", account)
                self.assertEqual((await pos.get("/api/products", headers=legacy)).status, 401)
                cashier = {**legacy, "Authorization": "Bearer 980321", "X-Staff": "dilnoza"}
                self.assertEqual((await pos.get("/api/products", headers={**cashier, "X-Register": "2"})).status, 401)
                self.assertEqual((await pos.get("/api/staff", headers=cashier)).status, 403)
                self.assertEqual((await pos.post(f"/api/products/{pid}", headers=cashier, json={})).status, 403)
                me = await (await pos.get("/api/registers", headers=cashier)).json()
                self.assertEqual((me["staff"]["name"], me["staff"]["max_discount"]), ("Dilnoza", 10))
                opened = await pos.post("/api/shift/open", headers=cashier,
                                        json={"register": 1, "request_id": uuid4().hex, "opening_cash": 0})
                shift = (await opened.json())["shift"]
                self.assertEqual(shift["opened_by"]["id"], account["id"])
                sale = {"register": 1, "request_id": uuid4().hex,
                        "items": [{"id": pid, "qty": 1, "price": 100000, "discount": 8000}],
                        "discount": 3000, "payments": {"cash": 89000}}
                denied = await pos.post("/api/sale", headers=cashier, json=sale)
                self.assertEqual(denied.status, 409)
                self.assertIn("10%", (await denied.json())["error"])
                self.assertIsNone(self.inv.last_receipt(1))
                self.assertEqual(self.inv.product(self.store.catalog.get(pid))["stock"], 10)
                sale.update(discount=2000, payments={"cash": 90000})
                self.assertEqual((await pos.post("/api/sale", headers=cashier, json={**sale, "offline": True})).status, 403)
                accepted = await pos.post("/api/sale", headers=cashier, json=sale)
                self.assertEqual(accepted.status, 200)
                receipt = await accepted.json()
                self.assertEqual(receipt["staff"]["id"], account["id"])
                self.assertNotIn("cost", receipt["items"][0])
                ret = f"/api/receipt/{receipt['id']}/return"
                payload = {"register": 1, "request_id": uuid4().hex,
                           "items": [{"id": pid, "qty": 1, "restock": True}], "payments": {"cash": 90000}}
                self.assertEqual((await pos.post(ret, headers=cashier, json=payload)).status, 403)
                route = f"/api/staff/{account['id']}"
                self.assertEqual((await pos.post(route, headers=admin, json={**data, "can_return": True})).status, 200)
                returned = await pos.post(ret, headers=cashier, json=payload)
                self.assertEqual(returned.status, 200)
                self.assertEqual((await returned.json())["staff"]["name"], "Dilnoza")
                close = await pos.post("/api/shift/close", headers=cashier, json={"register": 1, "shift": shift["shift"]})
                self.assertEqual((await close.json())["report"]["closed_by"]["name"], "Dilnoza")
                self.assertEqual((await pos.post(route, headers=admin, json={**data, "active": False})).status, 200)
                self.assertEqual((await pos.get("/api/products", headers=cashier)).status, 401)
                self.assertEqual((await pos.get("/api/products", headers=legacy)).status, 401)
                self.assertEqual((await pos.get("/api/products", headers=admin)).status, 200)
        asyncio.run(run())

    def test_customer_selection_is_saved_with_split_payment(self):
        pid = self.product("Tovar", 2300)
        self.inv.open_shift(1, uuid4().hex, 0)
        with self.store.db:
            self.store.db.execute("INSERT INTO debt_entries(request_id, phone, name, amount, method, created_at) "
                                  "VALUES (?, ?, ?, ?, ?, ?)",
                                  ("old-entry", "998901234567", "Eski mijoz", 0, "cash", 42))

        async def run():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as pos:
                headers = {"Authorization": f"Bearer {MASTER}", "X-Register": "1"}
                old = await pos.get("/api/customers", params={"q": "90 123-45-67"}, headers=headers)
                self.assertEqual((await old.json())["customers"], [{"name": "Eski mijoz", "phone": "998901234567"}])
                phone = "998991112233"
                payload = {"register": 1, "request_id": uuid4().hex,
                           "items": [{"id": pid, "qty": 1, "price": 2300}],
                           "payments": {"cash": 1300, "card": 1000},
                           "customer": {"name": "Yangi mijoz", "phone": phone}}
                saved = await pos.post("/api/sale", json=payload, headers=headers)
                self.assertEqual(saved.status, 200)
                receipt = await saved.json()
                self.assertEqual(receipt["customer"], payload["customer"])
                self.assertEqual(receipt["payments"], payload["payments"])
                repeat = await pos.post("/api/sale", json=payload, headers=headers)
                self.assertEqual(await repeat.json(), receipt)
                wrong = await pos.post("/api/sale", json={**payload, "customer": None}, headers=headers)
                self.assertEqual(wrong.status, 409)
                result = await pos.get("/api/customers", params={"q": "yangi"}, headers=headers)
                self.assertEqual((await result.json())["customers"], [payload["customer"]])
                self.assertEqual(self.inv.debt_balance(phone), 0)
                self.assertEqual(self.inv.product(self.store.catalog.get(pid))["stock"], 9)

        asyncio.run(run())

    def test_http_smena_nasiya_mxik(self):
        pid = self.product("A", 100000)
        self.store.db.close()

        async def run():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as pos:
                h = {"Authorization": f"Bearer {MASTER}", "X-Register": "1"}
                sale = {"register": 1, "request_id": uuid4().hex, "items": [{"id": pid, "qty": 1, "price": 100000}],
                        "payments": {"cash": 100000}}
                closed = await pos.post("/api/sale", headers=h, json=sale)
                self.assertEqual(closed.status, 409)
                self.assertIn("Smena", (await closed.json())["error"])
                offline = {**sale, "request_id": uuid4().hex, "offline": True, "sold_at": int(time.time()) - 600}
                self.assertEqual((await pos.post("/api/sale", headers=h, json=offline)).status, 200)
                opened = await pos.post("/api/shift/open", headers=h,
                                        json={"register": 1, "request_id": uuid4().hex, "opening_cash": "0"})
                shift = (await opened.json())["shift"]["shift"]
                self.assertEqual((await pos.post("/api/sale", headers=h, json=sale)).status, 200)
                debt = {**sale, "request_id": uuid4().hex, "payments": {"debt": 100000},
                        "customer": {"name": "Ali", "phone": "90 123-45-67"}}
                self.assertEqual((await pos.post("/api/sale", headers=h, json=debt)).status, 200)
                debts = await (await pos.get("/api/debts", headers=h)).json()
                self.assertEqual(debts["debts"][0]["phone"], "998901234567")
                pay = {"register": 1, "request_id": uuid4().hex, "phone": "998901234567", "amount": 30000,
                       "method": "card"}
                self.assertEqual((await (await pos.post("/api/debts/pay", headers=h, json=pay)).json())["balance"], 70000)
                cash = {"register": 1, "request_id": uuid4().hex, "kind": "out", "amount": 50000, "note": "bank"}
                x = (await (await pos.post("/api/cash", headers=h, json=cash)).json())["shift"]
                self.assertEqual(x["expected_cash"], 50000)
                z = await (await pos.post("/api/shift/close", headers=h,
                                          json={"register": 1, "shift": shift, "counted_cash": 50000})).json()
                self.assertEqual(z["report"]["difference"], 0)
                self.assertEqual((await (await pos.get("/api/shifts?register=1", headers=h)).json())["shifts"][0]["shift"], shift)
                bad = await pos.post(f"/api/products/{pid}", headers=h, json={"name": "A", "price": 100000, "mxik": "123"})
                self.assertEqual(bad.status, 400)
                good = await pos.post(f"/api/products/{pid}", headers=h,
                                      json={"name": "A", "price": 100000, "mxik": "06401001001000000"})
                self.assertEqual((await good.json())["mxik"], "06401001001000000")
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
