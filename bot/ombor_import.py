"""Ombor qoldig'ini Excel orqali bir yo'la kiritish (kirim, kelish narxi bilan).

  python -m bot.ombor_import --shablon /data/ombor-shablon.xlsx   # hamma mahsulot ro'yxati: to'ldirish uchun
  python -m bot.ombor_import --tekshir /data/ombor-shablon.xlsx   # faqat ko'rib chiqish, hech narsa yozilmaydi
  python -m bot.ombor_import --yukla   /data/ombor-shablon.xlsx   # kirimlarni omborga yozish

Har shablonning o'z raqami bor (`Shablon` varag'i). Bir shablondagi har mahsulot kirimi faqat bir marta yoziladi:
fayl xato bilan ikki marta yuklansa, qoldiq ikki barobar bo'lmaydi. Yangi tovar kelganda yangi shablon oling.
"""
from __future__ import annotations

import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from .inventory import Inventory, StockError
from .katalog import fmt_raqam
from .store import Store

SHEET = "Ombor"
META_SHEET = "Shablon"
HEADER = ["ID", "Raqam", "Mahsulot", "Bo'lim", "Sotuv narxi", "Hozir omborda",
          "Kirim miqdori", "Kelish narxi (1 dona)"]
COL_ID, COL_QTY, COL_COST = 0, 6, 7
COL_RAQAM, COL_NAME, COL_PRICE = 1, 2, 4
FIRST_ROW = 3   # 1: sarlavha, 2: ustun nomlari


