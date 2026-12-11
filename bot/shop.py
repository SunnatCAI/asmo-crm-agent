"""Telegram Mini App (ilova-do'kon): sahifa, katalog API, rasmlar va buyurtma qabul qilish.

Xavfsizlik:
- Buyurtma faqat Telegram imzolagan initData bilan qabul qilinadi (HMAC, bot tokeni bilan tekshiriladi).
- Narxlar serverda katalogdan qayta hisoblanadi: ilova yuborgan narxga ishonilmaydi.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import parse_qsl

from aiohttp import web

from .bts import BtsPunktlar
from .inventory import HoldExpired, Inventory, StockError
from .katalog import KATEGORIYALAR, Catalog, fmt_price

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
# Xarita rasmlari keshi (OSM tile'lari): bazaning yonida, konteyner qayta qurilganda ham saqlanadi
TILE_DIR = Path(os.getenv("TILE_CACHE_DIR") or Path(os.getenv("DB_PATH", "data/agent.db")).parent / "xarita_kesh")
TILE_TTL = 30 * 86400                   # OSM qoidasi: kamida 7 kun keshlash
TILE_UA = "ASMO-shop-map/1.0 (aiohttp; tile cache proxy)"
INIT_DATA_MAX_AGE_S = 24 * 3600
MAX_ITEMS, MAX_QTY = 50, 999
HOLD_KEY = re.compile(r"[a-f0-9]{32}")
THUMB_SIZES = (400, 900)

# Ilova bo'limi -> CRM "Xizmat turi"
XIZMAT_BY_KAT = {"Bog'cha hujjatlari": "YILLIK_ISH_REJA", "O'yinchoqlar": "OYINCHOQLAR",
                 "Rivojlantiruvchi o'yinchoqlar": "OYINCHOQLAR", "Bezaklar": "BAYRAM_BEZAGI",
                 "Bezaklar va sovg'alar": "BAYRAM_BEZAGI", "Kanselyariya": "KANSELYARIYA",
                 "Kanselyariya va kitoblar": "KANSELYARIYA", "Boshqa": "BOSHQA"}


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
       # xarita rasmlari (BTS punktini tanlash) o'z serverimiz orqali keladi: /shop/tile/...
       "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; font-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors https://web.telegram.org https://*.telegram.org")


@web.middleware
async def security_headers(request: web.Request, handler):
    resp = await handler(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "no-referrer")
    # geolocation: "eng yaqin BTS punkti" tugmasi uchun (faqat o'z sahifamiz, foydalanuvchi ruxsati bilan)
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self), payment=()")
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
    # Qoldiq bu yerda tekshirilmaydi: Inventory.begin_hold atomar tekshiradi va bir xil buyurtma
    # qayta yuborilganini taniydi (aks holda o'z bandi "tugagan" deb ko'rinib, qayta yuborish rad etilardi).
    return list(lines.values())


def clean(s, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


def norm_phone(raw: str) -> str:
    d = "".join(ch for ch in raw or "" if ch.isdigit())
    if d.startswith("998") and len(d) == 12:
        d = d[3:]
    return d if len(d) == 9 else ""


OrderHandler = Callable[[dict, list[OrderLine], dict], Awaitable[str]]
# (Telegram foydalanuvchi, ro'yxatdan o'tish ma'lumoti) -> CRM'ga yozish
RegisterHandler = Callable[[dict, dict], Awaitable[None]]
# Ism/familiya: harflar, ichida apostrof, defis va bo'sh joy bo'lishi mumkin ("G'ulomov", "Abdu-Rahmon")
NAME_RE = re.compile(r"^[^\W\d_](?:[^\W\d_]|['ʻ’‘`\- ]){0,39}$")
# (foydalanuvchi, matn, rasm (jpeg baytlar) yoki None) -> (AI javobi, AI tanlagan mahsulotlar)
AiHandler = Callable[[dict, str, bytes | None, str], Awaitable[tuple[str, list]]]
APP_LANGS = ("uz", "kr", "ru", "en")   # ilovadagi til tanlagich: o'zbek lotin/kirill, rus, ingliz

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
                 on_ai: AiHandler | None = None, qidiruv=None, *, store=None, hududlar=None,
                 on_register: RegisterHandler | None = None):
        self.catalog = catalog
        self.store = store              # bot.store.Store: ro'yxatdan o'tganlar (users jadvali)
        self.hududlar = hududlar        # bot.hudud.Hududlar
        bts_path = WEB_DIR / "bts.json"     # BTS Express punktlari (setup/bts_qur.py yig'adi)
        self.bts = BtsPunktlar(bts_path) if bts_path.is_file() else None
        self._tile_http = None          # aiohttp.ClientSession: xarita rasmlari uchun (birinchi so'rovda ochiladi)
        self._tile_sem = asyncio.Semaphore(2)
        self.on_register = on_register
        self._reg_recent: dict[int, list[float]] = {}
        self._sync_recent: dict[int, list[float]] = {}
        self.inventory = Inventory(catalog)   # ombor: kassa bilan umumiy qoldiq va buyurtma bandlari
        self.hold_seconds = max(1, min(1440, int(os.getenv("SHOP_HOLD_MINUTES", "60")))) * 60
        self.bot_token = bot_token
        self.business_name = business_name
        self.on_order = on_order
        self.on_ai = on_ai
        self.qidiruv = qidiruv          # bot.qidiruv.Qidiruv: ma'no bo'yicha qidiruv (bo'lmasa o'chiq)
        from .qidiruv import RateLimitIP
        self._q_rate = RateLimitIP()
        self._recent: dict[int, list[float]] = {}
        self._ai_recent: dict[int, list[float]] = {}

    def routes(self) -> list[web.RouteDef]:
        return [
            web.get("/shop", self.page), web.get("/shop/", self.page), web.get("/shop/admin", self.admin_page),
            web.get("/shop/{name:[a-z0-9_.-]+\\.(?:webp|png|svg|ico)}", self.asset),
            web.get("/shop/xarita/{name:[A-Za-z0-9_.-]+\\.(?:js|css)}", self.xarita_asset),
            web.get("/shop/tile/{z:\\d{1,2}}/{x:\\d{1,7}}/{y:\\d{1,7}}.png", self.xarita_tile),
            web.get("/api/bts", self.api_bts),
            web.get("/api/katalog", self.api_katalog),
            web.get("/api/rasm/{pid:\\d+}", self.api_rasm),
            web.post("/api/buyurtma", self.api_buyurtma),
            web.post("/api/ai", self.api_ai),
            web.get("/api/hudud", self.api_hudud),
            web.post("/api/men", self.api_men),
            web.post("/api/royxat", self.api_royxat),
            web.get("/api/mahsulot/{pid:\\d+}", self.api_mahsulot),
            web.post("/api/savat", self.api_savat),
            web.post("/api/istak", self.api_istak),
            web.post("/api/manzil", self.api_manzil),
            web.get("/api/qidiruv", self.api_qidiruv),
        ]

    async def api_qidiruv(self, request: web.Request) -> web.Response:
        """Ma'no bo'yicha qidiruv: {"ids": [mahsulot id, ...]} eng o'xshashidan boshlab."""
        from .qidiruv import client_ip
        q = (request.query.get("q") or "").strip()
        if not q or len(q) > 200 or self.qidiruv is None or not self.qidiruv.ready:
            return web.json_response({"ids": []})
        if not self._q_rate.ok(client_ip(request.headers, request.remote)):
            return web.json_response({"ids": [], "error": "Juda ko'p qidiruv, biroz kuting."}, status=429)
        try:
            found = await self.qidiruv.search(q)
        except Exception:
            log.exception("Ma'no bo'yicha qidiruv xatosi")
            return web.json_response({"ids": []})
        return web.json_response({"ids": [pid for pid, _ in found]}, headers={"Cache-Control": "no-store"})

    async def api_ai(self, request: web.Request) -> web.Response:
        """Ilovadagi AI yordamchi: matn va/yoki rasm -> AI javobi + topilgan mahsulotlar."""
        if self.on_ai is None:
            return web.json_response({"ok": False, "error": "AI yordamchi hozir o'chiq."}, status=503)
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return web.json_response({"ok": False, "error": "So'rov noto'g'ri"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"ok": False, "error": "So‘rov noto‘g‘ri"}, status=400)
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
            lang = body.get("lang") if body.get("lang") in APP_LANGS else "uz"
            answer, products = await self.on_ai(user, text, image, lang)
        except Exception:
            log.exception("Ilova AI javobi xatosi")
            return web.json_response({"ok": False, "error": "Texnik xato. Birozdan so'ng qayta urinib ko'ring."},
                                     status=500)
        return web.json_response({"ok": True, "answer": answer,
                                  "products": [p.public() for p in products
                                               if self.catalog.photo_path(p.id).exists()]})

    async def _user(self, request: web.Request) -> tuple[dict | None, dict, web.Response | None]:
        """So'rovdan initData'ni tekshiradi: (telegram foydalanuvchi, body, xato javobi)."""
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return None, {}, web.json_response({"ok": False, "error": "So'rov noto'g'ri"}, status=400)
        try:
            return verify_init_data(body.get("initData", ""), self.bot_token), body, None
        except InitDataError as e:
            return None, body, web.json_response({"ok": False, "error": f"Telegram tekshiruvi o'tmadi ({e})."},
                                                 status=403)

    async def api_hudud(self, request: web.Request) -> web.Response:
        """Viloyat/tuman/mahalla ro'yxati (siqilgan JSON, brauzer keshlaydi)."""
        if self.hududlar is None:
            raise web.HTTPNotFound()
        return web.Response(body=self.hududlar.gz, content_type="application/json", charset="utf-8",
                            headers={"Content-Encoding": "gzip", "Cache-Control": "public, max-age=86400"})

    async def api_men(self, request: web.Request) -> web.Response:
        """Foydalanuvchi ro'yxatdan o'tganmi: {"ok": true, "user": {...} yoki null}."""
        user, _, err = await self._user(request)
        if err:
            return err
        uid = int(user["id"])
        prof = self.store.get_user(uid) if self.store else None
        rol = self.store.role(uid) if self.store else None   # admin/xodim: panel tugmasi chiqadi
        return web.json_response({
            "ok": True, "user": prof, "rol": rol,
            "punkt": p.public() if (p := self._punkt(uid)) else None,   # tanlangan BTS punkti
            "istaklar": [p for p in self.store.istaklar(uid) if self.catalog.get(p)] if self.store else [],
            "savat": {str(k): v for k, v in self.store.get_savat(uid).items()} if self.store else {},
        }, headers={"Cache-Control": "no-store"})

    def _punkt(self, uid: int):
        """Mijoz tanlagan BTS punkti (bts.Punkt) yoki None. users.manzil = {"punkt": "0101"}."""
        m = self.store.get_manzil(uid) if self.store else None
        return self.bts.get(m.get("punkt")) if (m and self.bts is not None) else None

    async def api_bts(self, request: web.Request) -> web.Response:
        """BTS Express punktlari ro'yxati (siqilgan JSON, brauzer keshlaydi)."""
        if self.bts is None:
            raise web.HTTPNotFound()
        return web.Response(body=self.bts.gz, content_type="application/json", charset="utf-8",
                            headers={"Content-Encoding": "gzip", "Cache-Control": "public, max-age=21600"})

    async def xarita_tile(self, request: web.Request) -> web.StreamResponse:
        """Xarita rasmi (OSM tile) server orqali: diskda keshlanadi, OSM'ga ilova nomi bilan so'raladi.
        Telegram ichidagi brauzerlar Referer yubormagani uchun OSM ularni to'g'ridan-to'g'ri bloklaydi (403)."""
        z, x, y = (int(request.match_info[k]) for k in ("z", "x", "y"))
        if not (0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise web.HTTPNotFound()
        path = TILE_DIR / str(z) / str(x) / f"{y}.png"
        hdr = {"Cache-Control": "public, max-age=604800"}
        try:
            fresh = time.time() - path.stat().st_mtime < TILE_TTL
        except OSError:
            fresh = None                    # keshda yo'q
        if fresh:
            return web.FileResponse(path, headers=hdr)
        try:
            data = await self._tile_fetch(z, x, y)
        except Exception as e:
            if fresh is not None:           # OSM javob bermadi: eskirgan keshni beramiz
                return web.FileResponse(path, headers=hdr)
            log.warning("xarita rasmi olinmadi %s/%s/%s: %s", z, x, y, e)
            raise web.HTTPBadGateway()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        except OSError as e:
            log.warning("xarita keshiga yozilmadi: %s", e)
        return web.Response(body=data, content_type="image/png", headers=hdr)

    async def _tile_fetch(self, z: int, x: int, y: int) -> bytes:
        import aiohttp
        if self._tile_http is None or self._tile_http.closed:
            self._tile_http = aiohttp.ClientSession(
                headers={"User-Agent": TILE_UA}, timeout=aiohttp.ClientTimeout(total=15))
        async with self._tile_sem:          # OSM qoidasi: bir vaqtda oz ulanish
            async with self._tile_http.get(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png") as r:
                data = await r.read()
                if r.status != 200 or not data.startswith(b"\x89PNG"):
                    raise RuntimeError(f"OSM {r.status}")
                return data

    async def xarita_asset(self, request: web.Request) -> web.StreamResponse:
        """Xarita kutubxonasi (Leaflet) fayllari: web/xarita/."""
        path = WEB_DIR / "xarita" / request.match_info["name"]
        if not path.is_file():
            raise web.HTTPNotFound()
        resp = web.FileResponse(path)
        resp.headers["Cache-Control"] = "public, max-age=604800"
        return resp

    def _sync_ok(self, uid: int) -> bool:
        now = time.time()
        q = [t for t in self._sync_recent.get(uid, []) if now - t < 60]
        if len(q) >= 60:
            return False
        q.append(now)
        self._sync_recent[uid] = q
        if len(self._sync_recent) > 5000:
            self._sync_recent = {k: v for k, v in self._sync_recent.items() if v and now - v[-1] < 60}
        return True

    async def _synced_user(self, request: web.Request) -> tuple[int | None, dict, web.Response | None]:
        user, body, err = await self._user(request)
        if err:
            return None, body, err
        if self.store is None:
            return None, body, web.json_response({"ok": False}, status=503)
        uid = int(user["id"])
        if not self._sync_ok(uid):
            return None, body, web.json_response({"ok": False, "error": "Juda tez. Birozdan so'ng."}, status=429)
        return uid, body, None

    async def api_mahsulot(self, request: web.Request) -> web.Response:
        """Mahsulot sahifasi: tavsif, qoldiq, nechta odam savatida, o'xshash mahsulotlar."""
        pid = int(request.match_info["pid"])
        p = self.catalog.get(pid)
        if p is None:
            raise web.HTTPNotFound()
        ids = self.qidiruv.oxshash(pid, 24) if self.qidiruv is not None else []
        if len(ids) < 6:   # vektor yo'q bo'lsa: shu bo'limdagilar
            ids += [q.id for q in self.catalog.all() if q.kategoriya == p.kategoriya and q.id != pid and q.id not in ids]
        ids = [q for q in ids if self.catalog.photo_path(q).exists()][:12]
        return web.json_response({
            "id": pid, "tavsif": p.tavsif, "note": p.note, "q": p.qoldiq,
            "savatda": self.store.savatdagilar(pid) if self.store else 0,
            "oxshash": ids,
        }, headers={"Cache-Control": "no-store"})

    async def api_savat(self, request: web.Request) -> web.Response:
        """Ilova savatchasi serverga (butunligicha): {items: {id: soni}}."""
        uid, body, err = await self._synced_user(request)
        if err:
            return err
        raw = body.get("items")
        if not isinstance(raw, dict) or len(raw) > MAX_ITEMS:
            return web.json_response({"ok": False}, status=400)
        items = {}
        for k, v in raw.items():
            try:
                pid, qty = int(k), int(v)
            except (TypeError, ValueError):
                continue
            if 1 <= qty <= MAX_QTY and self.catalog.get(pid):
                items[pid] = qty
        self.store.set_savat(uid, items)
        return web.json_response({"ok": True})

    async def api_istak(self, request: web.Request) -> web.Response:
        """Istaklar: {id, on: true/false}."""
        uid, body, err = await self._synced_user(request)
        if err:
            return err
        try:
            pid = int(body.get("id"))
        except (TypeError, ValueError):
            return web.json_response({"ok": False}, status=400)
        on = bool(body.get("on"))
        if on and (self.catalog.get(pid) is None or len(self.store.istaklar(uid)) >= 500):
            return web.json_response({"ok": False}, status=400)
        self.store.set_istak(uid, pid, on)
        return web.json_response({"ok": True})

    async def api_manzil(self, request: web.Request) -> web.Response:
        """Yetkazish: mijoz xaritadan tanlagan BTS punkti {punkt: "0101"}."""
        uid, body, err = await self._synced_user(request)
        if err:
            return err
        if self.store.get_user(uid) is None:
            return web.json_response({"ok": False, "error": "Avval ro'yxatdan o'ting.", "royxat": True}, status=403)
        p = self.bts.get(body.get("punkt")) if self.bts is not None else None
        if p is None:
            return web.json_response({"ok": False, "error": "BTS punktini ro'yxatdan tanlang."}, status=400)
        self.store.set_manzil(uid, {"punkt": p.kod})
        return web.json_response({"ok": True, "punkt": p.public()})

    async def api_royxat(self, request: web.Request) -> web.Response:
        """Ro'yxatdan o'tish (yoki ma'lumotni yangilash): ism, familiya, telefon, viloyat, tuman, mahalla."""
        user, body, err = await self._user(request)
        if err:
            return err
        if self.store is None or self.hududlar is None:
            return web.json_response({"ok": False, "error": "Ro'yxatdan o'tish hozir o'chiq."}, status=503)
        uid = int(user["id"])
        now = time.time()
        q = [t for t in self._reg_recent.get(uid, []) if now - t < 600]
        if len(q) >= 10:
            return web.json_response({"ok": False, "error": "Juda ko'p urinish. Birozdan so'ng qayta urinib ko'ring."},
                                     status=429)
        q.append(now)
        self._reg_recent[uid] = q
        if len(self._reg_recent) > 5000:
            self._reg_recent = {k: v for k, v in self._reg_recent.items() if v and now - v[-1] < 600}
        prof = {
            "ism": clean(body.get("ism"), 40), "familiya": clean(body.get("familiya"), 40),
            "telefon": norm_phone(str(body.get("telefon") or "")),
            "viloyat": clean(body.get("viloyat"), 80), "tuman": clean(body.get("tuman"), 120),
            "mahalla": clean(body.get("mahalla"), 120),
        }
        if not NAME_RE.match(prof["ism"]) or not NAME_RE.match(prof["familiya"]):
            return web.json_response({"ok": False, "error": "Ism va familiyani to'g'ri yozing."}, status=400)
        if not prof["telefon"]:
            return web.json_response({"ok": False, "error": "Telefon raqamini to'liq yozing."}, status=400)
        if not self.hududlar.tekshir(prof["viloyat"], prof["tuman"], prof["mahalla"]):
            return web.json_response({"ok": False, "error": "Viloyat, tuman va mahallani ro'yxatdan tanlang."},
                                     status=400)
        self.store.save_user(uid, prof)
        if self.on_register:
            try:
                await self.on_register(user, prof)
            except Exception:   # CRM ishlamasa ham ro'yxatdan o'tish saqlanadi
                log.exception("Ro'yxatdan o'tgan mijoz CRM'ga yozilmadi (uid=%s)", uid)
        return web.json_response({"ok": True, "user": prof})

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
        products = [p.public() for p in items if self.catalog.photo_path(p.id).exists()]   # "q": sotuvga ochiq qoldiq
        used = {p["kategoriya"] for p in products}
        return web.json_response({
            "business": self.business_name,
            "kategoriyalar": [k for k in KATEGORIYALAR if k in used],
            "bolimlar": self.catalog.bolimlar.public(products),   # daraxt: {id, p: ota, nom, ru/en/kr, n, img}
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
        if not isinstance(body, dict):
            return web.json_response({"ok": False, "error": "So‘rov noto‘g‘ri"}, status=400)
        try:
            user = verify_init_data(body.get("initData", ""), self.bot_token)
        except InitDataError as e:
            return web.json_response({"ok": False, "error": f"Telegram tekshiruvi o'tmadi ({e})."}, status=403)
        hold_id = body.get("request_id", "")
        if not isinstance(hold_id, str) or not HOLD_KEY.fullmatch(hold_id):
            return web.json_response({"ok": False, "error": "Ilovani qayta ochib, yana urinib ko‘ring."}, status=400)
        customer = int(user["id"])
        if not self._rate_ok(customer):
            return web.json_response({"ok": False, "error": "Juda ko'p buyurtma. Birozdan so'ng urinib ko'ring."},
                                     status=429)
        prof = self.store.get_user(int(user["id"])) if self.store else None
        if self.store is not None and prof is None:
            return web.json_response({"ok": False, "error": "Avval ro'yxatdan o'ting.", "royxat": True}, status=403)
        try:
            lines = build_lines(self.catalog, body.get("items"))
        except ValueError as e:   # StockError (qoldiq yetmaydi) -> 409, boshqasi -> 400
            return web.json_response({"ok": False, "error": str(e)}, status=409 if isinstance(e, StockError) else 400)
        uid = int(user["id"])
        yetkazish = "pochta" if body.get("yetkazish") == "pochta" else "dokon"
        bp = self._punkt(uid) if yetkazish == "pochta" else None   # BTS punkti (mijoz xaritadan tanlagan)
        joy = prof                                                   # ro'yxatdagi joyi (viloyat, tuman, mahalla)
        form = {
            "ism": f"{prof['ism']} {prof['familiya']}" if prof else clean(body.get("ism"), 80),
            "telefon": prof["telefon"] if prof else norm_phone(body.get("telefon", "")),
            "hudud": self.hududlar.matn(joy["viloyat"], joy["tuman"], joy["mahalla"]) if joy and self.hududlar else "",
            "yetkazish": yetkazish,
            "manzil": clean(body.get("manzil"), 300),
            "izoh": clean(body.get("izoh"), 500),
        }
        if not form["ism"] or not form["telefon"]:
            return web.json_response({"ok": False, "error": "Ism va telefon raqamini to'g'ri kiriting."}, status=400)
        if yetkazish == "pochta":   # BTS Express orqali: tanlangan punktga jo'natiladi
            if bp is None:
                return web.json_response({"ok": False, "error": "Yetkazish uchun BTS punktini tanlang.",
                                          "punkt": True}, status=400)
            form["manzil"] = bp.matn()
        # Bir xil so'rov (request_id) qayta kelsa, ikkinchi buyurtma ochilmaydi
        signature = hashlib.sha256(json.dumps(
            [form, sorted((line.pid, line.qty) for line in lines)], sort_keys=True
        ).encode()).hexdigest()
        try:
            hold = self.inventory.begin_hold(hold_id, customer, signature,
                                             [(ln.pid, ln.qty, ln.name) for ln in lines], self.hold_seconds)
        except HoldExpired as exc:
            return web.json_response({"ok": False, "error": str(exc), "new_request": True}, status=409)
        except StockError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=409)
        crm_id = hold["crm_id"]
        if crm_id:
            return web.json_response({"ok": True, "order": crm_id[:6].upper(), "reserved_until": hold["expires_at"]})
        try:
            crm_id = await self.on_order(user, lines, {**form, "hold_id": hold_id, "reserved_until": hold["expires_at"]})
            self.inventory.accept_hold(hold_id, crm_id)
        except Exception:
            log.exception("Ilova buyurtmasi saqlanmadi")
            # CRM'ga yozilmadi: band bo'shatiladi, mijoz bir soat kutib qolmasin (ilova yangi so'rov bilan qayta yuboradi)
            self.inventory.release_pending(hold_id)
            return web.json_response({"ok": False, "error": "Texnik xato. Iltimos, botga yozing yoki qo'ng'iroq "
                                                            "qiling.", "new_request": True}, status=500)
        if self.store is not None:
            self.store.set_savat(uid, {})
        return web.json_response({"ok": True, "order": crm_id[:6].upper(), "reserved_until": hold["expires_at"]})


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
