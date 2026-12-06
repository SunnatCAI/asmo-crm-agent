"""Admin panel API (ilova ichida). Admin Telegram user ID bo'yicha aniqlanadi: har so'rovda Telegram imzolagan
initData tekshiriladi va user ID adminlar ro'yxatida bo'lishi shart."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo

from aiohttp import web

from .katalog import KATEGORIYALAR, match_kategoriya
from .report import build_report, last_week
from .shop import InitDataError, clean, verify_init_data
from .twenty import TwentyError

log = logging.getLogger(__name__)

BILIM_FILES = {"xizmatlar.md": "Do'kon ma'lumotlari", "narxlar.md": "Narxlar",
               "savol-javob.md": "Savol-javoblar", "uslub.md": "Bot uslubi"}
STAGES = [("NEW", "Yangi so'rov"), ("SCREENING", "Bog'lanildi"), ("MEETING", "Kelishildi"),
          ("PROPOSAL", "Zaklat olindi"), ("TAYYORLANMOQDA", "Tayyorlanmoqda"), ("TAYYOR", "Tayyor"),
          ("CUSTOMER", "Topshirildi"), ("BEKOR", "Bekor qilindi")]
MAX_PHOTO = 15 * 1024 * 1024
UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def parse_price(raw) -> int | None:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return int(digits) if digits else None


def micros(field) -> int:
    return int((field or {}).get("amountMicros") or 0) // 1_000_000


class Admin:
    def __init__(self, *, store, twenty, worker, bot_token: str, bilim_dir: Path, timezone: str,
                 describe: Callable[[bytes, str, str], Awaitable[tuple[str, str]]]):
        self.store, self.catalog, self.twenty, self.worker = store, store.catalog, twenty, worker
        self.bot_token, self.bilim_dir, self.tz = bot_token, bilim_dir, timezone
        self.describe = describe
        self.tasks: set[asyncio.Task] = set()

    # ---------- Kirish ----------
    def user(self, request: web.Request) -> dict:
        init = request.headers.get("X-Init-Data", "")
        try:
            u = verify_init_data(init, self.bot_token)
        except InitDataError as e:
            raise web.HTTPForbidden(text=f"Telegram tekshiruvi o'tmadi ({e})") from None
        if not self.store.is_admin(int(u["id"])):
            raise web.HTTPForbidden(text="Siz admin emassiz")
        return u

    def routes(self) -> list[web.RouteDef]:
        p = "/api/admin"
        return [
            web.get(p + "/me", self.me),
            web.get(p + "/mahsulotlar", self.products),
            web.post(p + "/mahsulot", self.product_create),
            web.post(p + "/mahsulot/{pid:\\d+}", self.product_update),
            web.post(p + "/mahsulot/{pid:\\d+}/rasm", self.product_photo),
            web.post(p + "/mahsulot/{pid:\\d+}/bur", self.product_rotate),
            web.post(p + "/mahsulot/{pid:\\d+}/ochir", self.product_delete),
            web.get(p + "/buyurtmalar", self.orders),
            web.post(p + "/buyurtma/{oid}/bosqich", self.order_stage),
            web.get(p + "/hisobot", self.report),
            web.get(p + "/bilim", self.bilim_get),
            web.post(p + "/bilim", self.bilim_set),
            web.get(p + "/adminlar", self.admins),
            web.post(p + "/adminlar", self.admin_add),
            web.post(p + "/adminlar/{uid:\\d+}/ochir", self.admin_remove),
        ]

    async def me(self, request: web.Request) -> web.Response:
        init = request.headers.get("X-Init-Data", "")
        try:
            u = verify_init_data(init, self.bot_token)
        except InitDataError:
            return web.json_response({"admin": False})
        ok = self.store.is_admin(int(u["id"]))
        if ok:   # ismi ro'yxatda bo'lmasa, Telegram'dagi ismini yozib qo'yamiz
            self.store.add_admin(int(u["id"]), " ".join(filter(None, [u.get("first_name"), u.get("last_name")])))
        return web.json_response({"admin": ok, "id": u["id"], "kategoriyalar": KATEGORIYALAR,
                                  "bosqichlar": STAGES, "bilim": BILIM_FILES})

    def _bg(self, coro) -> None:
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    # ---------- Mahsulotlar ----------
    def _product(self, p) -> dict:
        d = p.public()
        d.update(self.catalog.admin_info(p.id), tavsif=p.tavsif,
                 rasm=self.catalog.photo_path(p.id).exists(), asl=self.catalog.original_path(p.id).exists())
        return d

    async def products(self, request: web.Request) -> web.Response:
        self.user(request)
        return web.json_response({"products": [self._product(p) for p in self.catalog.all()]})

    async def _read_form(self, request: web.Request) -> tuple[dict, bytes | None]:
        fields, photo = {}, None
        reader = await request.multipart()
        async for part in reader:
            if part.name == "rasm":
                photo = await part.read(decode=False)
                if len(photo) > MAX_PHOTO:
                    raise web.HTTPBadRequest(text="Rasm juda katta (15 MB dan oshmasin)")
            else:
                fields[part.name] = (await part.text())[:2000]
        return fields, photo

    async def _after_photo(self, pid: int, data: bytes, describe_too: bool) -> None:
        try:
            await self.worker.set_original(pid, data)
        except Exception:
            log.exception("Yangi rasmga ishlov berilmadi #%s", pid)
        if describe_too:
            p = self.catalog.get(pid)
            src = self.catalog.original_path(pid)
            if p and src.exists():
                tavsif, kat = await self.describe(src.read_bytes(), "image/jpeg", p.name)
                if tavsif and not p.tavsif:
                    self.catalog.set_tavsif(pid, tavsif)
                if kat and not p.kategoriya:
                    self.catalog.set_kategoriya(pid, kat)

    async def product_create(self, request: web.Request) -> web.Response:
        self.user(request)
        f, photo = await self._read_form(request)
        name = clean(f.get("nom"), 120)
        if not name or not photo:
            return web.json_response({"ok": False, "error": "Rasm va nom kerak"}, status=400)
        kat = f.get("kategoriya", "")
        p = self.catalog.create(name, parse_price(f.get("narx")), (f.get("izoh") or "").strip()[:500],
                                kat if kat in KATEGORIYALAR else "")
        self.catalog.set_photo_state(p.id, ishlov="jarayonda")
        self._bg(self._after_photo(p.id, photo, describe_too=True))
        return web.json_response({"ok": True, "product": self._product(p)})

    async def product_update(self, request: web.Request) -> web.Response:
        self.user(request)
        pid = int(request.match_info["pid"])
        p = self.catalog.get(pid)
        if not p:
            raise web.HTTPNotFound(text="Mahsulot topilmadi")
        b = await request.json()
        name = clean(b.get("nom", p.name), 120) or p.name
        kat = b.get("kategoriya", p.kategoriya)
        p = self.catalog.update_fields(pid, name, parse_price(b.get("narx")) if "narx" in b else p.price,
                                       str(b.get("izoh", p.note)).strip()[:500],
                                       kat if kat in KATEGORIYALAR else match_kategoriya(kat),
                                       str(b.get("tavsif", p.tavsif)).strip()[:1000])
        return web.json_response({"ok": True, "product": self._product(p)})

    async def product_photo(self, request: web.Request) -> web.Response:
        self.user(request)
        pid = int(request.match_info["pid"])
        if not self.catalog.get(pid):
            raise web.HTTPNotFound(text="Mahsulot topilmadi")
        _, photo = await self._read_form(request)
        if not photo:
            return web.json_response({"ok": False, "error": "Rasm tanlanmadi"}, status=400)
        self.catalog.set_photo_state(pid, ishlov="jarayonda")
        self.catalog.set_tavsif(pid, "")      # yangi rasmga yangi tavsif
        self._bg(self._after_photo(pid, photo, describe_too=True))
        return web.json_response({"ok": True})

    async def _reprocess_bg(self, pid: int) -> None:
        self.catalog.set_photo_state(pid, ishlov="jarayonda")
        self._bg(self.worker.reprocess(pid))

    async def product_rotate(self, request: web.Request) -> web.Response:
        self.user(request)
        pid = int(request.match_info["pid"])
        st = self.catalog.admin_info(pid)
        if not st or not self.catalog.original_path(pid).exists():
            raise web.HTTPNotFound(text="Asl rasm topilmadi")
        deg = int((await request.json()).get("deg", 90))
        self.catalog.set_photo_state(pid, rotate=(st["rotate"] + deg) % 360)
        await self._reprocess_bg(pid)
        return web.json_response({"ok": True})

    async def product_delete(self, request: web.Request) -> web.Response:
        self.user(request)
        p = self.catalog.deactivate(int(request.match_info["pid"]))
        return web.json_response({"ok": bool(p)})

    # ---------- Buyurtmalar ----------
    async def orders(self, request: web.Request) -> web.Response:
        self.user(request)
        try:
            data = await self.twenty.request(
                "GET", "/rest/opportunities?limit=60&depth=1&order_by=createdAt%5BDescNullsLast%5D")
        except TwentyError as e:
            return web.json_response({"ok": False, "error": f"CRM bilan bog'lanib bo'lmadi: {e}"[:300]}, status=502)
        out = []
        for o in data.get("data", {}).get("opportunities", []):
            pc = o.get("pointOfContact") or {}
            nm = pc.get("name") or {}
            ph = pc.get("phones") or {}
            phone = (ph.get("primaryPhoneCallingCode") or "") + (ph.get("primaryPhoneNumber") or "")
            out.append({"id": o["id"], "nom": o.get("name") or "", "bosqich": o.get("stage") or "NEW",
                        "summa": micros(o.get("amount")), "tolangan": micros(o.get("tolangan")),
                        "qoldiq": micros(o.get("qoldiq")), "izoh": o.get("izoh") or "",
                        "mijoz": " ".join(filter(None, [nm.get("firstName"), nm.get("lastName")])),
                        "telefon": phone if ph.get("primaryPhoneNumber") else "",
                        "telegram": pc.get("telegram") or "", "sana": o.get("createdAt") or ""})
        return web.json_response({"ok": True, "orders": out})

    async def order_stage(self, request: web.Request) -> web.Response:
        self.user(request)
        stage = (await request.json()).get("stage")
        if not UUID_RE.fullmatch(request.match_info["oid"]):   # CRM yo'liga boshqa narsa qo'shib bo'lmasin
            return web.json_response({"ok": False, "error": "Buyurtma ID noto'g'ri"}, status=400)
        if stage not in dict(STAGES):
            return web.json_response({"ok": False, "error": "Bosqich noto'g'ri"}, status=400)
        try:
            await self.twenty.request("PATCH", f"/rest/opportunities/{request.match_info['oid']}", {"stage": stage})
        except TwentyError as e:
            return web.json_response({"ok": False, "error": str(e)[:300]}, status=502)
        return web.json_response({"ok": True})

    # ---------- Hisobot ----------
    async def report(self, request: web.Request) -> web.Response:
        self.user(request)
        if request.query.get("davr") == "joriy":
            today = datetime.now(ZoneInfo(self.tz)).date()
            start, end = today - timedelta(days=today.weekday()), today
        else:
            start, end = last_week(self.tz)
        try:
            text = await build_report(self.twenty, start, end, self.tz)
        except TwentyError as e:
            return web.json_response({"ok": False, "error": str(e)[:300]}, status=502)
        return web.json_response({"ok": True, "text": text.replace("*", "")})

    # ---------- Bilim bazasi ----------
    async def bilim_get(self, request: web.Request) -> web.Response:
        self.user(request)
        files = {}
        for name in BILIM_FILES:
            p = self.bilim_dir / name
            files[name] = p.read_text(encoding="utf-8") if p.exists() else ""
        return web.json_response({"files": files})

    async def bilim_set(self, request: web.Request) -> web.Response:
        u = self.user(request)
        b = await request.json()
        name, text = b.get("name"), str(b.get("text", ""))
        if name not in BILIM_FILES or len(text) > 60_000:
            return web.json_response({"ok": False, "error": "Fayl noto'g'ri"}, status=400)
        p = self.bilim_dir / name
        try:
            if p.exists():   # bitta oldingi nusxa
                (self.bilim_dir / (name + ".oldingi")).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            tmp = p.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(p)
        except OSError as e:
            return web.json_response({"ok": False, "error": f"Saqlab bo'lmadi: {e}"}, status=500)
        log.info("Bilim bazasi o'zgardi: %s (admin %s)", name, u["id"])
        return web.json_response({"ok": True})

    # ---------- Adminlar ----------
    async def admins(self, request: web.Request) -> web.Response:
        u = self.user(request)
        return web.json_response({"admins": self.store.admins(), "me": u["id"]})

    async def admin_add(self, request: web.Request) -> web.Response:
        u = self.user(request)
        b = await request.json()
        try:
            uid = int(str(b.get("user_id", "")).strip())
        except ValueError:
            return web.json_response({"ok": False, "error": "User ID raqam bo'lishi kerak"}, status=400)
        if uid <= 0:
            return web.json_response({"ok": False, "error": "User ID noto'g'ri"}, status=400)
        self.store.add_admin(uid, clean(b.get("name"), 60), int(u["id"]))
        return web.json_response({"ok": True})

    async def admin_remove(self, request: web.Request) -> web.Response:
        u = self.user(request)
        uid = int(request.match_info["uid"])
        if uid == int(u["id"]):
            return web.json_response({"ok": False, "error": "O'zingizni o'chira olmaysiz"}, status=400)
        if len(self.store.admins()) <= 1:
            return web.json_response({"ok": False, "error": "Oxirgi adminni o'chirib bo'lmaydi"}, status=400)
        self.store.remove_admin(uid)
        return web.json_response({"ok": True})
