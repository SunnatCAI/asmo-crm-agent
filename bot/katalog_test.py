"""Katalog sinovi: python -m bot.katalog_test  (--ai bilan: Gemini/Claude mahsulot rasmini tanlay oladimi)."""
from __future__ import annotations

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path

from .katalog import Catalog, ParseError, parse_caption

CASES = {
    "Qorbobo katta rasm - 25000": ("Qorbobo katta rasm", 25000, ""),
    "Qorbobo 25 000 so'm": ("Qorbobo", 25000, ""),
    "Daftar 48 varaq: 5.000 сум": ("Daftar 48 varaq", 5000, ""),
    "Archa o'yinchoq — 12,500 sum\nRangi: qizil, 10 sm": ("Archa o'yinchoq", 12500, "Rangi: qizil, 10 sm"),
    "Bog'cha to'liq bezagi - kelishiladi": ("Bog'cha to'liq bezagi", None, ""),
    "A4 fotobumaga 3000": ("A4 fotobumaga", 3000, ""),
}


def test_parse() -> None:
    for cap, want in CASES.items():
        got = parse_caption(cap)
        assert got == want, f"{cap!r}: {got} != {want}"
    for bad in ("", "Faqat nom", "- 5000"):
        try:
            parse_caption(bad)
            raise AssertionError(f"xato kutilgan edi: {bad!r}")
        except ParseError:
            pass
    print(f"✓ izohni ajratish: {len(CASES)} ta holat")


def test_catalog() -> Catalog:
    c = Catalog(sqlite3.connect(":memory:"))
    p, new = c.upsert("Qorbobo katta rasm", 25000, "", "FILE1")
    assert new and p.id == 1
    p, new = c.upsert("qorbobo KATTA rasm", 27000, "A3", "FILE2")
    assert not new and p.price == 27000 and p.photo_file_id == "FILE2"
    c.upsert("Qorqiz rasm", 20000, "", "FILE3")
    c.upsert("Shar (havo shari) 10 dona", 15000, "", "FILE4")
    assert [x.name for x in c.search("qor")] == ["Qorbobo katta rasm", "Qorqiz rasm"]
    assert c.set_price(3, None).price is None
    assert c.deactivate(3) and c.get(3) is None and len(c.all()) == 2
    print("✓ katalog: qo'shish, yangilash, qidirish, narx, o'chirish\n" + c.prompt_text())
    return c


async def test_ai() -> None:
    from .ai import Agent, ChatCtx
    from .config import Config
    from .store import Store

    cfg = Config.load()
    store = Store(Path(tempfile.mkdtemp()) / "t.db")
    store.catalog.upsert("Qorbobo katta rasm", 25000, "A3, laminatsiyalangan", "F1")
    store.catalog.upsert("Qorqiz rasm", 20000, "", "F2")
    store.catalog.upsert("Archa o'yinchoqlari to'plami", 45000, "12 dona", "F3")

    async def notify(ctx, title, body):
        print(f"   [xodimga] {title}: {body[:80]}")

    from .twenty import TwentyError

    class NoCRM:   # sinovda CRM'ga yozilmaydi
        def __getattr__(self, name):
            async def f(*a, **k):
                raise TwentyError("sinov: CRM o'chiq")
            return f

    agent = Agent(cfg, NoCRM(), store, notify)
    for i, q in enumerate(["Qorbobo rasmi bormi? Rasmini ko'rsata olasizmi?",
                           "Archaga o'yinchoq bormi, narxi qancha?"]):
        ctx = ChatCtx(f"test:{i}", "Sinov mijoz", "")
        ans = await agent.reply(ctx, q)
        print(f"\nMIJOZ: {q}\nBOT: {ans}\nRASMLAR: {[p.name for p in ctx.photos]}")
        assert ctx.photos, "AI rasm yubormadi"
    print("\n✓ AI katalogdan rasm tanladi")


async def test_live(img_dir: str) -> None:
    """Haqiqiy katalog bilan: mijoz ta'rifi va mijoz yuborgan rasm bo'yicha mahsulotni taniydimi.
    Suhbatlar sinov kalitlari bilan yoziladi va oxirida o'chiriladi; CRM'ga yozilmaydi."""
    from .ai import Agent, ChatCtx
    from .config import Config
    from .katalog_qosh import to_jpeg
    from .store import Store
    from .twenty import TwentyError

    class NoCRM:
        def __getattr__(self, name):
            async def f(*a, **k):
                raise TwentyError("sinov: CRM o'chiq")
            return f

    async def notify(ctx, title, body):
        print(f"   [xodimga] {title}: {body[:80]}")

    cfg = Config.load()
    store = Store(cfg.db_path)
    agent = Agent(cfg, NoCRM(), store, notify)
    cases = [("Pingvin rasmi bor yog'och soat bormi? narxi qancha", None),
             ("Bog'chaga o'zbekcha milliy burchak kerak edi, nima bor?", None),
             ("Tikanli kichkina koptok sotasizlarmi?", None),
             ("Shu narsa bormi sizlarda?", "massaj-koptogi.webp"),
             ("Shu bormi, qancha turadi?", "soat.webp")]
    for i, (q, img) in enumerate(cases):
        ctx = ChatCtx(f"sinov:{i}", "Sinov mijoz", "")
        image = (to_jpeg(Path(img_dir) / img), "image/jpeg") if img else None
        ans = await agent.reply(ctx, q, image=image)
        print(f"\nMIJOZ: {q}" + (f"  [rasm: {img}]" if img else "") + f"\nBOT: {ans}\n"
              f"YUBORILGAN RASMLAR: {[p.name for p in ctx.photos]}")
        store.reset_conversation(ctx.chat_key)
        store.reset_conversation(ctx.chat_key + "#gemini")


if __name__ == "__main__":
    test_parse()
    test_catalog()
    if "--ai" in sys.argv:
        asyncio.run(test_ai())
    if "--jonli" in sys.argv:
        asyncio.run(test_live(sys.argv[sys.argv.index("--jonli") + 1]))
