"""Bo'limlar daraxti sinovi: python -m unittest bot.bolimlar_test"""
from __future__ import annotations

import asyncio
import sqlite3
import unittest

from .bolimlar import parse_tasnif, rang_list, tasnifla
from .katalog import Catalog


def eski_baza() -> sqlite3.Connection:
    """Bo'limlar daraxti paydo bo'lishidan oldingi baza: bir darajali kategoriya matni."""
    db = sqlite3.connect(":memory:")
    Catalog(db)   # jadvallar
    db.execute("DROP TABLE bolimlar")
    for c in ("bolim_id", "rang", "yosh", "material", "tasnif_at"):
        db.execute(f"ALTER TABLE products DROP COLUMN {c}")
    for name, kat in (("Lego chelak", "Konstruktor va pazllar"), ("Ayiqcha", "O'yinchoqlar"),
                      ("Kassa toifasi", "Sovg'a paketlari"), ("Daftar", "Kanselyariya")):
        db.execute("INSERT INTO products(name, price, note, photo_file_id, kategoriya, updated_at) VALUES(?,?,?,?,?,0)",
                   (name, 1000, "", "", kat))
    db.commit()
    return db


class BolimlarTest(unittest.TestCase):
    def test_eski_bazadan_kochish(self):
        c = Catalog(eski_baza())
        bol = c.bolimlar
        by = {p.name: p for p in c.all()}
        self.assertEqual(bol.path_text(by["Lego chelak"].bolim_id), "Konstruktorlar")
        self.assertEqual(by["Lego chelak"].kategoriya, "Konstruktorlar")
        self.assertEqual(by["Daftar"].kategoriya, "Kanselyariya va kitoblar")
        # kassada qo'lda yozilgan toifa saqlanadi, daraxtda "Boshqa"da turadi
        self.assertEqual(by["Kassa toifasi"].kategoriya, "Sovg'a paketlari")
        self.assertEqual(bol.path_text(by["Kassa toifasi"].bolim_id), "Boshqa")

    def test_daraxt_va_ilova(self):
        c = Catalog(sqlite3.connect(":memory:"))
        bol = c.bolimlar
        lego = bol.by_name("Lego uslubidagi")
        chelak = next(b for b in bol.children(lego["id"]) if b["nom"] == "Chelakli")
        p = c.create("Blocks chelak", 50000, "", "")
        self.assertEqual(bol.path_text(p.bolim_id), "Boshqa")    # yangi mahsulot AI'gacha "Boshqa"da
        bol.set_product(p.id, bolim=chelak["id"], rang="Qizil, ko'k, binafsharang", yosh="3+", material="Plastmassa")
        p = c.get(p.id)
        self.assertEqual(p.kategoriya, "Konstruktorlar")
        self.assertEqual(p.public()["rang"], ["qizil", "kok"])
        self.assertEqual((p.yosh, p.material), (3, "plastmassa"))
        pub = {b["id"]: b for b in bol.public([x.public() for x in c.all()])}
        root = bol.by_name("Konstruktorlar")["id"]
        self.assertEqual(pub[root]["n"], 1)                        # ota bo'lim ichidagilarni ham sanaydi
        self.assertEqual(pub[chelak["id"]]["img"], p.id)
        self.assertNotIn(bol.by_name("Kitoblar")["id"], pub)       # bo'sh bo'lim ilovada ko'rinmaydi

    def test_tahrirlash(self):
        c = Catalog(sqlite3.connect(":memory:"))
        bol = c.bolimlar
        oy = bol.by_name("O'yinchoqlar")["id"]
        bid = bol.add(oy, "Qo'g'irchoqlar", "Куклы")
        with self.assertRaises(ValueError):
            bol.add(oy, "qo'g'irchoqlar")
        p = c.create("Barbi", None, "", "")
        bol.set_product(p.id, bolim=bid)
        bol.update(oy, "O'yinchoqlar dunyosi")
        self.assertEqual(c.get(p.id).kategoriya, "O'yinchoqlar dunyosi")
        bol.move(bid, -1)
        self.assertEqual(bol.children(oy)[-2]["id"], bid)
        with self.assertRaises(ValueError):
            bol.delete(oy)                                         # ichida bo'lim bor
        self.assertEqual(bol.delete(bid), 1)
        self.assertEqual(c.get(p.id).bolim_id, oy)                 # mahsulot ota bo'limga o'tdi

    def test_ai_javobi(self):
        ids = {5, 7}
        r = parse_tasnif('```json\n{"tavsif": "Qizil mashina", "bolim": 7, "rang": ["qizil", "pushti", "kulrang"],'
                         ' "yosh": "3+", "material": "plastmassa"}\n```', ids)
        self.assertEqual((r["bolim"], r["yosh"], r["material"]), (7, 3, "plastmassa"))
        r = parse_tasnif('{"bolim": 99, "rang": null, "yosh": null, "material": "shisha"}', ids)
        self.assertNotIn("bolim", r)                               # yo'q bo'lim raqami tashlanadi
        self.assertEqual((r["rang"], r["yosh"], r["material"]), ([], None, ""))
        self.assertEqual(parse_tasnif("tushunmadim", ids), {})
        self.assertEqual(rang_list("Rang-barang, OQ, oq"), ["rangbarang", "oq"])

    def test_tasnifla_qolda_tanlanganga_tegmaydi(self):
        c = Catalog(sqlite3.connect(":memory:"))
        bol = c.bolimlar
        dino, kitob = bol.by_name("Dinozavrlar")["id"], bol.by_name("Kitoblar")["id"]

        class Agent:
            async def ask_vision(self, data, prompt, mime):
                return f'{{"tavsif": "Yashil dinozavr", "bolim": {dino}, "rang": ["yashil"], "yosh": null, "material": null}}'
        p = c.create("Dino", None, "", "")
        asyncio.run(tasnifla(Agent(), c, p.id, b"x"))
        p = c.get(p.id)
        self.assertEqual((p.bolim_id, p.tavsif, p.rang), (dino, "Yashil dinozavr", "yashil"))
        bol.set_product(p.id, bolim=kitob)                          # admin qo'lda tanladi
        asyncio.run(tasnifla(Agent(), c, p.id, b"x"))
        self.assertEqual(c.get(p.id).bolim_id, kitob)
        asyncio.run(tasnifla(Agent(), c, p.id, b"x", majbur=True))  # "AI qayta aniqlasin"
        self.assertEqual(c.get(p.id).bolim_id, dino)


if __name__ == "__main__":
    unittest.main()