# ---------------- Shablon ----------------
def make_template(store: Store, inv: Inventory, path: Path) -> int:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    qty = dict(store.db.execute("SELECT product_id, quantity FROM inventory"))
    products = sorted(store.catalog.all(), key=lambda p: (p.raqam is None, p.raqam or 0, p.name.lower()))
    sid = time.strftime("%Y%m%d-%H%M%S")

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.append([f"ASMO ombor kirimi · shablon {sid} · faqat sariq ustunlarni to'ldiring"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append(HEADER)
    head_fill, head_font = PatternFill("solid", fgColor="183B32"), Font(bold=True, color="FFFFFF")
    input_fill = PatternFill("solid", fgColor="FFF4C2")
    for c in ws[2]:
        c.fill, c.font = head_fill, head_font
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for p in products:
        ws.append([p.id, fmt_raqam(p.raqam), p.name, p.kategoriya or "",
                   p.price, qty.get(p.id), None, None])
    last = ws.max_row
    for r in range(FIRST_ROW, last + 1):
        ws.cell(r, COL_QTY + 1).fill = input_fill
        ws.cell(r, COL_COST + 1).fill = input_fill
        ws.cell(r, COL_PRICE + 1).number_format = "#,##0"
        ws.cell(r, COL_COST + 1).number_format = "#,##0"
    whole = DataValidation(type="whole", operator="between", formula1="0", formula2="1000000", allow_blank=True,
                           error="Butun son yozing (masalan 10)", errorTitle="Kirim miqdori")
    money = DataValidation(type="whole", operator="between", formula1="0", formula2="1000000000", allow_blank=True,
                           error="So'mda butun son yozing (masalan 16000)", errorTitle="Kelish narxi")
    ws.add_data_validation(whole)
    ws.add_data_validation(money)
    whole.add(f"G{FIRST_ROW}:G{last}")
    money.add(f"H{FIRST_ROW}:H{last}")
    for col, width in zip("ABCDEFGH", (7, 8, 48, 20, 13, 10, 11, 14)):
        ws.column_dimensions[col].width = width
    ws.column_dimensions["A"].hidden = True   # ID: tizim uchun, o'chirmang
    ws.freeze_panes = "D3"
    ws.auto_filter.ref = f"A2:H{last}"

    meta = wb.create_sheet(META_SHEET)
    for row in (["Shablon raqami", sid],
                ["Yaratilgan", time.strftime("%d.%m.%Y %H:%M")],
                ["Mahsulotlar", len(products)],
                [],
                ["Qanday to'ldiriladi"],
                ["1. «Kirim miqdori»: shu safar omborga qo'shiladigan dona (bo'sh yoki 0 = o'zgarmaydi)."],
                ["2. «Kelish narxi»: 1 dona uchun to'lagan narxingiz, so'mda. Foyda shundan hisoblanadi."],
                ["3. Qatorlarni o'chirmang, tartibini va boshqa ustunlarni o'zgartirmang."],
                ["4. Fayl bir marta yuklanadi. Yangi tovar kelganda yangi shablon oling."],
                ["5. Kirim qo'shiladi: «Hozir omborda» 5 bo'lsa va 3 yozsangiz, 8 bo'ladi."]):
        meta.append(row)
    meta["A1"].font = meta["A5"].font = Font(bold=True)
    meta.column_dimensions["A"].width = 90
    meta.column_dimensions["B"].width = 20
    wb.save(path)
    return len(products)


# ---------------- O'qish va tekshirish ----------------
@dataclass
class Line:
    row: int
    pid: int
    name: str
    qty: int
    cost: int | None


@dataclass
class Parsed:
    sid: str
    lines: list[Line] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def number(value) -> int | None:
    """Excel katagi -> butun son. '16 000', '16.000', '16,000 so'm', 16000.0 -> 16000. Bo'sh -> None."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError
    if isinstance(value, (int, float)):
        if value != int(value):
            raise ValueError
        return int(value)
    text = re.sub(r"(?i)\s*(so['‘’`]?m|сум|dona)\s*$", "", str(value).strip())
    if not text:
        return None
    if not re.fullmatch(r"\d{1,3}([ ., ]\d{3})*|\d+", text):
        raise ValueError
    return int(re.sub(r"\D", "", text))


def read(path: Path, store: Store) -> Parsed:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    if SHEET not in wb.sheetnames or META_SHEET not in wb.sheetnames:
        return Parsed("", errors=[f"Bu ombor shabloni emas: «{SHEET}» va «{META_SHEET}» varaqlari kerak."])
    sid = str(wb[META_SHEET]["B1"].value or "").strip()
    out = Parsed(sid)
    if not re.fullmatch(r"\d{8}-\d{6}", sid):
        out.errors.append("Shablon raqami topilmadi («Shablon» varag'idagi B1 katagini o'zgartirmang).")
        return out
    ws = wb[SHEET]
    seen: dict[int, int] = {}
    for r, row in enumerate(ws.iter_rows(min_row=FIRST_ROW, values_only=True), start=FIRST_ROW):
        row = list(row) + [None] * (len(HEADER) - len(row))
        if all(v in (None, "") for v in row[:len(HEADER)]):
            continue
        name = str(row[COL_NAME] or "").strip()
        try:
            qty = number(row[COL_QTY])
        except ValueError:
            out.errors.append(f"{r}-qator ({name}): kirim miqdori butun son bo'lsin, yozilgan: {row[COL_QTY]!r}")
            continue
        try:
            cost = number(row[COL_COST])
        except ValueError:
            out.errors.append(f"{r}-qator ({name}): kelish narxi son bo'lsin, yozilgan: {row[COL_COST]!r}")
            continue
        if not qty:
            if cost:
                out.warnings.append(f"{r}-qator ({name}): kelish narxi bor, lekin miqdor yo'q — o'tkazib yuborildi")
            continue
        if qty < 0 or qty > 1_000_000:
            out.errors.append(f"{r}-qator ({name}): kirim miqdori 1 dan 1 000 000 gacha bo'lsin")
            continue
        try:
            pid = number(row[COL_ID])
        except ValueError:
            pid = None
        p = store.catalog.get(pid) if pid else None
        if p is None:
            out.errors.append(f"{r}-qator ({name}): mahsulot katalogda topilmadi (ID ustuni o'zgarganmi?)")
            continue
        if name and name != p.name:
            out.warnings.append(f"{r}-qator: nomi o'zgargan («{name}» → katalogda «{p.name}»), ID bo'yicha yoziladi")
        if pid in seen:
            out.errors.append(f"{r}-qator ({p.name}): bu mahsulot {seen[pid]}-qatorda ham bor, bittasini qoldiring")
            continue
        seen[pid] = r
        if cost is None:
            out.warnings.append(f"{r}-qator ({p.name}): kelish narxi yo'q — bu kirim foyda hisobiga kirmaydi")
        elif p.price and cost > p.price:
            out.warnings.append(f"{r}-qator ({p.name}): kelish narxi {cost:,} sotuv narxidan {p.price:,} "
                                "qimmat — to'g'rimi?".replace(",", " "))
        out.lines.append(Line(r, pid, p.name, qty, cost))
    return out


def request_id(sid: str, pid: int) -> str:
    return f"xlsx:{sid}:{pid}"


# ---------------- Yuklash ----------------
@dataclass
class Result:
    written: list[Line] = field(default_factory=list)
    skipped: list[Line] = field(default_factory=list)   # shu shablondan avval yozilgan (bir xil miqdor)
    failed: list[str] = field(default_factory=list)


def already(store: Store, sid: str, line: Line) -> tuple[int, int] | None:
    return store.db.execute("SELECT product_id, delta FROM inventory_movements WHERE request_id=?",
                            (f"receive:{request_id(sid, line.pid)}",)).fetchone()


def load(store: Store, inv: Inventory, parsed: Parsed) -> Result:
    res = Result()
    for line in parsed.lines:
        prev = already(store, parsed.sid, line)
        if prev is not None:
            if prev == (line.pid, line.qty):
                res.skipped.append(line)
            else:
                res.failed.append(f"{line.row}-qator ({line.name}): shu shablondan avval {prev[1]} dona yozilgan, "
                                  f"endi {line.qty}. Farqni kassadagi «Ombor sanog'i» bilan to'g'rilang.")
            continue
        try:
            inv.receive(line.pid, line.qty, request_id(parsed.sid, line.pid), cost=line.cost)
            res.written.append(line)
        except StockError as exc:
            res.failed.append(f"{line.row}-qator ({line.name}): {exc}")
    return res


def som(n: int | None) -> str:
    return "—" if n is None else f"{n:,}".replace(",", " ")


def summary(parsed: Parsed) -> str:
    qty = sum(x.qty for x in parsed.lines)
    value = sum(x.qty * x.cost for x in parsed.lines if x.cost is not None)
    return (f"Shablon {parsed.sid}: {len(parsed.lines)} mahsulot, jami {qty} dona, "
            f"kelish qiymati {som(value)} so'm")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("--shablon", "--tekshir", "--yukla"):
        print(__doc__)
        return 2
    import os
    mode, path = argv[0], Path(argv[1])
    store = Store(Path(os.getenv("DB_PATH", "data/agent.db")))
    inv = Inventory(store.catalog)
    if mode == "--shablon":
        n = make_template(store, inv, path)
        print(f"Shablon yozildi: {path} ({n} mahsulot)")
        return 0
    parsed = read(path, store)
    for w in parsed.warnings:
        print("⚠️ ", w)
    for e in parsed.errors:
        print("❌", e)
    if parsed.errors:
        print(f"\n{len(parsed.errors)} ta xato: hech narsa yozilmadi. Faylni tuzatib qayta yuboring.")
        return 1
    if not parsed.lines:
        print("Faylda kirim yozilgan qator yo'q.")
        return 1
    print(summary(parsed))
    if mode == "--tekshir":
        for x in parsed.lines:
            print(f"  {x.row:>4}  {x.name[:45]:<45} +{x.qty:<5} {som(x.cost):>10}")
        return 0
    res = load(store, inv, parsed)
    print(f"Yozildi: {len(res.written)} mahsulot, {sum(x.qty for x in res.written)} dona")
    if res.skipped:
        print(f"Avval yozilgani uchun o'tkazildi: {len(res.skipped)} mahsulot")
    for f in res.failed:
        print("❌", f)
    return 1 if res.failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
