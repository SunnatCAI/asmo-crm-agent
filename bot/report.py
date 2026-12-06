"""Haftalik hisobot: kirim-chiqim, buyurtmalar, qoldiqlar, xodimlar ishi (Claude'siz, aniq hisob)."""
from __future__ import annotations

import asyncio
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .twenty import Twenty

STAGES = {"NEW": "Yangi so'rov", "SCREENING": "Bog'lanildi", "MEETING": "Kelishildi", "PROPOSAL": "Zaklat olindi",
          "TAYYORLANMOQDA": "Tayyorlanmoqda", "TAYYOR": "Tayyor", "CUSTOMER": "Topshirildi", "BEKOR": "Bekor qilindi"}
OPEN_STAGES = {"NEW", "SCREENING", "MEETING", "PROPOSAL", "TAYYORLANMOQDA", "TAYYOR"}
KATEGORIYA = {"SOTUV": "Sotuv", "ZAKLAT": "Zaklat", "QOLDIQ_TOLOV": "Qoldiq to'lov", "FOTOBUMAGA": "Fotobumaga",
              "LAMINATSIYA": "Laminatsiya plyonka", "KRASKA": "Kraska / toner",
              "KANSELYARIYA_TOVAR": "Kanselyariya tovar", "OYINCHOQ_TOVAR": "O'yinchoq tovar", "IJARA": "Ijara",
              "ISH_HAQI": "Ish haqi", "KOMMUNAL": "Kommunal", "BOSHQA": "Boshqa"}
MANBA = {"TELEGRAM": "Telegram", "INSTAGRAM": "Instagram", "FACEBOOK": "Facebook", "THREADS": "Threads","QONGIROQ": "Qo'ng'iroq", "TANISHLAR": "Tanishlar",
         "DOKON": "Do'konga kelgan", "BOSHQA": "Boshqa"}


def md(s: str) -> str:
    """Telegram Markdown belgilarini ekranlaydi (ism yoki nomda _ * ` [ bo'lsa hisobot buzilmasin)."""
    for ch in ("_", "*", "`", "["):
        s = s.replace(ch, "\\" + ch)
    return s


def money(micros: float) -> str:
    return f"{round(micros / 1_000_000):,}".replace(",", " ") + " so'm"


def amt(field: dict | None) -> float:
    return float((field or {}).get("amountMicros") or 0)


def who(rec: dict) -> str:
    cb = rec.get("createdBy") or {}
    if cb.get("source") == "API":
        return "🤖 AI agent"
    return cb.get("name") or "Noma'lum"


def last_week(tz: str, today: date | None = None) -> tuple[date, date]:
    """O'tgan to'liq hafta: dushanba..yakshanba."""
    today = today or datetime.now(ZoneInfo(tz)).date()
    this_monday = today - timedelta(days=today.weekday())
    return this_monday - timedelta(days=7), this_monday - timedelta(days=1)


