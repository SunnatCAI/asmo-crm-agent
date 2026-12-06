"""Telegram Mini App (ilova-do'kon): sahifa, katalog API, rasmlar va buyurtma qabul qilish.

Xavfsizlik:
- Buyurtma faqat Telegram imzolagan initData bilan qabul qilinadi (HMAC, bot tokeni bilan tekshiriladi).
- Narxlar serverda katalogdan qayta hisoblanadi: ilova yuborgan narxga ishonilmaydi.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import parse_qsl

from aiohttp import web

from .katalog import KATEGORIYALAR, Catalog, fmt_price

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
INIT_DATA_MAX_AGE_S = 24 * 3600
MAX_ITEMS, MAX_QTY = 50, 999
THUMB_SIZES = (400, 900)

# Ilova bo'limi -> CRM "Xizmat turi"
XIZMAT_BY_KAT = {"Bog'cha hujjatlari": "YILLIK_ISH_REJA", "O'yinchoqlar": "OYINCHOQLAR",
                 "Bezaklar": "BAYRAM_BEZAGI", "Kanselyariya": "KANSELYARIYA", "Boshqa": "BOSHQA"}


def _script_hashes() -> str:
    """Ilova sahifalaridagi inline <script> bloklarining sha256 hash'lari (CSP uchun, sahifa o'zgarsa o'zi yangilanadi)."""
    out = []
    for name in ("index.html", "admin.html"):
        html = (WEB_DIR / name).read_text(encoding="utf-8")
        for body in re.findall(r"<script>(.*?)</script>", html, re.S):
            out.append("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    return " ".join(out)


# Brauzer himoyasi: faqat o'zimizning skriptlar va Telegram SDK ishlaydi, sahifani faqat Telegram o'z ichiga oladi.
CSP = ("default-src 'self'; script-src 'self' https://telegram.org " + _script_hashes() + "; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors https://web.telegram.org https://*.telegram.org")


@web.middleware
async def security_headers(request: web.Request, handler):
    resp = await handler(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    if resp.content_type == "text/html" or request.path in ("/shop", "/shop/", "/shop/admin"):
        h["Content-Security-Policy"] = CSP
    if request.path.startswith("/api/admin"):
        h["Cache-Control"] = "no-store"
    return resp


class InitDataError(ValueError):
    pass


def verify_init_data(init_data: str, bot_token: str, now: float | None = None) -> dict:
    """Telegram WebApp initData imzosini tekshiradi va foydalanuvchini qaytaradi.
    https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app"""
    pairs = dict(parse_qsl(init_data or "", keep_blank_values=True))
    received = pairs.pop("hash", "")
    if not received:
        raise InitDataError("imzo yo'q")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise InitDataError("imzo noto'g'ri")
    if (now or time.time()) - int(pairs.get("auth_date", "0")) > INIT_DATA_MAX_AGE_S:
        raise InitDataError("eskirgan, ilovani qayta oching")
    user = json.loads(pairs.get("user") or "{}")
    if not user.get("id"):
        raise InitDataError("foydalanuvchi yo'q")
    return user


@dataclass
class OrderLine:
    pid: int
    name: str
    qty: int
    price: int | None
    kategoriya: str

    @property
    def total(self) -> int:
        return (self.price or 0) * self.qty


def build_lines(catalog: Catalog, items: list) -> list[OrderLine]:
    """Ilova savatchasini katalog bo'yicha tekshiradi. Yo'q mahsulot yoki noto'g'ri son -> ValueError."""
    if not isinstance(items, list) or not items:
        raise ValueError("Savatcha bo'sh")
    if len(items) > MAX_ITEMS:
        raise ValueError("Savatchada mahsulot juda ko'p")
    lines: dict[int, OrderLine] = {}
    for it in items:
        try:
            pid, qty = int(it["id"]), int(it["qty"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Savatcha ma'lumoti noto'g'ri") from None
        if not 1 <= qty <= MAX_QTY:
            raise ValueError("Mahsulot soni noto'g'ri")
        p = catalog.get(pid)
        if p is None:
            raise ValueError("Savatchadagi mahsulotlardan biri endi sotuvda yo'q. Sahifani yangilang.")
        if pid in lines:
            lines[pid].qty = min(MAX_QTY, lines[pid].qty + qty)
        else:
            lines[pid] = OrderLine(pid, p.name, qty, p.price, p.kategoriya or "Boshqa")
    return list(lines.values())


def clean(s, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


def norm_phone(raw: str) -> str:
    d = "".join(ch for ch in raw or "" if ch.isdigit())
    if d.startswith("998") and len(d) == 12:
        d = d[3:]
    return d if len(d) == 9 else ""


OrderHandler = Callable[[dict, list[OrderLine], dict], Awaitable[str]]
# (foydalanuvchi, matn, rasm (jpeg baytlar) yoki None) -> (AI javobi, AI tanlagan mahsulotlar)
AiHandler = Callable[[dict, str, bytes | None], Awaitable[tuple[str, list]]]

AI_MAX_TEXT = 1000
AI_MAX_IMAGE_B64 = 1_600_000     # ~1.2 MB rasm (ilova yuborishdan oldin 1280px ga kichraytiradi)
AI_LIMIT, AI_WINDOW_S = 20, 600  # bitta mijozdan 10 daqiqada ko'pi bilan 20 ta savol


def decode_ai_image(data_url: str) -> bytes | None:
    """Ilova yuborgan rasmni (data:image/...;base64,...) tekshirib, toza JPEG qilib qaytaradi.
    Rasm emas yoki juda katta bo'lsa ValueError."""
    if not data_url:
        return None
    if not isinstance(data_url, str) or len(data_url) > AI_MAX_IMAGE_B64:
        raise ValueError("Rasm juda katta")
    b64 = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
    try:
        raw = base64.b64decode(b64, validate=True)
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > 40_000_000:
            raise ValueError("Rasm juda katta")
        img = ImageOps.exif_transpose(img).convert("RGB")
    except ValueError:
        raise
    except Exception:
        raise ValueError("Rasmni o'qib bo'lmadi") from None
    img.thumbnail((1280, 1280))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


class Shop:
    def __init__(self, catalog: Catalog, bot_token: str, business_name: str, on_order: OrderHandler,
                 on_ai: AiHandler | None = None):
        self.catalog = catalog
        self.bot_token = bot_token
        self.business_name = business_name
        self.on_order = on_order
        self.on_ai = on_ai
        self._recent: dict[int, list[float]] = {}
        self._ai_recent: dict[int, list[float]] = {}

    def routes(self) -> list[web.RouteDef]:
        return [
            web.get("/shop", self.page), web.get("/shop/", self.page), web.get("/shop/admin", self.admin_page),
            web.get("/shop/{name:[a-z0-9_.-]+\\.(?:webp|png|svg|ico)}", self.asset),
            web.get("/api/katalog", self.api_katalog),
            web.get("/api/rasm/{pid:\\d+}", self.api_rasm),
            web.post("/api/buyurtma", self.api_buyurtma),
            web.post("/api/ai", self.api_ai),
        ]

    async def api_ai(self, request: web.Request) -> web.Response:
        """Ilovadagi AI yordamchi: matn va/yoki rasm -> AI javobi + topilgan mahsulotlar."""
        if self.on_ai is None:
            return web.json_response({"ok": False, "error": "AI yordamchi hozir o'chiq."}, status=503)
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return web.json_response({"ok": False, "error": "So'rov noto'g'ri"}, status=400)
        try:
            user = verify_init_data(body.get("initData", ""), self.bot_token)
        except InitDataError as e:
            return web.json_response({"ok": False, "error": f"Telegram tekshiruvi o'tmadi ({e})."}, status=403)
        uid = int(user["id"])
        now = time.time()
        q = [t for t in self._ai_recent.get(uid, []) if now - t < AI_WINDOW_S]
        if len(q) >= AI_LIMIT:
            return web.json_response({"ok": False, "error": "Savollar juda ko'p bo'ldi. 10 daqiqadan so'ng "
                                                            "qayta yozing yoki menejerga yozing."}, status=429)
        q.append(now)
        self._ai_recent[uid] = q
        if len(self._ai_recent) > 5000:
            self._ai_recent = {k: v for k, v in self._ai_recent.items() if v and now - v[-1] < AI_WINDOW_S}
        text = str(body.get("text") or "").strip()[:AI_MAX_TEXT]
        try:
            image = decode_ai_image(body.get("image") or "")
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        if not text and not image:
            return web.json_response({"ok": False, "error": "Savolingizni yozing yoki rasm yuboring."}, status=400)
        try:
            answer, products = await self.on_ai(user, text, image)
        except Exception:
            log.exception("Ilova AI javobi xatosi")
            return web.json_response({"ok": False, "error": "Texnik xato. Birozdan so'ng qayta urinib ko'ring."},
                                     status=500)
        return web.json_response({"ok": True, "answer": answer,
                                  "products": [p.public() for p in products
                                               if self.catalog.photo_path(p.id).exists()]})

    async def page(self, request: web.Request) -> web.Response:
        resp = web.FileResponse(WEB_DIR / "index.html")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    async def admin_page(self, request: web.Request) -> web.Response:
        resp = web.FileResponse(WEB_DIR / "admin.html")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    async def asset(self, request: web.Request) -> web.StreamResponse:
        path = WEB_DIR / request.match_info["name"]
        if not path.is_file():
            raise web.HTTPNotFound()
        resp = web.FileResponse(path)
        resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp

    async def api_katalog(self, request: web.Request) -> web.Response:
        items = sorted(self.catalog.all(), key=lambda p: (p.raqam is None, p.raqam or 0))   # №001, №002, ...
        products = [p.public() for p in items if self.catalog.photo_path(p.id).exists()]
        used = {p["kategoriya"] for p in products}
        return web.json_response({
            "business": self.business_name,
            "kategoriyalar": [k for k in KATEGORIYALAR if k in used],
            "products": products,
        }, headers={"Cache-Control": "no-cache"})

    async def api_rasm(self, request: web.Request) -> web.StreamResponse:
        pid = int(request.match_info["pid"])
        src = self.catalog.photo_path(pid)
        if self.catalog.get(pid) is None or not src.exists():
            raise web.HTTPNotFound()
        try:
            w = int(request.query.get("w", "0") or 0)
        except ValueError:
            raise web.HTTPBadRequest() from None
        path = src
        if w:
            w = min(THUMB_SIZES, key=lambda s: abs(s - w))
            path = src.parent / "thumb" / f"{pid}_{w}.jpg"
            if not path.exists() or path.stat().st_mtime < src.stat().st_mtime:
                make_thumb(src, path, w)
        resp = web.FileResponse(path)
        resp.headers["Cache-Control"] = "public, max-age=604800"   # ?v=<updated_at> bilan yangilanadi
        return resp

    def _rate_ok(self, uid: int) -> bool:
        now = time.time()
        q = [t for t in self._recent.get(uid, []) if now - t < 600]
        if len(q) >= 5:
            return False
        q.append(now)
        self._recent[uid] = q
        if len(self._recent) > 5000:   # eski yozuvlarni tozalash (xotira cheksiz o'smasin)
            self._recent = {k: v for k, v in self._recent.items() if v and now - v[-1] < 600}
        return True

    async def api_buyurtma(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return web.json_response({"ok": False, "error": "So'rov noto'g'ri"}, status=400)
        try:
            user = verify_init_data(body.get("initData", ""), self.bot_token)
        except InitDataError as e:
            return web.json_response({"ok": False, "error": f"Telegram tekshiruvi o'tmadi ({e})."}, status=403)
        if not self._rate_ok(int(user["id"])):
            return web.json_response({"ok": False, "error": "Juda ko'p buyurtma. Birozdan so'ng urinib ko'ring."},
                                     status=429)
        try:
            lines = build_lines(self.catalog, body.get("items"))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        form = {
            "ism": clean(body.get("ism"), 80),
            "telefon": norm_phone(body.get("telefon", "")),
            "yetkazish": "pochta" if body.get("yetkazish") == "pochta" else "dokon",
            "manzil": clean(body.get("manzil"), 300),
            "izoh": clean(body.get("izoh"), 500),
        }
        if not form["ism"] or not form["telefon"]:
            return web.json_response({"ok": False, "error": "Ism va telefon raqamini to'g'ri kiriting."}, status=400)
        if form["yetkazish"] == "pochta" and not form["manzil"]:
            return web.json_response({"ok": False, "error": "Pochta uchun manzilni yozing."}, status=400)
        try:
            order_no = await self.on_order(user, lines, form)
        except Exception:
            log.exception("Ilova buyurtmasi saqlanmadi")
            return web.json_response({"ok": False, "error": "Texnik xato. Iltimos, botga yozing yoki qo'ng'iroq "
                                                            "qiling."}, status=500)
        return web.json_response({"ok": True, "order": order_no})


def make_thumb(src: Path, dest: Path, width: int) -> None:
    from PIL import Image
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGB")
    img.thumbnail((width, width * 2))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82, optimize=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(dest)


def order_summary(lines: list[OrderLine]) -> tuple[str, int, bool]:
    """(matn, jami narxli summa, kelishiladigan bormi)."""
    rows, total, deal = [], 0, False
    for ln in lines:
        if ln.price is None:
            deal = True
            rows.append(f"• {ln.name} × {ln.qty} — narxi kelishiladi")
        else:
            total += ln.total
            rows.append(f"• {ln.name} × {ln.qty} — {fmt_price(ln.total)}")
    return "\n".join(rows), total, deal
