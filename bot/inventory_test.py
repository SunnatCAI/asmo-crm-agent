"""Regression test for concurrent stock claims. Run as python -m unittest bot.inventory_test."""
import asyncio
import hashlib
import hmac
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from .admin import Admin
from .inventory import Inventory
from .pos import create_app
from .shop import Shop
from .store import Store

BOT = "test-bot-token"
POS = "test-register-password"


def telegram_data(uid):
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": uid})}
    signed = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", BOT.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, signed.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class FakeTwenty:
    async def request(self, method, path, body):
        return {}


class ReservationTest(unittest.IsolatedAsyncioTestCase):
    async def test_inventory_count_rejects_stale_stock_and_preserves_reservations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stock.db"
            store = Store(path)
            inventory = Inventory(store.catalog)
            item = inventory.add_product("Pazl", 50000, 10, 0, "", b"photo")
            pid = item["id"]
            inventory.begin_hold(uuid4().hex, 1, "cart", [(pid, 2, item["name"])], 3600)
            async with TestClient(TestServer(create_app(path, POS))) as pos:
                headers = {"Authorization": f"Bearer {POS}"}
                current = await (await pos.post(f"/api/products/{pid}/threshold", headers=headers, json={"minimum": 5})).json()
                self.assertEqual((current["physical"], current["reserved"], current["stock"]), (10, 2, 8))
                draft = {"register": 1, "revision": current["revision"], "actual": 6,
                         "request_id": uuid4().hex, "reason": "Tokcha sanaldi"}

                async def count(data):
                    return await pos.post(f"/api/products/{pid}/count", headers=headers, json=data)

                inventory.sell(2, uuid4().hex, [{"id": pid, "qty": 1, "price": 50000}])
                self.assertEqual((await count(draft)).status, 409)
                updated = inventory.product(store.catalog.get(pid))
                new_count = {**draft, "revision": updated["revision"]}
                self.assertEqual((await count({**new_count, "actual": 1})).status, 409)
                for _ in range(2):
                    response = await count(new_count)
                    self.assertEqual(response.status, 200, await response.text())
                    state = await response.json()
                    self.assertEqual((state["stock"], state["minimum"]), (4, 5))
                history = await (await pos.get(f"/api/products/{pid}/movements", headers=headers)).json()
                self.assertEqual([r["type"] for r in history["movements"]], ["count", "sale", "initial"])
                self.assertEqual(history["movements"][0]["delta"], -3)
            store.db.close()

    async def test_return_and_bts_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stock.db"
            tariff = Path(tmp) / "bts-tariffs.json"
            tariff.write_text(json.dumps({
                "origin": "1027", "points": [{"code": "1003", "name": "Olmaliq"}],
                "rates": [{"origin": "1027", "destination": "1003", "up_to_g": 1000, "price": 10000},
                          {"origin": "1027", "destination": "1003", "up_to_g": 2000, "price": 15000}],
            }), encoding="utf-8")
            store = Store(path)
            inventory = Inventory(store.catalog)
            pid = inventory.add_product("Mahsulot", 25000, 10, 450, "", b"test photo")["id"]
            sale_id = uuid4().hex
            inventory.sell(1, sale_id, [{"id": pid, "qty": 2, "price": 25000}], {"cash": 25000, "card": 25000})
            store.db.close()
            with patch.dict("os.environ", {"BTS_TARIFF_PATH": str(tariff)}):
                app = create_app(path, POS)
            async with TestClient(TestServer(app)) as pos:
                headers = {"Authorization": f"Bearer {POS}"}
                first = {"register": 2, "request_id": uuid4().hex,
                         "items": [{"id": pid, "qty": 1, "restock": True}], "payments": {"cash": 25000}}

                async def record(draft):
                    return await pos.post(f"/api/receipt/{sale_id}/return", headers=headers, json=draft)

                response = await record(first)
                self.assertEqual(response.status, 200, await response.text())
                receipt = await response.json()
                self.assertEqual(await (await record(first)).json(), receipt)
                self.assertEqual((await record({**first, "request_id": uuid4().hex})).status, 409)
                second = {**first, "request_id": uuid4().hex, "payments": {"card": 25000},
                          "items": [{"id": pid, "qty": 1, "restock": False}]}
                self.assertEqual((await record(second)).status, 200)
                self.assertEqual((await record({**second, "request_id": uuid4().hex})).status, 409)
                products = await (await pos.get("/api/products", headers=headers)).json()
                self.assertEqual(products["products"][0]["stock"], 9)
                details = await (await pos.get(f"/api/receipt/{sale_id}", headers=headers)).json()
                self.assertEqual(len(details["returns"]), 2)
                history = await (await pos.get("/api/receipts?register=1", headers=headers)).json()
                self.assertEqual(history["receipts"][0]["id"], sale_id)
                quote = await pos.post("/api/delivery/quote", headers=headers, json={
                    "point_code": "1003", "items": [{"id": pid, "qty": 2}],
                    "packaging_g": 100, "volume_weight_g": 1500,
                })
                self.assertEqual(quote.status, 200, await quote.text())
                data = await quote.json()
                self.assertEqual((data["weight_g"], data["billable_weight_g"], data["delivery"], data["total"]),
                                 (1000, 1500, 15000, 65000))
                update = await pos.post(f"/api/products/{pid}", headers=headers, json={
                    "name": "Yangilangan mahsulot", "price": 28000, "weight_g": 500, "barcode": "000123",
                })
                self.assertEqual(update.status, 200, await update.text())
                lookup = await (await pos.get("/api/lookup?code=000123", headers=headers)).json()
                self.assertEqual((lookup["id"], lookup["price"], lookup["stock"]), (pid, 28000, 9))
                report = await (await pos.get("/api/report", headers=headers)).json()
                self.assertEqual(report["registers"]["1"]["sales_total"], 50000)
                self.assertEqual(report["registers"]["2"]["returns_total"], 50000)
                self.assertEqual(report["totals"]["net"], 0)
                self.assertEqual(report["totals"]["methods"]["cash"],
                                 {"sales": 25000, "returns": 25000, "net": 0})

    async def test_split_payment_and_receipt_are_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stock.db"
            store = Store(path)
            inventory = Inventory(store.catalog)
            pid = inventory.add_product("Mahsulot", 25000, 10, 0, "", b"test photo")["id"]
            for register in (1, 2):   # onlayn kassa sotuvi faqat ochiq smenada
                inventory.open_shift(register, uuid4().hex, 0)
            store.db.close()
            async with TestClient(TestServer(create_app(path, POS))) as pos:
                headers = {"Authorization": f"Bearer {POS}"}
                sale = {"register": 2, "request_id": uuid4().hex,
                        "items": [{"id": pid, "qty": 2, "price": 25000}]}

                async def submit(payments):
                    return await pos.post("/api/sale", headers=headers, json={**sale, "payments": payments})

                async def quantity():
                    response = await pos.get("/api/products", headers=headers)
                    return (await response.json())["products"][0]["stock"]

                self.assertEqual((await submit({"cash": 25000})).status, 409)
                self.assertEqual((await submit({"cash": 25000, "card": 25001})).status, 409)
                self.assertEqual((await submit({"cash": 25000, "unknown": 25000})).status, 400)
                self.assertEqual(await quantity(), 10)
                payments = {"cash": 25000, "card": 25000}
                response = await submit(payments)
                self.assertEqual(response.status, 200)
                receipt = await response.json()
                self.assertEqual(receipt["payments"], payments)
                self.assertEqual(receipt["items"], [{"id": pid, "name": "Mahsulot", "qty": 2, "price": 25000, "cost": None}])
                self.assertEqual(await (await submit(payments)).json(), receipt)
                self.assertEqual((await submit({"cash": 50000})).status, 409)
                self.assertEqual(await quantity(), 8)
                latest = await pos.get("/api/receipt/last?register=2", headers=headers)
                self.assertEqual((await latest.json())["receipt"], receipt)

    async def test_order_holds_are_atomic_and_release_or_finalize(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stock.db"
            store = Store(path)
            store.add_admin(99)
            inventory = Inventory(store.catalog)
            pid = inventory.add_product("Mahsulot", 12000, 2, 250, "", b"test photo")["id"]
            for register in (1, 2):
                inventory.open_shift(register, uuid4().hex, 0)
            calls = []
            entered = asyncio.Event()
            proceed = asyncio.Event()

            async def on_order(user, lines, form):
                crm = str(uuid4())
                calls.append(crm)
                entered.set()
                await proceed.wait()
                return crm

            app = web.Application()
            app.add_routes(Shop(store.catalog, BOT, "Test", on_order).routes())
            app.add_routes(Admin(store=store, twenty=FakeTwenty(), worker=None, bot_token=BOT,
                                 bilim_dir=Path(tmp), timezone="Asia/Tashkent", describe=None).routes())
            try:
                async with (
                    TestClient(TestServer(app)) as shop,
                    TestClient(TestServer(create_app(path, POS))) as pos,
                ):
                    async def buy(key, qty, uid=1):
                        return await shop.post("/api/buyurtma", json={
                            "request_id": key, "initData": telegram_data(uid), "ism": "Mijoz",
                            "telefon": "901234567", "items": [{"id": pid, "qty": qty}],
                        })

                    async def count():
                        return (await (await shop.get("/api/katalog")).json())["products"][0]["q"]

                    async def cash(register=2):
                        return await pos.post("/api/sale", headers={"Authorization": f"Bearer {POS}"}, json={
                            "register": register, "request_id": uuid4().hex,
                            "items": [{"id": pid, "qty": 1, "price": 12000}],
                        })

                    async def stage(crm, value):
                        return await shop.post(f"/api/admin/buyurtma/{crm}/bosqich",
                                               headers={"X-Init-Data": telegram_data(99)}, json={"stage": value})

                    first_key = uuid4().hex
                    task = asyncio.create_task(buy(first_key, 2))
                    try:
                        await asyncio.wait_for(entered.wait(), timeout=3)
                        self.assertEqual(await count(), 0)
                        self.assertEqual((await cash(1)).status, 409)
                        self.assertEqual((await cash(2)).status, 409)
                        self.assertEqual((await buy(uuid4().hex, 1, uid=2)).status, 409)
                        self.assertEqual((await buy(first_key, 2)).status, 409)
                    finally:
                        proceed.set()
                        response = await task
                    self.assertEqual(response.status, 200, await response.text())
                    self.assertEqual(await (await buy(first_key, 2)).json(), await response.json())
                    self.assertEqual(len(calls), 1)

                    self.assertEqual((await stage(calls[-1], "BEKOR")).status, 200)
                    self.assertEqual(await count(), 2)
                    self.assertEqual((await cash()).status, 200)

                    expiring = uuid4().hex
                    self.assertEqual((await buy(expiring, 1, uid=2)).status, 200)
                    self.assertEqual(await count(), 0)
                    with store.db:
                        store.db.execute("UPDATE shop_holds SET expires_at=0 WHERE id=?", (expiring,))
                    self.assertEqual(await count(), 1)
                    self.assertEqual((await stage(calls[-1], "CUSTOMER")).status, 409)

                    self.assertEqual((await buy(uuid4().hex, 1, uid=3)).status, 200)
                    for _ in range(2):
                        self.assertEqual((await stage(calls[-1], "CUSTOMER")).status, 200)
                    self.assertEqual(await count(), 0)
                    self.assertEqual(store.db.execute("SELECT quantity FROM inventory WHERE product_id=?", (pid,)).fetchone(), (0,))
            finally:
                store.db.close()