async def build_report(tw: Twenty, start: date, end: date, tz: str = "Asia/Tashkent") -> str:
    s, e_excl = start.isoformat(), (end + timedelta(days=1)).isoformat()
    # createdAt UTC'da saqlanadi: Toshkent (UTC+5) hafta chegarasini UTC ga o'tkazamiz
    off = datetime.now(ZoneInfo(tz)).utcoffset() or timedelta(0)
    s_utc = (datetime.combine(start, datetime.min.time()) - off).strftime("%Y-%m-%dT%H:%M:%SZ")
    e_utc = (datetime.combine(end + timedelta(days=1), datetime.min.time()) - off).strftime("%Y-%m-%dT%H:%M:%SZ")

    kc, new_opps, all_opps, new_people = await asyncio.gather(
        tw.list_all("kirimChiqimlar", f'and(sana[gte]:"{s}",sana[lt]:"{e_excl}")'),
        tw.list_all("opportunities", f'and(createdAt[gte]:"{s_utc}",createdAt[lt]:"{e_utc}")'),
        tw.list_all("opportunities"),
        tw.list_all("people", f'and(createdAt[gte]:"{s_utc}",createdAt[lt]:"{e_utc}")'),
    )
    updated_in_week = [o for o in all_opps if s_utc <= (o.get("updatedAt") or "") < e_utc]

    kirim = [r for r in kc if r.get("turi") == "KIRIM"]
    chiqim = [r for r in kc if r.get("turi") == "CHIQIM"]
    k_sum, c_sum = sum(amt(r.get("summa")) for r in kirim), sum(amt(r.get("summa")) for r in chiqim)

    def by_cat(rows):
        d = defaultdict(float)
        for r in rows:
            d[KATEGORIYA.get(r.get("kategoriya"), "Boshqa")] += amt(r.get("summa"))
        return sorted(d.items(), key=lambda x: -x[1])

    done = [o for o in updated_in_week if o.get("stage") == "CUSTOMER"]
    cancelled = [o for o in updated_in_week if o.get("stage") == "BEKOR"]
    open_opps = [o for o in all_opps if o.get("stage") in OPEN_STAGES]
    debts = []
    for o in all_opps:
        if o.get("stage") == "BEKOR":
            continue
        total = amt(o.get("amount"))
        paid = amt(o.get("tolangan"))
        if total > 0 and paid < total:
            debts.append((o.get("name") or "-", total - paid, STAGES.get(o.get("stage"), o.get("stage"))))
    debts.sort(key=lambda x: -x[1])

    work: dict[str, Counter] = defaultdict(Counter)
    for o in new_opps:
        work[who(o)]["buyurtma ochdi"] += 1
    for r in kc:
        work[who(r)]["kirim-chiqim yozdi"] += 1
    for o in done:
        owner = (o.get("owner") or {})
        name = " ".join(filter(None, [(owner.get("name") or {}).get("firstName"),
                                      (owner.get("name") or {}).get("lastName")])) if owner else ""
        work[name or "Mas'ul belgilanmagan"]["buyurtma topshirdi"] += 1

    sources = Counter(MANBA.get(p.get("manba"), "Ko'rsatilmagan") for p in new_people)

    L = [f"📊 *Haftalik hisobot*  {start:%d.%m} – {end:%d.%m.%Y}", ""]
    L += ["💰 *Pul*",
          f"  Kirim: {money(k_sum)}", f"  Chiqim: {money(c_sum)}", f"  *Sof foyda: {money(k_sum - c_sum)}*"]
    if kirim:
        L.append("  Kirim tarkibi: " + ", ".join(f"{k} {money(v)}" for k, v in by_cat(kirim)))
    if chiqim:
        L.append("  Chiqim tarkibi: " + ", ".join(f"{k} {money(v)}" for k, v in by_cat(chiqim)))
    L += ["", "🛒 *Buyurtmalar*",
          f"  Yangi: {len(new_opps)}", f"  Topshirildi: {len(done)}", f"  Bekor qilindi: {len(cancelled)}",
          f"  Hozir jarayonda: {len(open_opps)}"]
    if open_opps:
        st = Counter(STAGES.get(o.get("stage"), o.get("stage")) for o in open_opps)
        L.append("  Bosqichlar: " + ", ".join(f"{k} {v}" for k, v in st.items()))
    L += ["", "⏳ *To'lanmagan qoldiqlar*"]
    if debts:
        L.append(f"  Jami: {money(sum(d[1] for d in debts))} ({len(debts)} ta buyurtma)")
        for name, rest, stage in debts[:10]:
            L.append(f"  • {md(name)}: {money(rest)} ({stage})")
    else:
        L.append("  Yo'q ✅")
    L += ["", "👥 *Kim nima qildi*"]
    if work:
        for person, c in sorted(work.items()):
            L.append(f"  • {md(person)}: " + ", ".join(f"{k} {v}" for k, v in c.items()))
    else:
        L.append("  Bu hafta yozuvlar yo'q")
    L += ["", "📣 *Yangi mijozlar manbasi*"]
    L.append("  " + (", ".join(f"{k} {v}" for k, v in sources.most_common()) if sources else "Yangi mijoz yo'q"))
    return "\n".join(L)


async def _main() -> None:
    import os
    tw = Twenty(os.environ.get("TWENTY_URL", "http://server:3000"), os.environ["TWENTY_API_KEY"])
    tz = os.environ.get("TZ", "Asia/Tashkent")
    try:
        if len(sys.argv) == 3:
            start, end = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
        else:
            start, end = last_week(tz)
        print(await build_report(tw, start, end, tz))
    finally:
        await tw.close()


if __name__ == "__main__":
    asyncio.run(_main())
