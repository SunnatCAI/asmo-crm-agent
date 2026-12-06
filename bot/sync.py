"""Buyurtmalardagi pul maydonlarini Kirim-Chiqim yozuvlaridan avtomatik hisoblaydi.

Xodim Kirim-Chiqim'ga to'lov kiritib, uni buyurtmaga bog'laydi. Har 2 daqiqada:
  Zaklat summasi = shu buyurtmaga bog'langan "Zaklat" kirimlari
  To'langan jami = shu buyurtmaga bog'langan barcha kirimlar (Sotuv, Zaklat, Qoldiq to'lov)
  Qoldiq         = Umumiy summa - To'langan jami (manfiy bo'lmaydi)
Birinchi to'lov tushganda buyurtma "Yangi so'rov / Bog'lanildi / Kelishildi" bosqichida bo'lsa,
"Zaklat olindi" bosqichiga o'tkaziladi.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

from .twenty import Twenty

log = logging.getLogger(__name__)
PAYMENT_CATS = {"SOTUV", "ZAKLAT", "QOLDIQ_TOLOV"}
EARLY_STAGES = {"NEW", "SCREENING", "MEETING"}


def _m(field: dict | None) -> int:
    return int((field or {}).get("amountMicros") or 0)


def _money(micros: int) -> dict:
    return {"amountMicros": micros, "currencyCode": "UZS"}


async def sync_once(tw: Twenty) -> int:
    payments = await tw.list_all("kirimChiqimlar", 'buyurtmaId[is]:NOT_NULL')
    paid: dict[str, int] = defaultdict(int)
    deposit: dict[str, int] = defaultdict(int)
    for p in payments:
        if p.get("turi") != "KIRIM" or p.get("kategoriya") not in PAYMENT_CATS:
            continue
        paid[p["buyurtmaId"]] += _m(p.get("summa"))
        if p.get("kategoriya") == "ZAKLAT":
            deposit[p["buyurtmaId"]] += _m(p.get("summa"))

    changed = 0
    for o in await tw.list_all("opportunities"):
        oid = o["id"]
        total = _m(o.get("amount"))
        want_paid, want_dep = paid.get(oid, 0), deposit.get(oid, 0)
        want_rest = max(total - want_paid, 0)
        patch: dict = {}
        if _m(o.get("tolangan")) != want_paid:
            patch["tolangan"] = _money(want_paid)
        if _m(o.get("zaklat")) != want_dep:
            patch["zaklat"] = _money(want_dep)
        if _m(o.get("qoldiq")) != want_rest:
            patch["qoldiq"] = _money(want_rest)
        if want_paid > 0 and o.get("stage") in EARLY_STAGES:
            patch["stage"] = "PROPOSAL"
        if patch:
            await tw.request("PATCH", f"/rest/opportunities/{oid}", patch)
            changed += 1
            log.info("Buyurtma yangilandi: %s %s", o.get("name"), list(patch))
    return changed


async def sync_loop(tw: Twenty, every_s: int = 120) -> None:
    while True:
        try:
            await sync_once(tw)
        except Exception:  # noqa: BLE001
            log.exception("To'lovlarni hisoblashda xato")
        await asyncio.sleep(every_s)
