"""Excel orqali ombor kirimi. Ishga tushirish: python -m unittest bot.ombor_import_test"""
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from . import ombor_import as oi
from .inventory import Inventory
from .store import Store


class OmborImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.store = Store(d / "agent.db")
        self.inv = Inventory(self.store.catalog)
        self.a = self.store.catalog.create("Matryoshka", 25000, "", "O'yinchoqlar")
        self.b = self.store.catalog.create("Dinozavr", 149000, "", "O'yinchoqlar")
        self.c = self.store.catalog.create("Lupa", 8000, "", "")
        self.inv.receive(self.b.id, 2, "eski", cost=90000)
        self.xlsx = d / "shablon.xlsx"

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def fill(self, values: dict, path=None):
        """values: mahsulot id -> (miqdor, narx)."""
        wb = load_workbook(self.xlsx)
        ws = wb[oi.SHEET]
        for r in range(oi.FIRST_ROW, ws.max_row + 1):
            pid = ws.cell(r, oi.COL_ID + 1).value
            if pid in values:
                ws.cell(r, oi.COL_QTY + 1).value, ws.cell(r, oi.COL_COST + 1).value = values[pid]
        wb.save(path or self.xlsx)

    def qty(self, pid):
        return self.store.catalog.get(pid).qoldiq

    def test_shablon_va_yuklash(self):
        self.assertEqual(oi.make_template(self.store, self.inv, self.xlsx), 3)
        ws = load_workbook(self.xlsx)[oi.SHEET]
        rows = {ws.cell(r, 1).value: ws.cell(r, 6).value for r in range(oi.FIRST_ROW, ws.max_row + 1)}
        self.assertEqual(rows[self.b.id], 2)        # hozirgi qoldiq ko'rsatiladi
        self.assertIsNone(rows[self.a.id])
        self.fill({self.a.id: (6, "16 000"), self.b.id: (3, 100000.0), self.c.id: (None, None)})
        parsed = oi.read(self.xlsx, self.store)
        self.assertEqual(parsed.errors, [])
        self.assertEqual(sorted((x.pid, x.qty, x.cost) for x in parsed.lines),
                         [(self.a.id, 6, 16000), (self.b.id, 3, 100000)])
        res = oi.load(self.store, self.inv, parsed)
        self.assertEqual(len(res.written), 2)
        self.assertEqual(self.qty(self.a.id), 6)
        self.assertEqual(self.qty(self.b.id), 5)    # 2 + 3
        self.assertIsNone(self.qty(self.c.id))      # bo'sh qator tegilmaydi
        cost = self.store.db.execute("SELECT avg_cost FROM inventory WHERE product_id=?", (self.b.id,)).fetchone()[0]
        self.assertEqual(cost, 96000)               # (2×90000 + 3×100000) / 5

    def test_ikki_marta_yuklash_ikki_barobar_qilmaydi(self):
        oi.make_template(self.store, self.inv, self.xlsx)
        self.fill({self.a.id: (6, 16000)})
        oi.load(self.store, self.inv, oi.read(self.xlsx, self.store))
        res = oi.load(self.store, self.inv, oi.read(self.xlsx, self.store))
        self.assertEqual((len(res.written), len(res.skipped)), (0, 1))
        self.assertEqual(self.qty(self.a.id), 6)
        self.fill({self.a.id: (7, 16000), self.c.id: (4, 5000)})   # bir qator tuzatildi, bittasi qo'shildi
        res = oi.load(self.store, self.inv, oi.read(self.xlsx, self.store))
        self.assertEqual([x.pid for x in res.written], [self.c.id])
        self.assertEqual(len(res.failed), 1)
        self.assertEqual(self.qty(self.a.id), 6)
        self.assertEqual(self.qty(self.c.id), 4)

    def test_yangi_shablon_yangi_kirim(self):
        oi.make_template(self.store, self.inv, self.xlsx)
        self.fill({self.a.id: (6, 16000)})
        oi.load(self.store, self.inv, oi.read(self.xlsx, self.store))
        wb = load_workbook(self.xlsx)
        wb[oi.META_SHEET]["B1"] = "20991231-235959"
        wb.save(self.xlsx)
        oi.load(self.store, self.inv, oi.read(self.xlsx, self.store))
        self.assertEqual(self.qty(self.a.id), 12)

    def test_xatolar_hech_narsa_yozmaydi(self):
        oi.make_template(self.store, self.inv, self.xlsx)
        self.fill({self.a.id: ("olti", 16000), self.b.id: (2.5, None), self.c.id: (3, "arzon")})
        parsed = oi.read(self.xlsx, self.store)
        self.assertEqual(len(parsed.errors), 3)
        self.assertEqual(parsed.lines, [])
        self.assertIsNone(self.qty(self.a.id))

    def test_ogohlantirishlar(self):
        oi.make_template(self.store, self.inv, self.xlsx)
        self.fill({self.a.id: (5, None), self.c.id: (2, 9000)})
        parsed = oi.read(self.xlsx, self.store)
        self.assertEqual(parsed.errors, [])
        text = " ".join(parsed.warnings)
        self.assertIn("kelish narxi yo'q", text)
        self.assertIn("sotuv narxidan", text)

    def test_raqam_oqish(self):
        for v, want in [("16 000", 16000), ("16.000", 16000), ("16,000 so'm", 16000), (16000.0, 16000),
                        ("", None), (None, None), ("1 250 000", 1250000)]:
            self.assertEqual(oi.number(v), want, v)
        for bad in ("16.5", 2.5, "abc", "1.00.0"):
            with self.assertRaises(ValueError):
                oi.number(bad)

    def test_begona_fayl(self):
        from openpyxl import Workbook
        Workbook().save(self.xlsx)
        self.assertTrue(oi.read(self.xlsx, self.store).errors)


if __name__ == "__main__":
    unittest.main()
