"""YesPOS «O'rtacha tannarx» videosi: kirimda marja/sotuv narxi, kirim ichida yangi tovar,
kirimlar jurnali va o'rtacha tannarx hisobi tarixi.
Ishga tushirish: python -m unittest bot.ortacha_tannarx_test"""
import asyncio
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from aiohttp.test_utils import TestClient, TestServer

from .inventory import Inventory
from .pos import create_app
from .pos_reports import SHOP_TIMEZONE
from .store import Store
from .suppliers import Suppliers

MASTER = "bosh-parol-1234567890"


class OrtachaTannarxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "agent.db"
        self.store = Store(self.path)
        self.inv = Inventory(self.store.catalog)
        self.supplier = Suppliers(self.inv).save(None, "Bozor")["id"]

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def test_video_misoli(self):
        """Tarvuz: 10 × 1 000 va 10 × 1 100 → 20 dona, o'rtacha 1 050; marja (1500−1050)/1050 = 42,86 %."""
        today = datetime.now(SHOP_TIMEZONE).date().isoformat()

        async def scenario():
            async with TestClient(TestServer(create_app(self.path, MASTER))) as client:
                headers = {"Authorization": "Bearer " + MASTER, "X-Register": "1"}

                async def call(method, path, body=None, expected=200):
                    response = await client.request(method, "/api" + path, headers=headers, json=body)
                    data = await response.json()
                    self.assertEqual(response.status, expected, data)
                    return data

                # Kirim ichidan yangi tovar: qoldiq 0, vaqtinchalik rasm bilan
                tarvuz = await call("POST", "/products/quick", {"name": "  Tarvuz ", "category": "Meva",
                                                                "unit": "dona", "price": ""}, 201)
                self.assertEqual((tarvuz["name"], tarvuz["physical"], tarvuz["price"]), ("Tarvuz", 0, 0))
                await call("POST", "/products/quick", {"name": ""}, 400)
                kg = await call("POST", "/products/quick", {"name": "Shakar", "unit": "kg", "price": 15000}, 201)
                self.assertEqual(kg["unit"], "kg")

                async def receipt(cost, price):
                    draft = await call("POST", "/warehouse-docs", {
                        "id": uuid4().hex, "register": 1, "kind": "receive", "supplier": self.supplier,
                        "items": [{"id": tarvuz["id"], "qty": 10, "cost": cost, "price": price}], "note": ""})
                    self.assertEqual(draft["items"][0]["price"], price)
                    return await call("POST", f"/warehouse-docs/{draft['id']}/confirm", {"version": draft["version"]})

                async def find():
                    return next(p for p in (await call("GET", "/products"))["products"] if p["id"] == tarvuz["id"])

                await receipt(1000, 1500)
                product = await find()
                self.assertEqual((product["avg_cost"], product["price"], product["physical"]), (1000, 1500, 10))
                await receipt(1100, 1500)
                product = await find()
                self.assertEqual((product["avg_cost"], product["price"], product["physical"]), (1050, 1500, 20))
                self.assertAlmostEqual((1500 - 1050) / 1050 * 100, 42.857, places=2)

                calcs = (await call("GET", f"/products/{tarvuz['id']}/costs"))["calcs"]
                self.assertEqual([(c["before_qty"], c["before_cost"], c["qty"], c["cost"], c["new_cost"]) for c in calcs],
                                 [(10, 1000, 10, 1100, 1050), (0, None, 10, 1000, 1000)])
                prices = (await call("GET", f"/products/{tarvuz['id']}/prices"))["changes"]
                self.assertEqual((prices[0]["previous_price"], prices[0]["price"]), (0, 1500))

                # Qoralama: jurnalda ko'rinadi, ombor o'zgarmaydi; bekor qilingani jamlarga kirmaydi
                draft = await call("POST", "/warehouse-docs", {
                    "id": uuid4().hex, "register": 1, "kind": "receive", "supplier": self.supplier,
                    "items": [{"id": tarvuz["id"], "qty": 5, "cost": 1200}], "note": ""})
                journal = await call("GET", f"/warehouse-docs/journal?start={today}&end={today}")
                self.assertEqual(journal["count"], 3)
                self.assertEqual((journal["cost"], journal["price"]), (10000 + 11000 + 6000, 15000 * 2 + 5 * 1500))
                self.assertEqual(journal["documents"][0]["supplier_name"], "Bozor")
                await call("POST", f"/warehouse-docs/{draft['id']}/cancel", {"version": draft["version"]})
                journal = await call("GET", "/warehouse-docs/journal?state=confirmed")
                self.assertEqual((journal["count"], journal["cost"], journal["price"]), (2, 21000, 30000))
                self.assertEqual(journal["markup"], 42.86)
                await call("GET", "/warehouse-docs/journal?state=boshqa", expected=400)

        asyncio.run(scenario())

    def test_narxsiz_kirim_narxni_ozgartirmaydi(self):
        pid = self.inv.add_product("Olma", 9000, 0, 0, "", b"x")["id"]
        Suppliers(self.inv).receive(self.supplier, uuid4().hex, None, [{"id": pid, "qty": 3, "cost": 6000}])
        product = self.inv.product(self.store.catalog.get(pid))
        self.assertEqual((product["price"], product["avg_cost"], product["physical"]), (9000, 6000, 3))


if __name__ == "__main__":
    unittest.main()
