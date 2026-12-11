"""Kunlik hisobot (Excel + PDF): kassa savdosi, foyda, kirim, sanoq, Telegram chiqimlari, oflayn ziddiyatlar, ombor.

Kim oladi: .env dagi HISOBOT_IDLAR (vergul bilan Telegram ID'lar). Qachon: HISOBOT_VAQT (standart 22:00, Toshkent).
Har kun bir marta yuboriladi (daily_reports jadvali). Agent o'sha paytda o'chiq bo'lsa, keyin yonganda yuboradi.
Qo'lda sinash: python -m bot.kunlik 2026-12-07  -> kunlik-2026-12-07.xlsx va .pdf fayllar.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Awaitable, Callable

from .inventory import line_amount
from .pos_reports import SHOP_TIMEZONE, day_bounds, receipts_between, register_report

log = logging.getLogger(__name__)

METHODS = {"cash": "Naqd", "card": "Plastik karta", "click": "Click", "payme": "Payme", "debt": "Nasiya"}
FONT_DIR = Path(os.getenv("HISOBOT_SHRIFT_DIR", "/usr/share/fonts/truetype/dejavu"))


def som(n) -> str:
    return "—" if n is None else f"{int(n):,}".replace(",", " ") + " so'm"


def vaqt(ts: int) -> str:
    return datetime.fromtimestamp(ts, SHOP_TIMEZONE).strftime("%d.%m %H:%M")


def collect(db: sqlite3.Connection, day: date) -> dict:
    """Bir kunlik barcha raqamlar (Toshkent vaqti bilan)."""
    first, stop = day_bounds(day, day)
    summary = register_report(db, day, day, 0)
    names = summary["names"]

    # Sotilgan tovarlar (qaytarishlar ayrilgan)
    sold = defaultdict(lambda: {"name": "", "qty": 0, "revenue": 0, "cost": 0, "cost_known": True})
    for kind, receipt in receipts_between(db, first, stop):
        f = 1 if kind == "sale" else -1
        for it in receipt["items"]:
            row = sold[it["id"]]
            row["name"] = it["name"]
            row["qty"] += f * it["qty"]
            row["revenue"] += f * line_amount(it)
            if it.get("cost") is None:
                row["cost_known"] = False
            else:
                row["cost"] += f * it["qty"] * it["cost"]
    tovarlar = sorted(({"id": pid, **r, "profit": r["revenue"] - r["cost"] if r["cost_known"] else None}
                       for pid, r in sold.items() if r["qty"] or r["revenue"]), key=lambda r: -r["revenue"])

    def movements(prefixes: tuple[str, ...]) -> list[tuple]:
        where = " OR ".join("m.request_id LIKE ?" for _ in prefixes)
        return db.execute(
            f"SELECT m.created_at, COALESCE(p.name, '?'), m.delta, m.unit_cost, m.register_id, m.request_id "
            f"FROM inventory_movements m LEFT JOIN products p ON p.id=m.product_id "
            f"WHERE m.created_at BETWEEN ? AND ? AND ({where}) ORDER BY m.id",
            (first, stop - 1, *[x + "%" for x in prefixes])).fetchall()

    kirim = [{"vaqt": vaqt(t), "nom": n, "soni": d, "narx": c, "jami": d * c if c is not None else None,
              "kassa": names.get(str(r), "Admin" if r is None else f"Kassa {r}"),
              "tur": {"initial": "Yangi mahsulot", "supply": "Ta'minotchidan kirim",
                      "supreturn": "Ta'minotchiga qaytarildi"}.get(rid.split(":", 1)[0], "Kirim")}
             for t, n, d, c, r, rid in movements(("receive:", "initial:", "supply:", "supreturn:"))]
    telegram = [{"vaqt": vaqt(t), "nom": n, "soni": -d} for t, n, d, _, _, _ in movements(("shop:",))]
    admin = [{"vaqt": vaqt(t), "nom": n, "farq": d} for t, n, d, _, _, _ in movements(("admin:",))]
    sanoq = [{"vaqt": vaqt(t), "nom": n, "oldin": b, "sanaldi": a, "farq": a - b, "sabab": s,
              "kassa": names.get(str(r), f"Kassa {r}")}
             for t, n, b, a, s, r in db.execute(
                 "SELECT m.created_at, COALESCE(p.name, '?'), c.previous_quantity, c.actual_quantity, c.reason, "
                 "c.register_id FROM inventory_counts c JOIN inventory_movements m ON m.request_id='count:' || c.request_id "
                 "LEFT JOIN products p ON p.id=c.product_id WHERE m.created_at BETWEEN ? AND ? ORDER BY m.id",
                 (first, stop - 1))]
    ziddiyat = [{"vaqt": vaqt(t), "nom": n, "kassa": names.get(str(r), f"Kassa {r}"),
                 "tur": "Qoldiq yetmagan" if k == "qoldiq" else "Narx o'zgargan",
                 "hisobda": e, "sotildi": a}
                for t, n, r, k, e, a in db.execute(
                    "SELECT c.created_at, COALESCE(p.name, '?'), c.register_id, c.kind, c.expected, c.actual "
                    "FROM stock_conflicts c LEFT JOIN products p ON p.id=c.product_id "
                    "WHERE c.created_at BETWEEN ? AND ? ORDER BY c.id", (first, stop - 1))]
    ombor = [{"nom": n, "fizik": q, "sotuvga": a, "tannarx": c, "qiymat": q * c if c is not None else None,
              "minimum": m, "holat": "Tugagan" if a <= 0 else ("Kam qolgan" if m is not None and a <= m else "")}
             for n, q, a, c, m in db.execute(
                 "SELECT p.name, i.quantity, av.quantity, i.avg_cost, t.minimum FROM inventory i "
                 "JOIN products p ON p.id=i.product_id AND p.active=1 "
                 "JOIN available_inventory av ON av.product_id=i.product_id "
                 "LEFT JOIN stock_thresholds t ON t.product_id=i.product_id ORDER BY p.name COLLATE NOCASE")]
    return {"day": day, "summary": summary, "tovarlar": tovarlar, "kirim": kirim, "sanoq": sanoq,
            "telegram": telegram, "admin": admin, "ziddiyat": ziddiyat, "ombor": ombor}


def summary_rows(data: dict) -> list[list]:
    s = data["summary"]
    groups = [(s["names"].get(k, f"Kassa {k}"), g) for k, g in s["registers"].items()]
    if len(groups) > 1:
        groups.append(("Barcha kassalar", s["totals"]))
    rows = [["Ko'rsatkich", *[name for name, _ in groups]]]
    rows.append(["Sotuvlar soni", *[g["sales"] for _, g in groups]])
    rows.append(["Sotuv summasi", *[som(g["sales_total"]) for _, g in groups]])
    rows.append(["Qaytarishlar", *[f"{g['returns']} ta · {som(g['returns_total'])}" for _, g in groups]])
    for m in ("cash", "card", "click", "payme", "debt"):
        rows.append([f"  {METHODS[m]} (sof)", *[som(g["methods"][m]["net"]) for _, g in groups]])
    rows.append(["Chegirmalar", *[som(g.get("discount", 0)) for _, g in groups]])
    rows.append(["Sof tushum", *[som(g["net"]) for _, g in groups]])
    rows.append(["Tannarx", *[som(g["cost"]) for _, g in groups]])
    rows.append(["Yalpi foyda", *[som(g["profit"]) for _, g in groups]])
    rows.append(["Tannarxi yo'q qatorlar", *[g["cost_unknown"] for _, g in groups]])
    return rows


def sections(data: dict) -> list[tuple[str, list[str], list[list]]]:
    """(sarlavha, ustunlar, qatorlar): Excel va PDF uchun bir xil."""
    return [
        ("Sotilgan tovarlar", ["Mahsulot", "Soni", "Tushum", "Tannarx", "Foyda"],
         [[r["name"], r["qty"], som(r["revenue"]), som(r["cost"]) if r["cost_known"] else "kiritilmagan",
           som(r["profit"])] for r in data["tovarlar"]]),
        ("Kirimlar", ["Vaqt", "Mahsulot", "Turi", "Soni", "Kelish narxi", "Jami", "Kassa"],
         [[r["vaqt"], r["nom"], r["tur"], r["soni"], som(r["narx"]), som(r["jami"]), r["kassa"]] for r in data["kirim"]]),
        ("Sanoq (inventarizatsiya) farqlari", ["Vaqt", "Mahsulot", "Hisobda", "Sanaldi", "Farq", "Sabab", "Kassa"],
         [[r["vaqt"], r["nom"], r["oldin"], r["sanaldi"], r["farq"], r["sabab"], r["kassa"]] for r in data["sanoq"]]),
        ("Telegram (Mini App) orqali chiqim", ["Vaqt", "Mahsulot", "Soni"],
         [[r["vaqt"], r["nom"], r["soni"]] for r in data["telegram"]]),
        ("Admin paneldagi qoldiq o'zgarishlari", ["Vaqt", "Mahsulot", "Farq"],
         [[r["vaqt"], r["nom"], r["farq"]] for r in data["admin"]]),
        ("Oflayn sotuv ziddiyatlari (qayta sanang)", ["Vaqt", "Mahsulot", "Kassa", "Turi", "Hisobda", "Sotildi"],
         [[r["vaqt"], r["nom"], r["kassa"], r["tur"], r["hisobda"], r["sotildi"]] for r in data["ziddiyat"]]),
        ("Ombor holati (kun oxiri)", ["Mahsulot", "Omborda", "Sotuvga ochiq", "O'rt. tannarx", "Qiymati", "Holat"],
         [[r["nom"], r["fizik"], r["sotuvga"], som(r["tannarx"]), som(r["qiymat"]), r["holat"]] for r in data["ombor"]]),
    ]


def to_xlsx(data: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    head_fill, head_font = PatternFill("solid", fgColor="183B32"), Font(bold=True, color="FFFFFF")

    def sheet(ws, title: str, header: list, rows: list[list]) -> None:
        ws.append([title]); ws["A1"].font = Font(bold=True, size=13)
        ws.append(header)
        for c in ws[2]:
            c.fill, c.font, c.alignment = head_fill, head_font, Alignment(vertical="center")
        for r in rows:
            ws.append(r)
        if not rows:
            ws.append(["Bu kunda yozuv yo'q"])
        ws.freeze_panes = "A3"
        for i, col in enumerate(zip(*([header] + rows)) if rows else [[h] for h in header], start=1):
            ws.column_dimensions[get_column_letter(i)].width = min(45, max(10, *(len(str(v)) + 2 for v in col)))

    first = wb.active
    first.title = "Umumiy"
    rows = summary_rows(data)
    sheet(first, f"ASMO kunlik hisobot — {data['day'].strftime('%d.%m.%Y')}", rows[0], rows[1:])
    for title, header, body in sections(data):
        sheet(wb.create_sheet(title[:31].replace("(", "").replace(")", "")), title, header, body)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(data: dict) -> bytes:
    from fpdf import FPDF

    pdf = FPDF(orientation="L", format="A4")
    pdf.set_auto_page_break(True, margin=12)
    regular, bold = FONT_DIR / "DejaVuSans.ttf", FONT_DIR / "DejaVuSans-Bold.ttf"
    if regular.exists():
        pdf.add_font("DejaVu", "", str(regular))
        pdf.add_font("DejaVu", "B", str(bold if bold.exists() else regular))
        family, fix = "DejaVu", (lambda t: str(t))
    else:   # shrift topilmasa: lotincha harflar bilan (kirill so'zlar "?" bo'ladi)
        family, fix = "Helvetica", (lambda t: str(t).replace("‘", "'").replace("’", "'").encode("latin-1", "replace").decode("latin-1"))
    pdf.add_page()
    pdf.set_font(family, "B", 15)
    pdf.cell(0, 10, fix(f"ASMO kunlik hisobot — {data['day'].strftime('%d.%m.%Y')}"), new_x="LMARGIN", new_y="NEXT")

    def table(title: str, header: list, rows: list[list]) -> None:
        pdf.set_font(family, "B", 11)
        pdf.ln(3)
        pdf.cell(0, 8, fix(title), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(family, "", 8.5)
        if not rows:
            pdf.cell(0, 6, fix("Bu kunda yozuv yo'q"), new_x="LMARGIN", new_y="NEXT")
            return
        with pdf.table(first_row_as_headings=True, line_height=5.5) as t:
            for r in [header] + rows:
                row = t.row()
                for v in r:
                    row.cell(fix("" if v is None else v))

    rows = summary_rows(data)
    table("Umumiy", rows[0], rows[1:])
    for title, header, body in sections(data):
        table(title, header, body)
    return bytes(pdf.output())


def report_ids() -> list[int]:
    out = []
    for part in os.getenv("HISOBOT_IDLAR", "").replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


def report_time() -> tuple[int, int]:
    raw = os.getenv("HISOBOT_VAQT", "22:00").strip()
    try:
        h, m = (int(x) for x in raw.split(":", 1))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except ValueError:
        pass
    log.warning("HISOBOT_VAQT noto'g'ri (%r): 22:00 ishlatiladi", raw)
    return 22, 0


async def daily_report_loop(db: sqlite3.Connection,
                            send: Callable[[int, bytes, str, str], Awaitable[None]]) -> None:
    """Har daqiqa tekshiradi: belgilangan vaqt o'tgan va bugungi hisobot yuborilmagan bo'lsa yuboradi.
    Agent kechasi o'chiq bo'lib qolgan bo'lsa, kechagi yuborilmagan hisobotni ham yuboradi."""
    warned = False
    while True:
        try:
            ids = report_ids()
            if not ids:
                if not warned:
                    log.info("Kunlik hisobot o'chiq: .env da HISOBOT_IDLAR yo'q")
                    warned = True
            else:
                now = datetime.now(SHOP_TIMEZONE)
                h, m = report_time()
                today = now.date()
                due = []
                started = db.execute("SELECT 1 FROM daily_reports LIMIT 1").fetchone()
                yesterday = today - timedelta(days=1)
                if started and not db.execute("SELECT 1 FROM daily_reports WHERE day=?",
                                              (yesterday.isoformat(),)).fetchone():
                    due.append(yesterday)
                if (now.hour, now.minute) >= (h, m) and not db.execute(
                        "SELECT 1 FROM daily_reports WHERE day=?", (today.isoformat(),)).fetchone():
                    due.append(today)
                for day in due:
                    data = await asyncio.to_thread(collect, db, day)
                    xlsx = await asyncio.to_thread(to_xlsx, data)
                    pdf = await asyncio.to_thread(to_pdf, data)
                    t = data["summary"]["totals"]
                    caption = (f"📊 Kunlik hisobot {day.strftime('%d.%m.%Y')}\n"
                               f"Sotuv: {t['sales']} ta, sof tushum {som(t['net'])}\nYalpi foyda: {som(t['profit'])}"
                               + (f"\n⚠️ Oflayn ziddiyatlar: {len(data['ziddiyat'])} ta" if data["ziddiyat"] else ""))
                    name = f"hisobot-{day.isoformat()}"
                    sent = 0
                    for chat_id in ids:
                        try:
                            await send(chat_id, xlsx, name + ".xlsx", caption)
                            await send(chat_id, pdf, name + ".pdf", "")
                            sent += 1
                        except Exception:
                            log.exception("Kunlik hisobot %s ga yuborilmadi", chat_id)
                    if sent:
                        with db:
                            db.execute("INSERT OR REPLACE INTO daily_reports VALUES (?, ?)",
                                       (day.isoformat(), int(time.time())))
        except Exception:
            log.exception("Kunlik hisobot xatosi")
        await asyncio.sleep(60)


if __name__ == "__main__":   # qo'lda: python -m bot.kunlik [YYYY-MM-DD]
    from .store import Store
    d = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(SHOP_TIMEZONE).date()
    db_path = Path(os.getenv("DB_PATH", "data/agent.db"))
    st = Store(db_path)
    info = collect(st.db, d)
    out = db_path.parent
    (out / f"kunlik-{d}.xlsx").write_bytes(to_xlsx(info))
    (out / f"kunlik-{d}.pdf").write_bytes(to_pdf(info))
    print(f"{out}/kunlik-{d}.xlsx va .pdf yozildi")
