"""agent + local-pos birlashuvi: eski products.qoldiq omborga o'tadi, admin qoldig'i bandni hisobga oladi.
Ishga tushirish: python -m unittest bot.ombor_birlash_test"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from .inventory import Inventory, StockError
from .store import Store


class OmborBirlashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "agent.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_eski_qoldiq_kochadi(self):
        store = Store(self.path)
        a = store.catalog.create("A", 1000, "", "")
        b = store.catalog.create("B", 2000, "", "")
        store.db.execute("UPDATE products SET qoldiq=7 WHERE id=?", (a.id,))   # eski bazadagidek
        store.db.commit()
        store.db.close()

        store = Store(self.path)   # qayta ochilganda ko'chiriladi
        self.assertEqual(store.catalog.get(a.id).qoldiq, 7)
        self.assertIsNone(store.catalog.get(b.id).qoldiq)
        self.assertEqual(store.db.execute("SELECT qoldiq FROM products WHERE id=?", (a.id,)).fetchone(), (None,))
        store.db.close()
        store = Store(self.path)   # ikkinchi marta ko'chirilmaydi (ikki barobar bo'lmaydi)
        self.assertEqual(store.catalog.get(a.id).qoldiq, 7)
        store.db.close()

    def test_admin_qoldiq_band_bilan(self):
        store = Store(self.path)
        inv = Inventory(store.catalog)
        p = store.catalog.create("A", 1000, "", "")
        self.assertEqual(store.catalog.set_qoldiq(p.id, 5).qoldiq, 5)
        inv.begin_hold("a" * 32, 1, "s", [(p.id, 2, "A")], 3600)
        self.assertEqual(store.catalog.get(p.id).qoldiq, 3)          # 2 tasi band
        self.assertEqual(store.catalog.set_qoldiq(p.id, 3).qoldiq, 3)  # o'zgarmagan: hech narsa qilinmaydi
        self.assertEqual(store.db.execute("SELECT quantity FROM inventory WHERE product_id=?", (p.id,)).fetchone(), (5,))
        self.assertEqual(store.catalog.set_qoldiq(p.id, 10).qoldiq, 10)  # fizik = 10 + 2 band
        self.assertEqual(store.db.execute("SELECT quantity FROM inventory WHERE product_id=?", (p.id,)).fetchone(), (12,))
        with self.assertRaises(ValueError):
            store.catalog.set_qoldiq(p.id, None)   # band bor: yuritilmaydi qilib bo'lmaydi
        inv.release_pending("a" * 32)
        self.assertIsNone(store.catalog.set_qoldiq(p.id, None).qoldiq)
        # kassa sotuvi admin o'zgarishini ko'radi
        store.catalog.set_qoldiq(p.id, 1)
        inv.sell(1, "b" * 32, [{"id": p.id, "qty": 1, "price": 1000}])
        self.assertEqual(store.catalog.get(p.id).qoldiq, 0)
        with self.assertRaises(StockError):
            inv.sell(1, "c" * 32, [{"id": p.id, "qty": 1, "price": 1000}])
        store.db.close()

    def test_bekor_qilingan_band_qayta_yuborilsa(self):
        store = Store(self.path)
        inv = Inventory(store.catalog)
        p = store.catalog.create("A", 1000, "", "")
        store.catalog.set_qoldiq(p.id, 1)
        inv.begin_hold("d" * 32, 1, "s", [(p.id, 1, "A")], 3600)
        self.assertEqual(store.catalog.get(p.id).qoldiq, 0)
        inv.release_pending("d" * 32)               # CRM xatosi
        self.assertEqual(store.catalog.get(p.id).qoldiq, 1)
        from .inventory import HoldExpired
        with self.assertRaises(HoldExpired):        # ilova new_request bilan yangi kalit oladi
            inv.begin_hold("d" * 32, 1, "s", [(p.id, 1, "A")], 3600)
        store.db.close()


if __name__ == "__main__":
    unittest.main()
