"""Tahlil hisobotlari (YesPOS: ABC/XYZ tahlil, toifalar bo'yicha savdo, sana bo'yicha qoldiq).

ABC: tovarlar tushum bo'yicha kamayish tartibida; jami tushumning 80% gacha = A, 95% gacha = B, qolgani C.
XYZ: haftalik sotilgan soni qanchalik barqaror (variatsiya koeffitsienti): 10% gacha X, 25% gacha Y, undan ko'p Z.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta

from .inventory import line_amount
from .pos_reports import SHOP_TIMEZONE, day_bounds, receipts_between


def sold_products(db, first: int, stop: int) -> dict[int, dict]:
    """Davr ichida sotilgan tovarlar (qaytarishlar ayrilgan) va haftalar bo'yicha soni."""
    sold = defaultdict(lambda: {"name": "", "qty": 0, "revenue": 0, "cost": 0, "cost_known": True,
                                "weeks": defaultdict(int)})
    for kind, receipt in receipts_between(db, first, stop):
        factor = 1 if kind == "sale" else -1
        week = (receipt.get("created_at", first) - first) // (7 * 86400)
        for item in receipt["items"]:
            row = sold[item["id"]]
            row["name"] = item["name"]
            row["qty"] += factor * item["qty"]
            row["revenue"] += factor * line_amount(item)
            row["weeks"][week] += factor * item["qty"]
            if item.get("cost") is None:
                row["cost_known"] = False
            else:
                row["cost"] += factor * item["qty"] * item["cost"]
    return sold


def analysis(db, start: date, end: date) -> dict:
    first, stop = day_bounds(start, end)
    sold = sold_products(db, first, stop)
    categories = dict(db.execute("SELECT id, COALESCE(NULLIF(kategoriya, ''), 'Boshqa') FROM products"))
    names = dict(db.execute("SELECT id, name FROM products"))
    weeks = max(1, math.ceil((stop - first) / (7 * 86400)))

    rows = []
    for pid, r in sold.items():
        if r["qty"] <= 0 and r["revenue"] <= 0:
            continue
        series = [r["weeks"].get(i, 0) for i in range(weeks)]
        mean = sum(series) / weeks
        cv = math.sqrt(sum((x - mean) ** 2 for x in series) / weeks) / mean if mean > 0 else None
        rows.append({"id": pid, "name": names.get(pid, r["name"]), "category": categories.get(pid, "Boshqa"),
                     "qty": r["qty"], "revenue": r["revenue"],
                     "profit": r["revenue"] - r["cost"] if r["cost_known"] else None,
                     "cv": None if cv is None else round(cv * 100, 1)})
    rows.sort(key=lambda r: -r["revenue"])
    total = sum(max(r["revenue"], 0) for r in rows)
    running = 0
    for r in rows:
        share_before = running / total if total else 1
        running += max(r["revenue"], 0)
        r["share"] = round(100 * max(r["revenue"], 0) / total, 2) if total else 0
        # Tovar o'zi chegarani kesib o'tsa ham yuqoriroq sinfda qoladi (eng katta tovar har doim A)
        r["abc"] = "A" if share_before < 0.80 else "B" if share_before < 0.95 else "C"
        r["xyz"] = None if r["cv"] is None or weeks < 2 else "X" if r["cv"] <= 10 else "Y" if r["cv"] <= 25 else "Z"

    # Umuman sotilmagan (qoldig'i bor) tovarlar: turib qolgan mol
    sold_ids = {r["id"] for r in rows}
    idle = [{"id": pid, "name": name, "stock": qty, "value": qty * cost if cost is not None else None}
            for pid, name, qty, cost in db.execute(
                "SELECT p.id, p.name, i.quantity, i.avg_cost FROM inventory i JOIN products p ON p.id=i.product_id "
                "WHERE p.active=1 AND i.quantity>0 ORDER BY i.quantity DESC")
            if pid not in sold_ids]

    by_category = defaultdict(lambda: {"qty": 0, "revenue": 0, "profit": 0, "profit_known": True, "products": 0})
    for r in rows:
        c = by_category[r["category"]]
        c["qty"] += r["qty"]
        c["revenue"] += r["revenue"]
        c["products"] += 1
        if r["profit"] is None:
            c["profit_known"] = False
        else:
            c["profit"] += r["profit"]
    category_rows = sorted(({"category": k, **v, "profit": v["profit"] if v["profit_known"] else None,
                             "share": round(100 * v["revenue"] / total, 1) if total else 0}
                            for k, v in by_category.items()), key=lambda c: -c["revenue"])
    for c in category_rows:
        c.pop("profit_known")
    summary = {cls: {"count": sum(1 for r in rows if r["abc"] == cls),
                     "revenue": sum(r["revenue"] for r in rows if r["abc"] == cls)} for cls in "ABC"}
    return {"start": start.isoformat(), "end": end.isoformat(), "weeks": weeks, "total": total,
            "products": rows, "summary": summary, "categories": category_rows, "idle": idle}


def stock_on(db, day: date) -> dict:
    """Kun oxiridagi qoldiq: hozirgi qoldiqdan o'sha kundan keyingi harakatlar ayiriladi."""
    _, stop = day_bounds(day, day)
    if stop > datetime.now(SHOP_TIMEZONE).timestamp() + 86400:
        raise ValueError("Kelajakdagi sana uchun qoldiq yo'q")
    after = dict(db.execute("SELECT product_id, SUM(delta) FROM inventory_movements WHERE created_at>=? "
                            "GROUP BY product_id", (stop,)))
    rows = []
    for pid, name, qty, cost, price in db.execute(
            "SELECT p.id, p.name, i.quantity, "
            "(SELECT h.cost FROM inventory_cost_history h WHERE h.product_id=p.id AND h.created_at<? "
            " ORDER BY h.created_at DESC, h.id DESC LIMIT 1), "
            "CASE WHEN c.id IS NULL THEN p.price ELSE c.previous_price END "
            "FROM inventory i JOIN products p ON p.id=i.product_id "
            "LEFT JOIN catalog_price_changes c ON c.id=(SELECT c2.id FROM catalog_price_changes c2 "
            " WHERE c2.product_id=p.id AND c2.created_at>=? ORDER BY c2.created_at, c2.id LIMIT 1) "
            "ORDER BY p.name COLLATE NOCASE", (stop, stop)):
        then = qty - after.get(pid, 0)
        if then:
            rows.append({"id": pid, "name": name, "qty": then,
                         "cost_value": then * cost if cost is not None else None,
                         "price_value": then * price if price is not None else None})
    return {"day": day.isoformat(), "products": rows,
            "qty": sum(r["qty"] for r in rows),
            "cost_value": sum(r["cost_value"] or 0 for r in rows),
            "price_value": sum(r["price_value"] or 0 for r in rows),
            "missing_cost": sum(r["cost_value"] is None for r in rows),
            "missing_price": sum(r["price_value"] is None for r in rows)}
