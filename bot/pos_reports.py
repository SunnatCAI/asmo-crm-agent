"""Reporting on confirmed register receipts and returns."""
import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .inventory import DEBT_PAY_METHODS, PAYMENT_METHODS, line_amount

SHOP_TIMEZONE = ZoneInfo("Asia/Tashkent")


def report_totals() -> dict:
    return {"sales": 0, "returns": 0, "sales_total": 0, "returns_total": 0, "net": 0, "discount": 0,
            "cost": 0, "profit": 0, "cost_unknown": 0,   # tannarx, yalpi foyda, tannarxi kiritilmagan qatorlar
            "methods": {method: {"sales": 0, "returns": 0, "net": 0} for method in PAYMENT_METHODS}}


def day_bounds(start: date, end: date) -> tuple[int, int]:
    first = int(datetime.combine(start, time.min, SHOP_TIMEZONE).timestamp())
    stop = int(datetime.combine(end + timedelta(days=1), time.min, SHOP_TIMEZONE).timestamp())
    return first, stop


def receipts_between(db, first: int, stop: int, register: int = 0) -> list[tuple[str, dict]]:
    rows = db.execute("""
        SELECT 'sale', receipt FROM register_receipts
        WHERE (?=0 OR register_id=?) AND json_extract(receipt, '$.created_at') BETWEEN ? AND ?
        UNION ALL
        SELECT 'return', receipt FROM register_returns
        WHERE (?=0 OR json_extract(receipt, '$.register')=?)
          AND json_extract(receipt, '$.created_at') BETWEEN ? AND ?
        """, (register, register, first, stop - 1, register, register, first, stop - 1))
    return [(kind, json.loads(payload)) for kind, payload in rows]


def add_receipt(group: dict, kind: str, receipt: dict) -> None:
    sales = kind == "sale"
    key = "sales" if sales else "returns"
    factor = 1 if sales else -1
    group[key] += 1
    group[key + "_total"] += receipt["total"]
    group["net"] += factor * receipt["total"]
    if sales:
        group["discount"] += receipt.get("discount", 0)
    for method, amount in receipt.get("payments", {"cash": receipt["total"]}).items():
        group["methods"][method][key] += amount
        group["methods"][method]["net"] += factor * amount
    for item in receipt["items"]:
        if item.get("cost") is None:
            group["cost_unknown"] += 1
            continue
        group["cost"] += factor * item["qty"] * item["cost"]
        group["profit"] += factor * (line_amount(item) - item["qty"] * item["cost"])


def register_report(db, start: date, end: date, register: int) -> dict:
    first, stop = day_bounds(start, end)
    names = dict(db.execute("SELECT id, name FROM registers"))
    active = [i for (i,) in db.execute("SELECT id FROM registers WHERE active=1 ORDER BY id")]
    rows = receipts_between(db, first, stop, register)
    seen = sorted({r["register"] for _, r in rows} | set(active))
    groups = {str(number): report_totals() for number in seen if register in (0, number)}
    totals = report_totals()
    for kind, receipt in rows:
        for group in (groups[str(receipt["register"])], totals):
            add_receipt(group, kind, receipt)
    undated, = db.execute("""
        SELECT COUNT(*) FROM register_receipts WHERE (?=0 OR register_id=?)
        AND json_extract(receipt, '$.created_at') IS NULL
        """, (register, register)).fetchone()
    return {"start": start.isoformat(), "end": end.isoformat(), "registers": groups, "totals": totals,
            "names": {str(k): v for k, v in names.items()}, "undated_receipts": undated}


def shift_totals(db, register: int, shift_id: int, first: int, stop: int, opening_cash: int) -> dict:
    """Smena (X/Z) hisobi: sotuv/qaytarish, inkassatsiya, nasiya to'lovlari va kassada bo'lishi kerak naqd."""
    group = report_totals()
    for kind, receipt in receipts_between(db, first, stop, register):
        add_receipt(group, kind, receipt)
    cash = dict(db.execute("SELECT kind, SUM(amount) FROM cash_operations WHERE shift_id=? GROUP BY kind", (shift_id,)))
    operations = [{"kind": k, "amount": a, "note": n, "created_at": t} for k, a, n, t in db.execute(
        "SELECT kind, amount, note, created_at FROM cash_operations WHERE shift_id=? ORDER BY created_at", (shift_id,))]
    debt_paid = {m: 0 for m in DEBT_PAY_METHODS}
    for method, amount in db.execute(
            "SELECT method, -SUM(amount) FROM debt_entries WHERE request_id LIKE 'pay:%' AND register_id=? "
            "AND created_at BETWEEN ? AND ? GROUP BY method", (register, first, stop - 1)):
        debt_paid[method] = amount
    cash_in, cash_out = cash.get("in", 0), cash.get("out", 0)
    expected = opening_cash + group["methods"]["cash"]["net"] + debt_paid["cash"] + cash_in - cash_out
    return {**group, "cash_in": cash_in, "cash_out": cash_out, "cash_operations": operations,
            "debt_paid": debt_paid, "expected_cash": expected}
