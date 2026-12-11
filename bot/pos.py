"""Local register service. Run separately so an Internet outage does not stop it."""
from __future__ import annotations

import hashlib
import hmac
import io
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import qrcode
from aiohttp import web
from PIL import Image, ImageOps
from qrcode.image.svg import SvgPathImage

from .delivery import Delivery
from .inventory import PAYMENT_METHODS, Inventory, StockError, password_ok
from .pos_reports import SHOP_TIMEZONE, day_bounds, register_report
from .store import Store
from .suppliers import Suppliers
from .tahlil import analysis, stock_on
from .warehouse_docs import WarehouseDocuments

WEB = Path(__file__).resolve().parent.parent / "web"


def integer(value, minimum: int, maximum: int, label: str) -> int:
    raw = str(value)
    if not re.fullmatch(r"[0-9]{1,15}", raw) or not minimum <= int(raw) <= maximum:
        raise ValueError(f"{label} noto‘g‘ri")
    return int(raw)


def operation_id(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Amal raqami noto‘g‘ri")
    return value


def payment_amounts(payments) -> dict[str, int]:
    if not isinstance(payments, dict) or payments.keys() - PAYMENT_METHODS:
        raise ValueError("To‘lov usuli noto‘g‘ri")
    return {method: integer(amount, 1, 99_900_000_000_000, "To‘lov summasi")
            for method, amount in payments.items()}


def optional_money(value, label: str) -> int | None:
    """Bo'sh bo'lsa None (masalan kelish narxi kiritilmagan)."""
    if value is None or str(value).strip() == "":
        return None
    return integer(str(value).strip(), 0, 1_000_000_000, label)


def expiry_date(value) -> str | None:
    """Yaroqlilik muddati (YYYY-MM-DD) yoki None."""
    if value in (None, ""):
        return None
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        raise ValueError("Yaroqlilik muddati sanasi noto‘g‘ri") from None
    if not 2000 <= day.year <= 2100:
        raise ValueError("Yaroqlilik muddati sanasi noto‘g‘ri")
    return day.isoformat()


def phone_number(value) -> str:
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    if len(digits) == 9:
        digits = "998" + digits
    if not re.fullmatch(r"[0-9]{12}", digits):
        raise ValueError("Telefon raqamini to‘liq yozing (masalan 90 123 45 67)")
    return digits


def customer_info(value) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Mijoz ma’lumoti noto‘g‘ri")
    name = " ".join(str(value.get("name", "")).split())
    if not 2 <= len(name) <= 60:
        raise ValueError("Mijoz ismini yozing")
    return {"name": name, "phone": phone_number(value.get("phone"))}


def note_text(value, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def jpeg(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.width * source.height > 25_000_000:
                raise ValueError("Rasm juda katta")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1600, 1600))
            output = io.BytesIO()
            image.save(output, "JPEG", quality=88)
            return output.getvalue()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Rasmni o‘qib bo‘lmadi") from exc


def create_app(path: Path, secret: str) -> web.Application:
    if len(secret) < 16:
        raise ValueError("POS_PASSWORD kamida 16 belgidan iborat bo‘lishi kerak")
    store = Store(path)
    stock = Inventory(store.catalog)
    suppliers = Suppliers(stock)
    warehouse = WarehouseDocuments(stock, suppliers)
    delivery = Delivery(stock, Path(os.getenv("BTS_TARIFF_PATH", str(path.parent / "bts-tariffs.json"))))
    verified: dict[tuple[int, str], float] = {}   # (kassa, parol xeshi) -> muddati: scrypt har so'rovda sekin
    staff_verified: dict[tuple[int, str, str], float] = {}
    login_failures: dict[str, tuple[float, int]] = {}
    staff_login = re.compile(r"[a-z0-9][a-z0-9_.-]{2,39}")
    cashier_get = frozenset({"registers", "products", "lookup", "receipts", "receipt/last",
                             "shift", "customers", "debts", "delivery/points"})
    cashier_post = frozenset({"sale", "shift/open", "shift/close", "deleted", "debts/pay", "delivery/quote"})

    def authenticate(request) -> tuple[int | None, bool]:
        """(kassa raqami, adminmi). Bosh parol (POS_PASSWORD) = admin: istalgan kassa va kassalarni boshqarish.
        Kassaning o'z paroli = faqat shu kassa nomidan ishlash."""
        supplied = request.headers.get("Authorization", "")
        password = supplied.removeprefix("Bearer ") if supplied.startswith("Bearer ") else ""
        raw = request.headers.get("X-Register", "")
        register = int(raw) if raw.isascii() and raw.isdecimal() and len(raw) <= 6 else None
        if password and hmac.compare_digest(password.encode(), secret.encode()):
            return register, True
        if register is None or not password or stock.staff_required(register):
            return None, False
        key = (register, hashlib.sha256(password.encode()).hexdigest())
        now = time.monotonic()
        if verified.get(key, 0) > now:
            return register, False
        if stock.check_register_password(register, password):
            verified[key] = now + 600
            return register, False
        return None, False

    def authenticate_staff(request, login: str) -> dict | None:
        raw = request.headers.get("X-Register", "")
        authorization = request.headers.get("Authorization", "")
        password = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
        if not re.fullmatch(r"[0-9]{1,6}", raw) or not staff_login.fullmatch(login) or not 6 <= len(password) <= 100:
            return None
        record = store.db.execute(
            "SELECT s.id, s.name, s.pw_hash, s.max_discount, s.can_return, s.register_id "
            "FROM pos_staff s JOIN registers r ON r.id=s.register_id "
            "WHERE s.login=? AND s.register_id=? AND s.active=1 AND r.active=1", (login, int(raw))
        ).fetchone()
        now = time.monotonic()
        if record:
            pid, name, stored, limit, can_return, register = record
            key = (pid, stored, hashlib.sha256(password.encode()).hexdigest())
            if staff_verified.get(key, 0) > now:
                return dict(id=pid, name=name, register=register, max_discount=limit, can_return=bool(can_return))
        peer = request.remote or ""
        start, count = login_failures.get(peer, (now, 0))
        if now - start >= 60:
            start, count = now, 0
        if count >= 10:
            raise web.HTTPTooManyRequests(text="Juda ko‘p urinish. Bir daqiqa kuting.")
        if not record or not password_ok(password, stored):
            if len(login_failures) >= 2048:
                login_failures.pop(next(iter(login_failures)))
            login_failures[peer] = (start, count + 1)
            return None
        if len(staff_verified) >= 512:
            staff_verified.pop(next(iter(staff_verified)))
        staff_verified[key] = now + 600
        return dict(id=pid, name=name, register=register, max_discount=limit, can_return=bool(can_return))

    def staff_allowed(request, staff: dict) -> bool:
        route = request.path.removeprefix("/api/")
        if request.method in {"GET", "HEAD"}:
            return route in cashier_get or re.fullmatch(
                r"(?:receipt/[a-f0-9]{32}|debts/[0-9]{9,12}|products/[0-9]+/(?:qr|photo))", route
            ) is not None
        if request.method == "POST":
            return route in cashier_post or (
                staff["can_return"] and re.fullmatch(r"receipt/[a-f0-9]{32}/return", route) is not None
            )
        return False

    def staff_actor(request):
        staff = request["staff"]
        return {"id": staff["id"], "name": staff["name"]} if staff else None

    def visible_receipt(request, receipt):
        if request["staff"] and receipt:
            for item in receipt["items"]:
                item.pop("cost", None)
        return receipt

    def visible_shift(request, report):
        if request["staff"] and report:
            report.pop("profit", None)
            report.pop("cost", None)
        return report

    def own_register(request, value) -> int:
        """Amal qaysi kassa nomidan: kassir faqat o'z kassasidan, admin istalganidan."""
        register = stock.require_register(integer(value, 1, 999_999, "Kassa"))
        if not request["admin"] and register != request["register"]:
            raise web.HTTPForbidden(text="Bu kassa paroli boshqa kassa uchun")
        return register

    @web.middleware
    async def auth(request, handler):
        if request.path.startswith("/api/"):
            login = request.headers.get("X-Staff", "").lower()
            try:
                staff = authenticate_staff(request, login) if login else None
            except web.HTTPTooManyRequests as exc:
                return web.json_response({"error": exc.text}, status=429)
            register, admin = ((staff["register"], False) if staff else (None, False)) if login else authenticate(request)
            if register is None and not admin:
                return web.json_response({"error": "Kassa, login yoki parol noto‘g‘ri"}, status=401)
            if staff and not staff_allowed(request, staff):
                return web.json_response({"error": "Bu amalga xodim uchun ruxsat berilmagan"}, status=403)
            request["register"], request["admin"] = register, admin
            request["staff"] = staff
        try:
            response = await handler(request)
        except StockError as exc:
            response = web.json_response({"error": str(exc)}, status=409)
        except (ValueError, TypeError, KeyError) as exc:
            response = web.json_response(
                {"error": str(exc) if isinstance(exc, ValueError) else "So‘rov ma’lumoti noto‘g‘ri"}, status=400
            )
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        return response

    async def index(request):
        return web.FileResponse(WEB / "pos.html")

    async def products(request):
        result = [stock.product(p) for p in store.catalog.all()]
        if request["staff"]:
            for product in result:
                product.pop("avg_cost", None)
        return web.json_response({"products": result})

    async def find(request):
        product = stock.lookup(request.query.get("code", "").strip())
        if product is None:
            return web.json_response({"error": "Kod bo‘yicha mahsulot topilmadi"}, status=404)
        if request["staff"]:
            product.pop("avg_cost", None)
        return web.json_response(product)

    def category_name(value: str) -> str:
        if not isinstance(value, str) or len(value) > 80:
            raise ValueError("Kategoriya nomi 80 belgidan oshmasin")
        return " ".join(value.split())

    def mxik_code(value: str) -> str:
        if not isinstance(value, str) or (value.strip() and not re.fullmatch(r"[0-9]{17}", value.strip())):
            raise ValueError("MXIK kodi 17 ta raqamdan iborat (tasnif.soliq.uz)")
        return value.strip()

    async def add_product(request):
        fields = {}
        photo = None
        reader = await request.multipart()
        async for part in reader:
            if part.name == "photo":
                content = bytearray()
                while chunk := await part.read_chunk():
                    content.extend(chunk)
                    if len(content) > 10_000_000:
                        raise ValueError("Rasm 10 MB dan oshmasin")
                photo = jpeg(content)
            elif part.name in {"name", "price", "quantity", "weight_g", "barcode", "cost", "category", "mxik"}:
                value = await part.read_chunk(8192)
                if not part.at_eof() or len(value) > 2048:
                    raise ValueError("Mahsulot maydoni juda uzun")
                fields[part.name] = value.decode().strip()
        name = fields.get("name", "")
        barcode = fields.get("barcode", "")
        if not name or len(name) > 120 or len(barcode) > 500 or photo is None:
            raise ValueError("Mahsulot nomi va rasmni tekshiring")
        result = stock.add_product(
            name, integer(fields.get("price"), 0, 1_000_000_000, "Narx"),
            integer(fields.get("quantity", "0"), 0, 1_000_000, "Qoldiq"),
            integer(fields.get("weight_g", "0") or "0", 0, 10_000_000, "Vazn"), barcode, photo,
            cost=optional_money(fields.get("cost"), "Kelish narxi"), register=request["register"],
            category=category_name(fields.get("category", "")), mxik=mxik_code(fields.get("mxik", "")),
        )
        return web.json_response(result, status=201)

    def placeholder_photo(name: str) -> bytes:
        """Kirim ichidan tez yaratilgan tovar uchun vaqtinchalik rasm (keyin tovar kartasida almashtiriladi)."""
        from PIL import ImageDraw
        image = Image.new("RGB", (800, 800), (236, 240, 245))
        draw = ImageDraw.Draw(image)
        words, line, lines = name.split(), "", []
        for word in words:
            if len(line) + len(word) > 18 and line:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        lines.append(line)
        text = "\n".join(lines[:6])
        draw.multiline_text((400, 400), text, fill=(60, 72, 88), anchor="mm", align="center",
                            font_size=56, spacing=12)
        output = io.BytesIO()
        image.save(output, "JPEG", quality=85)
        return output.getvalue()

    async def quick_product(request):
        """Kirim hujjati ichidan yangi tovar (YesPOS: Qabul qilish → «+»). Qoldiq 0: miqdor faqat
        hujjat tasdiqlanganda omborga kiradi."""
        body = await request.json()
        name = body.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ValueError("Tovar nomini yozing")
        name = " ".join(name.split())
        barcode = body.get("barcode") or ""
        if not isinstance(barcode, str) or len(barcode) > 500:
            raise ValueError("Shtrix-kod noto‘g‘ri")
        mxik = mxik_code(str(body.get("mxik") or ""))
        product = stock.add_product(
            name, integer(body.get("price") or 0, 0, 1_000_000_000, "Narx"), 0, 0, barcode.strip(),
            placeholder_photo(name), register=request["register"],
            category=category_name(body.get("category") or ""), mxik=mxik)
        card = {"unit": body.get("unit") or "dona", "supplier_id": body.get("supplier_id")}
        if card["unit"] != "dona" or card["supplier_id"]:
            product = stock.edit_product(product["id"], name, product["price"] or 0, 0, barcode.strip(), mxik or None,
                                         card=product_card(card, mxik))
        return web.json_response(product, status=201)

    async def cost_calcs(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        if store.catalog.get(pid) is None:
            raise web.HTTPNotFound()
        return web.json_response({"calcs": stock.cost_calcs(pid)})

    async def receive(request):
        body = await request.json()
        product = stock.receive(
            integer(body["id"], 1, 999_999_999_999, "Mahsulot raqami"),
            integer(body["qty"], 1, 1_000_000, "Miqdor"), operation_id(body["request_id"]),
            register=request["register"], cost=optional_money(body.get("cost"), "Kelish narxi"),
            expires_on=expiry_date(body.get("expires")),
        )
        return web.json_response(product)

    async def edit_product(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        body = await request.json()
        name, barcode = body.get("name"), body.get("barcode", "")
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ValueError("Mahsulot nomini tekshiring")
        if not isinstance(barcode, str) or len(barcode) > 500:
            raise ValueError("Shtrix-kod yoki QR noto‘g‘ri")
        mxik = body.get("mxik")
        if mxik is not None:
            mxik = mxik_code(str(mxik))
        return web.json_response(stock.edit_product(
            pid, name.strip(), integer(body["price"], 0, 1_000_000_000, "Narx"),
            integer(body.get("weight_g", 0), 0, 10_000_000, "Vazn"), barcode.strip(), mxik,
            None if "wholesale_price" not in body else (
                optional_money(body.get("wholesale_price"), "Ulgurji narx"),
                None if body.get("wholesale_min") in (None, "", "0", 0) else
                integer(body.get("wholesale_min"), 1, 1_000_000, "Ulgurji necha donadan")),
            category=category_name(body["category"]) if "category" in body else None,
            card=product_card(body, mxik) if "unit" in body else None,
        ))

    UNITS = {"dona", "kg", "litr", "metr", "blok"}

    def short_text(value, name: str, limit: int = 120) -> str | None:
        if value in (None, ""):
            return None
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise ValueError(f"{name} {limit} belgidan oshmasin")
        return " ".join(value.split()) or None

    def product_card(body: dict, mxik: str | None) -> dict:
        """Tovar kartasi (YesPOS tartibi): o'lchov, blok, ta'minotchi, belgilar, MXIK birligi, shtrix-kodlar."""
        unit = body.get("unit") or "dona"
        if unit not in UNITS:
            raise ValueError("O‘lchov birligi noto‘g‘ri")
        supplier = body.get("supplier_id")
        if supplier not in (None, "", 0, "0"):
            supplier = integer(supplier, 1, 999_999_999, "Yetkazib beruvchi")
            if not store.db.execute("SELECT 1 FROM suppliers WHERE id=?", (supplier,)).fetchone():
                raise ValueError("Yetkazib beruvchi topilmadi")
        else:
            supplier = None
        codes = body.get("barcodes", [])
        if not isinstance(codes, list) or len(codes) > 20 or any(
                not isinstance(code, str) or not code.strip() or len(code) > 500 for code in codes):
            raise ValueError("Shtrix-kodlar noto‘g‘ri (eng ko‘pi 20 ta)")
        return {
            "unit": None if unit == "dona" else unit,
            "pack_qty": None if body.get("pack_qty") in (None, "", 0, "0") else
            integer(body["pack_qty"], 1, 1_000_000, "1 blokdagi soni"),
            "supplier_id": supplier,
            **{flag: int(bool(body.get(flag))) for flag in ("serial", "online", "vat", "marked")},
            # MXIK bo'lmasa uning o'lchov birligi ham saqlanmaydi (YesPOS: maydon yashiriladi)
            "mxik_unit": short_text(body.get("mxik_unit"), "MXIK o‘lchov birligi") if mxik else None,
            "komitet": short_text(body.get("komitet"), "Komitet"),
            "barcodes": [code.strip() for code in codes],
        }

    async def archive_product(request):
        stock.archive_product(integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami"))
        return web.json_response({"ok": True})

    async def stock_threshold(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        body = await request.json()
        minimum = body["minimum"]
        return web.json_response(stock.set_threshold(
            pid, None if minimum is None else integer(minimum, 0, 1_000_000, "Minimal qoldiq")
        ))

    async def bulk_category(request):
        body = await request.json()
        ids = body.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 1000:
            raise ValueError("1 dan 1000 tagacha mahsulot tanlang")
        category = category_name(body["category"])
        if not category:
            raise ValueError("Kategoriya nomini kiriting")
        selected = list(dict.fromkeys(integer(pid, 1, 999_999_999_999, "Mahsulot raqami") for pid in ids))
        return web.json_response({"assigned": stock.set_product_categories(selected, category)})

    async def stock_count(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        body = await request.json()
        reason = body.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 250:
            raise ValueError("Sanoq sababini yozing")
        return web.json_response(stock.stock_count(
            pid, own_register(request, body["register"]), operation_id(body["request_id"]),
            integer(body["revision"], 0, 999_999_999_999_999, "Qoldiq versiyasi"),
            integer(body["actual"], 0, 1_000_000, "Haqiqiy qoldiq"), " ".join(reason.split()),
        ))

    async def stock_movements(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        product = store.catalog.get(pid)
        if product is None:
            raise web.HTTPNotFound()
        start, stop = day_bounds(*period(request)) if request.query.get("start") or request.query.get("end") else (0, 0)
        kind = request.query.get("kind", "")
        if kind not in ("", "initial", "receive", "sale", "shop", "return", "count", "writeoff", "revalue", "supply", "supreturn", "admin"):
            raise ValueError("Harakat turi noto‘g‘ri")
        before = integer(request.query.get("before", 0), 0, 999_999_999_999_999, "Sahifa raqami")
        size = integer(request.query.get("size", 50), 1, 500, "Sahifa hajmi")
        movements = stock.movement_history(pid, start=start, stop=stop, before=before, kind=kind, limit=size + 1)
        return web.json_response({"product": stock.product(product), "movements": movements[:size],
                                  "next": movements[size - 1]["id"] if len(movements) > size else None})

    async def price_changes(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        if store.catalog.get(pid) is None:
            raise web.HTTPNotFound()
        return web.json_response({"changes": store.catalog.price_history(pid)})

    async def report(request):
        today = datetime.now(SHOP_TIMEZONE).date().isoformat()
        try:
            start = date.fromisoformat(request.query.get("start", today))
            end = date.fromisoformat(request.query.get("end", start.isoformat()))
        except ValueError:
            raise ValueError("Hisobot sanasi noto‘g‘ri") from None
        if not 0 <= (end - start).days <= 365 or end == date.max:
            raise ValueError("Hisobot davri 366 kundan oshmasin")
        register = integer(request.query.get("register", "0"), 0, 999_999, "Kassa")
        return web.json_response(register_report(store.db, start, end, register))

    def period(request) -> tuple[date, date]:
        today = datetime.now(SHOP_TIMEZONE).date()
        try:
            start = date.fromisoformat(request.query.get("start", (today - timedelta(days=29)).isoformat()))
            end = date.fromisoformat(request.query.get("end", today.isoformat()))
        except ValueError:
            raise ValueError("Sana noto‘g‘ri") from None
        if not 0 <= (end - start).days <= 365 or end == date.max:
            raise ValueError("Davr 366 kundan oshmasin")
        return start, end

    async def analysis_report(request):
        return web.json_response(analysis(store.db, *period(request)))

    async def expiring(request):
        days = integer(request.query.get("days", "30"), 0, 3650, "Kun")
        until = (datetime.now(SHOP_TIMEZONE).date() + timedelta(days=days)).isoformat()
        return web.json_response({"until": until, "today": datetime.now(SHOP_TIMEZONE).date().isoformat(),
                                  "lots": stock.expiring(until)})

    async def stock_on_day(request):
        try:
            day = date.fromisoformat(request.query.get("day", ""))
        except ValueError:
            raise ValueError("Sanani tanlang") from None
        return web.json_response(stock_on(store.db, day))

    async def sell(request):
        body = await request.json()
        items = body["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ValueError("Savatda 1 dan 100 tagacha mahsulot bo‘lishi kerak")
        lines = [{
            "id": integer(item["id"], 1, 999_999_999_999, "Mahsulot raqami"),
            "qty": integer(item["qty"], 1, 999, "Miqdor"),
            "price": integer(item["price"], 0, 1_000_000_000, "Narx"),
            "discount": integer(item.get("discount", 0), 0, 999_000_000_000, "Qator chegirmasi"),
        } for item in items]
        payments = body.get("payments")
        if payments is not None:
            payments = payment_amounts(payments)
        staff = request["staff"]
        if staff and (body.get("offline") is True or body.get("wholesale") is True):
            return web.json_response({"error": "Kassirga oflayn sotuv yoki qo‘lda ulgurji narx ruxsat etilmagan"}, status=403)
        offline = body.get("offline") is True
        sold_at = body.get("sold_at")
        register = own_register(request, body["register"])
        request_id = operation_id(body["request_id"])
        # Onlayn sotuv faqat ochiq smenada (QPOS'dagi kabi). Oflayn yozuvlar pul olingani uchun rad etilmaydi;
        # qayta yuborilgan (allaqachon yozilgan) sotuv ham smena yopilgan bo'lsa-da o'z chekini qaytaradi.
        if (not offline and stock.open_shift_row(register) is None and not store.db.execute(
                "SELECT 1 FROM register_receipts WHERE request_id=?", (request_id,)).fetchone()):
            raise StockError("Smena ochilmagan. Avval smenani oching.")
        receipt = stock.sell(
            register, request_id, lines, payments,
            offline=offline,
            sold_at=integer(sold_at, 0, 99_999_999_999, "Sotuv vaqti") if offline and sold_at is not None else None,
            discount=integer(body.get("discount", 0), 0, 99_900_000_000_000, "Chegirma"),
            customer=customer_info(body.get("customer")), wholesale=body.get("wholesale") is True,
            staff=staff_actor(request), max_discount=staff["max_discount"] if staff else 100,
        )
        return web.json_response(visible_receipt(request, receipt))

    async def shift_current(request):
        register = own_register(request, request.query.get("register"))
        return web.json_response({"shift": visible_shift(request, stock.current_shift(register))})

    async def shift_open(request):
        body = await request.json()
        shift = stock.open_shift(
            own_register(request, body["register"]), operation_id(body["request_id"]),
            integer(body.get("opening_cash", 0), 0, 99_900_000_000_000, "Kassadagi boshlang‘ich pul"),
            staff=staff_actor(request),
        )
        return web.json_response({"shift": visible_shift(request, shift)})

    async def shift_close(request):
        body = await request.json()
        counted = body.get("counted_cash")
        report = stock.close_shift(
            own_register(request, body["register"]), integer(body["shift"], 1, 999_999_999_999, "Smena"),
            None if counted in (None, "") else integer(counted, 0, 99_900_000_000_000, "Sanalgan naqd pul"),
            staff=staff_actor(request),
        )
        return web.json_response({"report": visible_shift(request, report)})

    async def shifts(request):
        register = integer(request.query.get("register", "0"), 0, 999_999, "Kassa")
        before = integer(request.query.get("before", "0"), 0, 999_999_999_999, "Sahifa raqami")
        return web.json_response(stock.shift_history(register, before))

    async def cash_operation(request):
        body = await request.json()
        kind = body.get("kind")
        if kind not in ("in", "out"):
            raise ValueError("Amal turi noto‘g‘ri")
        note = note_text(body.get("note"))
        if not note:
            raise ValueError("Izoh yozing (masalan: inkassatsiya, xarajat)")
        return web.json_response({"shift": stock.cash_operation(
            own_register(request, body["register"]), operation_id(body["request_id"]), kind,
            integer(body["amount"], 1, 99_900_000_000_000, "Summa"), note,
        )})

    async def customers(request):
        query = note_text(request.query.get("q"), 60)
        digits = re.sub(r"[^0-9]", "", query) if re.fullmatch(r"[+()0-9 -]+", query) else ""
        return web.json_response({"customers": stock.find_customers(query, digits)})

    async def debts(request):
        return web.json_response({"debts": stock.debts(note_text(request.query.get("q"), 40))})

    async def debt_details(request):
        return web.json_response(stock.debt_history(phone_number(request.match_info["phone"])))

    async def debt_pay(request):
        body = await request.json()
        return web.json_response(stock.pay_debt(
            own_register(request, body["register"]), operation_id(body["request_id"]), phone_number(body["phone"]),
            integer(body["amount"], 1, 99_900_000_000_000, "To‘lov summasi"), str(body.get("method")),
            note_text(body.get("note")),
        ))

    async def last_receipt(request):
        register = own_register(request, request.query.get("register")) if request["staff"] else integer(
            request.query.get("register"), 1, 999_999, "Kassa"
        )
        return web.json_response({"receipt": visible_receipt(request, stock.last_receipt(register))})

    async def receipts(request):
        register = integer(request.query.get("register", "0"), 0, 999_999, "Kassa")
        if request["staff"]:
            register = request["register"]
        before = integer(request.query.get("before", "0"), 0, 999_999_999_999_999, "Sahifa raqami")
        number = request.query.get("number", "").strip()
        if not re.fullmatch(r"[0-9a-fA-F]{0,32}", number):
            raise ValueError("Chek raqami faqat 0-9 va A-F belgilardan iborat")
        history = stock.receipt_history(register, before, number=number)
        for receipt in history["receipts"]:
            visible_receipt(request, receipt)
        return web.json_response(history)

    async def deleted_log(request):
        body = await request.json()
        kind = body.get("kind")
        if kind not in ("line", "check"):
            raise ValueError("O‘chirish turi noto‘g‘ri")
        items = body.get("items")
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ValueError("O‘chirilgan tovarlar ro‘yxati noto‘g‘ri")
        clean = [{"id": integer(i["id"], 1, 999_999_999_999, "Mahsulot raqami"),
                  "name": " ".join(str(i.get("name", "")).split())[:120],
                  "qty": integer(i["qty"], 1, 999, "Miqdor"),
                  "price": integer(i["price"], 0, 1_000_000_000, "Narx")} for i in items]
        return web.json_response(stock.log_deleted(
            own_register(request, body["register"]), operation_id(body["request_id"]), kind, clean,
            staff=staff_actor(request)))

    async def deleted_list(request):
        register = integer(request.query.get("register", "0"), 0, 999_999, "Kassa")
        before = integer(request.query.get("before", "0"), 0, 999_999_999_999_999, "Sahifa raqami")
        return web.json_response(stock.deleted_history(register, before))

    async def receipt_details(request):
        details = stock.receipt_details(operation_id(request.match_info["sale"]))
        if details is None or (request["staff"] and details["sale"]["register"] != request["register"]):
            return web.json_response({"error": "Chek topilmadi"}, status=404)
        for receipt in [details["sale"], *details["returns"]]:
            visible_receipt(request, receipt)
        return web.json_response(details)

    async def record_return(request):
        body = await request.json()
        items = body["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ValueError("Qaytariladigan tovarni tanlang")
        lines = []
        for item in items:
            if type(item["restock"]) is not bool:
                raise ValueError("Omborga qaytarish holati noto‘g‘ri")
            lines.append({
                "id": integer(item["id"], 1, 999_999_999_999, "Mahsulot raqami"),
                "qty": integer(item["qty"], 1, 99_900, "Qaytarish miqdori"), "restock": item["restock"],
            })
        receipt = stock.return_sale(
            own_register(request, body["register"]), operation_id(request.match_info["sale"]),
            operation_id(body["request_id"]), lines, payment_amounts(body["payments"]),
            " ".join(str(body.get("reason", "")).split())[:250],
            staff=staff_actor(request),
        )
        return web.json_response(visible_receipt(request, receipt))

    async def delivery_points(request):
        config = delivery.settings()
        return web.json_response({"origin": config.get("origin", "1027"), "points": config["points"]})

    async def delivery_quote(request):
        body = await request.json()
        entries = body["items"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= 100:
            raise ValueError("Yetkazish uchun mahsulot tanlang")
        items = {}
        for line in entries:
            pid = integer(line["id"], 1, 999_999_999_999, "Mahsulot raqami")
            qty = integer(line["qty"], 1, 999, "Mahsulot miqdori")
            items[pid] = items.get(pid, 0) + qty
        destination = body["point_code"]
        if not isinstance(destination, str) or not re.fullmatch(r"[0-9]{1,12}", destination):
            raise ValueError("BTS punkt kodi noto‘g‘ri")
        return web.json_response(delivery.quote(
            destination, items, integer(body.get("packaging_g", 0), 0, 10_000_000, "Qadoq vazni"),
            integer(body.get("volume_weight_g", 0), 0, 10_000_000, "Hajmiy vazn"),
        ))

    async def public_registers(request):
        """Kirish oynasi uchun: faol kassalar nomi (parolsiz ko'rinadi, maxfiy narsa yo'q)."""
        return web.json_response({"registers": [
            {"id": r["id"], "name": r["name"], "staff_required": stock.staff_required(r["id"])}
            for r in stock.registers()
        ]})

    def admin_only(request):
        if not request["admin"]:
            raise web.HTTPForbidden(text="Faqat bosh parol (admin) bilan")

    def register_fields(body) -> tuple[str | None, str | None]:
        name = body.get("name")
        if name is not None and (not isinstance(name, str) or not name.strip() or len(name) > 40):
            raise ValueError("Kassa nomini tekshiring (40 belgigacha)")
        password = body.get("password")
        if password is not None and (not isinstance(password, str) or (password and not 6 <= len(password) <= 100)):
            raise ValueError("Kassa paroli 6 belgidan kam bo‘lmasin")
        return (name.strip() if name else None), password

    async def registers_list(request):
        staff = request["staff"]
        registers = stock.registers(include_inactive=request["admin"])
        if staff:
            registers = [r for r in registers if r["id"] == staff["register"]]
        return web.json_response({"registers": registers, "staff": staff,
                                  "admin": request["admin"], "register": request["register"]})

    async def staff_list(request):
        admin_only(request)
        return web.json_response({"staff": stock.staff_accounts()})

    async def staff_save(request):
        admin_only(request)
        body = await request.json()
        pid = request.match_info.get("id")
        login = str(body.get("login", "")).strip().lower()
        name = " ".join(str(body.get("name", "")).split())
        password = body.get("password")
        can_return, active = body.get("can_return", False), body.get("active", True)
        if not staff_login.fullmatch(login) or not 2 <= len(name) <= 60:
            raise ValueError("Ism va loginni tekshiring. Login 3–40 ta lotin harfi, raqam yoki . _ - belgisidan iborat.")
        if password is not None and (not isinstance(password, str) or not 6 <= len(password) <= 100):
            raise ValueError("PIN yoki parol kamida 6 belgidan iborat bo‘lsin")
        if type(can_return) is not bool or type(active) is not bool:
            raise ValueError("Xodim holati yoki qaytarish ruxsati noto‘g‘ri")
        account = stock.save_staff(
            integer(pid, 1, 999_999_999, "Xodim") if pid else None,
            integer(body["register"], 1, 999_999, "Kassa"), login, name, password,
            integer(body.get("max_discount", 0), 0, 100, "Maksimal chegirma"), can_return, active,
        )
        return web.json_response(account, status=200 if pid else 201)

    async def registers_add(request):
        admin_only(request)
        name, password = register_fields(await request.json())
        if not name:
            raise ValueError("Kassa nomini yozing")
        return web.json_response(stock.add_register(name, password), status=201)

    async def registers_update(request):
        admin_only(request)
        body = await request.json()
        name, password = register_fields(body)
        active = body.get("active")
        if active is not None and type(active) is not bool:
            raise ValueError("Holat noto‘g‘ri")
        result = stock.update_register(integer(request.match_info["id"], 1, 999_999, "Kassa"), name, password, active)
        verified.clear()   # eski parol bilan kirganlar qayta tekshiriladi
        return web.json_response(result)

    async def conflicts(request):
        return web.json_response({"conflicts": stock.conflicts(int(time.time()) - 30 * 86400)})

    async def service_worker(request):
        response = web.FileResponse(WEB / "pos-sw.js")
        response.headers.update({"Cache-Control": "no-cache", "Content-Type": "text/javascript"})
        return response

    async def product_image(request):
        pid = integer(request.match_info["id"], 1, 999_999_999_999, "Mahsulot raqami")
        if not store.catalog.get(pid):
            raise web.HTTPNotFound()
        if request.match_info["kind"] == "photo":
            photo = store.catalog.photo_path(pid)
            if not photo.is_file():
                raise web.HTTPNotFound()
            return web.FileResponse(photo)
        output = io.BytesIO()
        qrcode.make(f"ASMO-POS:{pid}", image_factory=SvgPathImage).save(output)
        return web.Response(body=output.getvalue(), content_type="image/svg+xml")

    # ---------- Ta'minotchilar ----------
    def supplier_id(request) -> int:
        return integer(request.match_info["id"], 1, 999_999_999, "Ta‘minotchi")

    def supplier_fields(body) -> tuple[str, str, str]:
        name = " ".join(str(body.get("name") or "").split())
        if not 2 <= len(name) <= 80:
            raise ValueError("Ta‘minotchi nomini yozing (2–80 belgi)")
        phone = re.sub(r"[^0-9+ ]", "", str(body.get("phone") or ""))[:20].strip()
        return name, phone, note_text(body.get("note"), 200)

    def optional_register(request, value) -> int | None:
        return None if value in (None, "", 0, "0") else own_register(request, value)

    def supply_lines(items, label: str) -> list[dict]:
        if not isinstance(items, list) or not 1 <= len(items) <= 200:
            raise ValueError(label)
        return [{"id": integer(i["id"], 1, 999_999_999_999, "Mahsulot raqami"),
                 "qty": integer(i["qty"], 1, 1_000_000, "Miqdor"),
                 "cost": integer(i["cost"], 0, 1_000_000_000, "Kelish narxi"),
                 # Sotuv narxi (ixtiyoriy): tasdiqlanganda tovar narxi shunga o'zgaradi
                 **({"price": integer(i["price"], 0, 1_000_000_000, "Sotuv narxi")}
                    if i.get("price") not in (None, "") else {}),
                 "expires": expiry_date(i.get("expires"))} for i in items]

    def require_warehouse_doc(request):
        doc_id = operation_id(request.match_info["doc"])
        document = warehouse.get(doc_id)
        if document is None:
            raise StockError("Ombor hujjati topilmadi")
        own_register(request, document["register"])
        return document

    async def warehouse_docs(request):
        supplier = request.query.get("supplier")
        kind = request.query.get("kind")
        if kind not in (None, "count", "receive", "return"):
            raise ValueError("Hujjat turi noto‘g‘ri")
        return web.json_response({"documents": warehouse.list(
            None if request["admin"] else request["register"],
            None if supplier is None else integer(supplier, 1, 999_999_999, "Ta’minotchi"), kind,
        )})

    async def warehouse_journal(request):
        """Kirimlar jurnali: ta'minotchi, holat va sana oralig'i bo'yicha (YesPOS «Tovarlarni qabul qilish»)."""
        q = request.query
        supplier = q.get("supplier") or None
        state = q.get("state") or None
        if state not in (None, "draft", "confirmed", "cancelled"):
            raise ValueError("Hujjat holati noto‘g‘ri")
        register = q.get("register") or None
        register = integer(register, 1, 999_999, "Kassa") if register else None
        if not request["admin"]:
            register = request["register"]
        try:
            start = date.fromisoformat(q["start"]) if q.get("start") else None
            end = date.fromisoformat(q["end"]) if q.get("end") else None
        except ValueError:
            raise ValueError("Sana noto‘g‘ri") from None
        begin = day_bounds(start, start)[0] if start else None
        stop = day_bounds(end, end)[1] if end else None
        return web.json_response(warehouse.journal(
            register, None if supplier is None else integer(supplier, 1, 999_999_999, "Ta’minotchi"),
            state, begin, stop))

    async def warehouse_doc(request):
        return web.json_response(require_warehouse_doc(request))

    async def warehouse_save(request):
        body = await request.json()
        doc_id = operation_id(body["id"])
        register = own_register(request, body["register"])
        version = integer(body.get("version", 0), 0, 999_999_999, "Hujjat versiyasi")
        supplier, kind = None, body.get("kind")
        note = note_text(body.get("note"), 200)
        items = body.get("items")
        data = {"note": note}
        if kind == "count":
            mode = body.get("mode", "count")
            if mode not in ("count", "writeoff", "revalue"):
                raise ValueError("Ombor amali noto‘g‘ri")
            if mode != "count":
                data["mode"] = mode
            else:
                # YesPOS «Narx turi»: sanoq summalari chakana yoki ulgurji narxda ko'rsatiladi
                price_type = body.get("price_type") or "retail"
                if price_type not in ("retail", "wholesale"):
                    raise ValueError("Narx turi noto‘g‘ri")
                data["price_type"] = price_type
            data["staff"] = staff_actor(request)
            if not note:
                raise ValueError("Ombor hujjati uchun izoh yozing")
            if not isinstance(items, list) or not 1 <= len(items) <= 1000:
                raise ValueError("Sanoq uchun 1 dan 1000 tagacha mahsulot tanlang")
            data["items"] = [{
                "id": integer(item["id"], 1, 999_999_999_999, "Mahsulot raqami"),
                "revision": integer(item["revision"], 0, 999_999_999_999_999, "Qoldiq versiyasi"),
                "actual": None if item.get("actual") in ("", None) else integer(
                    item["actual"], int(mode == "writeoff"), 1_000_000_000 if mode == "revalue" else 1_000_000, "Qiymat"),
            } for item in items]
        elif kind in ("receive", "return"):
            supplier = integer(body["supplier"], 1, 999_999_999, "Ta’minotchi")
            data["items"] = supply_lines(items, "Hujjatga 1 dan 200 tagacha mahsulot kiriting")
            if kind == "receive":
                data["paid"] = integer(body.get("paid") or 0, 0, 99_900_000_000_000, "To‘langan summa")
                data["method"] = body.get("method") or None
        else:
            raise ValueError("Hujjat turi noto‘g‘ri")
        return web.json_response(warehouse.save(doc_id, register, supplier, kind, version, data))

    async def warehouse_uncounted(request):
        """YesPOS «Sanalmagan tovarlar»: tanlangan sanoqlarga kirmagan tovarlardan yangi sanoq qoralamasi."""
        body = await request.json()
        register = own_register(request, body["register"])
        ids = body.get("docs")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
            raise ValueError("1 dan 100 tagacha sanoq hujjatini tanlang")
        for doc_id in ids:
            document = warehouse.get(operation_id(doc_id))
            if document is None:
                raise StockError("Ombor hujjati topilmadi")
            own_register(request, document["register"])
        return web.json_response({"documents": warehouse.uncounted(operation_id(body["id"]), register, ids)})

    async def warehouse_finalize(request):
        doc = require_warehouse_doc(request)
        body = await request.json()
        version = integer(body["version"], 1, 999_999_999, "Hujjat versiyasi")
        return web.json_response(warehouse.finalize(doc["id"], version, request.match_info["action"]))

    async def suppliers_list(request):
        return web.json_response({"suppliers": suppliers.list(include_inactive=request.query.get("all") == "1")})

    async def suppliers_add(request):
        return web.json_response(suppliers.save(None, *supplier_fields(await request.json())), status=201)

    async def suppliers_update(request):
        body = await request.json()
        active = body.get("active")
        if active is not None and type(active) is not bool:
            raise ValueError("Holat noto‘g‘ri")
        return web.json_response(suppliers.save(supplier_id(request), *supplier_fields(body), active=active))

    async def supplier_details(request):
        return web.json_response(suppliers.history(supplier_id(request)))

    async def supplier_receive(request):
        body = await request.json()
        return web.json_response(suppliers.receive(
            supplier_id(request), operation_id(body["request_id"]), optional_register(request, body.get("register")),
            supply_lines(body.get("items"), "Kirim uchun tovar tanlang"),
            integer(body.get("paid", 0) or 0, 0, 99_900_000_000_000, "To‘langan summa"),
            body.get("method") or None, note_text(body.get("note"), 200),
        ))

    async def supplier_pay(request):
        body = await request.json()
        return web.json_response(suppliers.pay(
            supplier_id(request), operation_id(body["request_id"]), optional_register(request, body.get("register")),
            integer(body["amount"], 1, 99_900_000_000_000, "To‘lov summasi"), str(body.get("method")),
            note_text(body.get("note"), 200),
        ))

    async def supplier_return(request):
        body = await request.json()
        return web.json_response(suppliers.return_goods(
            supplier_id(request), operation_id(body["request_id"]), optional_register(request, body.get("register")),
            supply_lines(body.get("items"), "Qaytariladigan tovarni tanlang"), note_text(body.get("note"), 200),
        ))

    async def close(app):
        store.db.close()

    app = web.Application(middlewares=[auth], client_max_size=11_000_000)
    app.add_routes([
        web.get("/", index), web.get("/sw.js", service_worker), web.get("/registers", public_registers),
        web.get("/api/registers", registers_list), web.post("/api/registers", registers_add),
        web.get("/api/staff", staff_list), web.post("/api/staff", staff_save),
        web.post("/api/staff/{id:[0-9]+}", staff_save),
        web.post("/api/registers/{id:[0-9]+}", registers_update), web.get("/api/conflicts", conflicts),
        web.get("/api/products", products), web.get("/api/lookup", find),
        web.post("/api/products/category", bulk_category),
        web.post("/api/products", add_product), web.post("/api/products/{id:[0-9]+}", edit_product),
        web.post("/api/products/{id:[0-9]+}/threshold", stock_threshold),
        web.post("/api/products/{id:[0-9]+}/archive", archive_product),
        web.post("/api/products/{id:[0-9]+}/count", stock_count),
        web.get("/api/products/{id:[0-9]+}/movements", stock_movements),
        web.get("/api/products/{id:[0-9]+}/prices", price_changes),
        web.post("/api/receive", receive),
        web.post("/api/sale", sell), web.get("/api/receipt/last", last_receipt),
        web.get("/api/receipts", receipts), web.get("/api/receipt/{sale}", receipt_details),
        web.post("/api/receipt/{sale}/return", record_return),
        web.get("/api/delivery/points", delivery_points), web.post("/api/delivery/quote", delivery_quote),
        web.get("/api/report", report), web.get("/api/analysis", analysis_report),
        web.get("/api/stock-on", stock_on_day), web.get("/api/expiring", expiring),
        web.get("/api/shift", shift_current), web.post("/api/shift/open", shift_open),
        web.post("/api/shift/close", shift_close), web.get("/api/shifts", shifts),
        web.post("/api/cash", cash_operation),
        web.get("/api/customers", customers),
        web.get("/api/debts", debts), web.get("/api/debts/{phone:[0-9]{9,12}}", debt_details),
        web.post("/api/debts/pay", debt_pay),
        web.post("/api/deleted", deleted_log), web.get("/api/deleted", deleted_list),
        web.get(r"/api/products/{id:\d+}/{kind:qr|photo}", product_image),
        web.get("/api/suppliers", suppliers_list), web.post("/api/suppliers", suppliers_add),
        web.get("/api/warehouse-docs/journal", warehouse_journal),
        web.post("/api/products/quick", quick_product),
        web.get("/api/products/{id:[0-9]+}/costs", cost_calcs),
        web.get("/api/warehouse-docs", warehouse_docs), web.post("/api/warehouse-docs", warehouse_save),
        web.post("/api/warehouse-docs/uncounted", warehouse_uncounted),
        web.get("/api/warehouse-docs/{doc:[0-9a-f]{32}}", warehouse_doc),
        web.post("/api/warehouse-docs/{doc:[0-9a-f]{32}}/{action:confirm|cancel}", warehouse_finalize),
        web.get("/api/suppliers/{id:[0-9]+}", supplier_details),
        web.post("/api/suppliers/{id:[0-9]+}", suppliers_update),
        web.post("/api/suppliers/{id:[0-9]+}/receive", supplier_receive),
        web.post("/api/suppliers/{id:[0-9]+}/pay", supplier_pay),
        web.post("/api/suppliers/{id:[0-9]+}/return", supplier_return),
    ])
    app.on_cleanup.append(close)
    return app


if __name__ == "__main__":
    web.run_app(
        create_app(Path(os.getenv("DB_PATH", "data/agent.db")), os.environ["POS_PASSWORD"]),
        host=os.getenv("POS_HOST", "127.0.0.1"), port=int(os.getenv("POS_PORT", "8090")),
    )
