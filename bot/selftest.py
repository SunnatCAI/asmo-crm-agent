"""Claude va Telegram'siz sinov: agent vositalari CRM'ga to'g'ri yozadimi, hisobot hisoblaydimi.
Ishga tushirish: docker compose run --rm agent python -m bot.selftest
Yaratilgan sinov yozuvlari oxirida savatga o'tkaziladi."""
import asyncio
import os
import tempfile
from datetime import date
from pathlib import Path

import sys  # noqa: E402

AI_MODE = "--ai" in sys.argv   # --ai: AI'ning o'zini ham sinaydi (Telegram'siz suhbat)
os.environ.setdefault("ANTHROPIC_API_KEY", "selftest")
if not AI_MODE and not os.environ.get("GEMINI_API_KEY"):
    os.environ["GEMINI_API_KEY"] = "selftest"

from .ai import Agent, ChatCtx, TOOLS  # noqa: E402
from .config import Config  # noqa: E402
from .report import build_report  # noqa: E402
from .store import Store  # noqa: E402
from .twenty import Twenty  # noqa: E402


async def main() -> None:
    cfg = Config.load()
    tw = Twenty(cfg.twenty_url, cfg.twenty_api_key)
    store = Store(Path(tempfile.mkdtemp()) / "t.db")
    notes = []

    async def notify(ctx, title, body):
        notes.append(title)

    agent = Agent(cfg, tw, store, notify)
    assert len(agent._system()[0]["text"]) > 500, "bilim bazasi o'qilmadi"
    print(f"✓ system prompt: {len(agent._system()[0]['text'])} belgi, vositalar: {[t['name'] for t in TOOLS]}")

    ctx = ChatCtx("tg:-1", "SELFTEST Mijoz (@selftest_uz)", "@selftest_uz")
    store.upsert_customer(ctx.chat_key, -1, None, ctx.display)
    made = {"people": [], "companies": [], "opportunities": [], "kirimChiqimlar": []}
    if AI_MODE:
        await ai_dialog(agent, ctx, store, tw, made, notes)
        return
    try:
        r = await agent._run_tool(ctx, "mijoz_malumotini_saqlash", {
            "ism": "Selftest", "familiya": "Mudira", "telefon": "+998 90 123 45 67", "mijoz_turi": "BOGCHA",
            "tashkilot_nomi": "SELFTEST 999-son DMTT", "izoh": "sinov"})
        print("✓ mijoz:", r)
        person_id = store.get_customer(ctx.chat_key)["person_id"]
        made["people"].append(person_id)
        p = await tw.get_person(person_id)
        assert p["phones"]["primaryPhoneNumber"] == "901234567" and p["manba"] == "TELEGRAM" and p["companyId"]
        made["companies"].append(p["companyId"])

        r = await agent._run_tool(ctx, "buyurtma_yaratish", {
            "qisqa_nomi": "SELFTEST Yangi yil bezagi", "xizmat_turlari": ["BAYRAM_BEZAGI", "LAMINATSIYA"],
            "bayram": "YANGI_YIL", "tafsilot": "Qorbobo 2 ta, A3", "kerakli_sana": "2026-12-20"})
        print("✓ buyurtma:", r)
        opps = await tw.opportunities_of_person(person_id)
        assert len(opps) == 1 and opps[0]["companyId"] == p["companyId"]
        opp = opps[0]
        made["opportunities"].append(opp["id"])

        r = await agent._run_tool(ctx, "xodimga_otkazish", {"sabab": "NARX_NOMALUM", "xulosa": "Narx so'radi"})
        print("✓ xodimga o'tkazish:", r, "| bildirishnomalar:", notes)

        # Hisobot uchun: summa 300 000, to'langan 150 000, zaklat kirimi 150 000, chiqim 40 000
        await tw.request("PATCH", f"/rest/opportunities/{opp['id']}", {
            "amount": {"amountMicros": 300_000_000_000, "currencyCode": "UZS"},
            "tolangan": {"amountMicros": 150_000_000_000, "currencyCode": "UZS"}, "stage": "PROPOSAL"})
        today = date.today().isoformat()
        for body in (
            {"name": "SELFTEST zaklat", "turi": "KIRIM", "kategoriya": "ZAKLAT", "sana": today, "buyurtmaId": opp["id"],
             "summa": {"amountMicros": 150_000_000_000, "currencyCode": "UZS"}},
            {"name": "SELFTEST fotobumaga", "turi": "CHIQIM", "kategoriya": "FOTOBUMAGA", "sana": today,
             "summa": {"amountMicros": 40_000_000_000, "currencyCode": "UZS"}},
        ):
            d = await tw.request("POST", "/rest/kirimChiqimlar", body)
            made["kirimChiqimlar"].append(d["data"]["createKirimChiqim"]["id"])
        rep = await build_report(tw, date.today(), date.today())
        print("\n" + rep + "\n")
        assert "150 000 so'm" in rep and "110 000 so'm" in rep, "hisobot summalari noto'g'ri"
        print("✓ hisobot summalari to'g'ri")
    finally:
        for plural, ids in made.items():
            for i in ids:
                try:
                    await tw.request("DELETE", f"/rest/{plural}/{i}")
                except Exception as e:  # noqa: BLE001
                    print("! o'chirilmadi", plural, i, e)
        await tw.close()
        print("Sinov yozuvlari savatga o'tkazildi.")


async def ai_dialog(agent, ctx, store, tw, made, notes) -> None:
    """Haqiqiy AI bilan sinov suhbati. Yaratilgan yozuvlar oxirida savatga o'tadi."""
    print(f"AI: {agent.cfg.provider} / {agent.cfg.gemini_model if agent.cfg.provider == 'gemini' else agent.cfg.model}")
    dialog = [
        "Assalomu alaykum, Yangi yil bezaklari bormi?",
        "Men 45-son bog'chaning mudirasi Dilnoza Karimova, telefonim +998 91 555 44 33. "
        "Bizga 3 ta guruh uchun Qorbobo va Qorqiz rasmlari kerak, laminatsiya qilingan, 15-dekabrgacha.",
        "Narxi qancha bo'ladi? Chegirma qilasizlarmi?",
    ]
    try:
        for msg in dialog:
            print(f"\n👤 Mijoz: {msg}")
            ans = await agent.reply(ctx, msg)
            print(f"🤖 Bot: {ans}")
        print("\nXodimlarga bildirishnomalar:", notes)
        cust = store.get_customer(ctx.chat_key)
        pid = cust and cust["person_id"]
        if pid:
            p = await tw.get_person(pid)
            made["people"].append(pid)
            if p.get("companyId"):
                made["companies"].append(p["companyId"])
            opps = await tw.opportunities_of_person(pid)
            made["opportunities"] += [o["id"] for o in opps]
            print(f"CRM: mijoz={p['name']} tel={p['phones']['primaryPhoneNumber']} turi={p.get('mijozTuri')}, "
                  f"buyurtmalar={[o['name'] for o in opps]}")
        else:
            print("CRM: mijoz kartasi yaratilmadi")
    finally:
        for plural, ids in made.items():
            for i in ids:
                try:
                    await tw.request("DELETE", f"/rest/{plural}/{i}")
                except Exception as e:  # noqa: BLE001
                    print("! o'chirilmadi", plural, i, e)
        await tw.close()
        print("Sinov yozuvlari savatga o'tkazildi.")


if __name__ == "__main__":
    asyncio.run(main())
