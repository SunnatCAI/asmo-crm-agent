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

from .bolimlar import MATERIALLAR, RANGLAR, YOSHLAR, BolimError
from .inventory import Inventory, StockError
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


def parse_qoldiq(raw) -> int | None:
    """Omborda necha dona: bo'sh = hisoblanmaydi (None), aks holda 0..99999."""
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return min(int(digits), 99_999) if digits else None


def micros(field) -> int:
    return int((field or {}).get("amountMicros") or 0) // 1_000_000


def users_xlsx(rows: list[dict], tz: str) -> bytes:
    """Ro'yxatdan o'tganlar jadvali (.xlsx): sarlavha qalin, qotirilgan, filtrli."""
    import io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Mijozlar"
    head = ["№", "Ism", "Familiya", "Telefon", "Viloyat", "Shahar / tuman", "Mahalla", "Telegram", "Telegram ID",
            "Ro'yxatdan o'tgan"]
    ws.append(head)
    for i, r in enumerate(rows, 1):
        ws.append([i, r["ism"], r["familiya"], f"+998{r['telefon']}", r["viloyat"], r["tuman"], r["mahalla"],
                   r.get("telegram") or "", r["user_id"],
                   datetime.fromtimestamp(r["created_at"], ZoneInfo(tz)).replace(tzinfo=None)])
    fill = PatternFill("solid", fgColor="7B2FF7")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = fill
        c.alignment = Alignment(vertical="center")
    for c in ws["J"][1:]:
        c.number_format = "dd.mm.yyyy hh:mm"
    for col, w in zip("ABCDEFGHIJ", (5, 16, 18, 16, 24, 28, 26, 26, 14, 18)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class Admin:
    def __init__(self, *, store, twenty, worker, bot_token: str, bilim_dir: Path, timezone: str,
                 tasnif: Callable[..., Awaitable[dict]],
                 send_file: Callable[[int, bytes, str, str], Awaitable[None]] | None = None):
        self.store, self.catalog, self.twenty, self.worker = store, store.catalog, twenty, worker
        self.inventory = Inventory(self.catalog)
        self.bot_token, self.bilim_dir, self.tz = bot_token, bilim_dir, timezone
        self.tasnif = tasnif          # (pid, rasm baytlari, majbur=False): AI bo'lim, rang, yosh, material, tavsif
        self.ai_holat = {"ish": False, "jami": 0, "tayyor": 0, "xato": 0}   # hammasini AI bilan ajratish
        self.send_file = send_file      # (chat_id, fayl baytlari, fayl nomi, izoh): bot orqali yuborish
        self.tasks: set[asyncio.Task] = set()

    # ---------- Kirish ----------
    def user(self, request: web.Request, faqat_admin: bool = False) -> dict:
        """Telegram imzosini tekshiradi. Xodim ham o'tadi; faqat_admin=True bo'lsa faqat admin."""
        init = request.headers.get("X-Init-Data", "")
        try:
            u = verify_init_data(init, self.bot_token)
        except InitDataError as e:
            raise web.HTTPForbidden(text=f"Telegram tekshiruvi o'tmadi ({e})") from None
        rol = self.store.role(int(u["id"]))
        if rol is None:
            raise web.HTTPForbidden(text="Siz admin yoki xodim emassiz")
        if faqat_admin and rol != "admin":
            raise web.HTTPForbidden(text="Bu bo'lim faqat adminlar uchun")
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
            web.post(p + "/mahsulot/{pid:\\d+}/tasnif", self.product_tasnif),
            web.get(p + "/bolimlar", self.bolimlar),
            web.post(p + "/bolim", self.bolim_add),
            web.post(p + "/bolim/{bid:\\d+}", self.bolim_update),
            web.post(p + "/bolim/{bid:\\d+}/sur", self.bolim_move),
            web.post(p + "/bolim/{bid:\\d+}/ochir", self.bolim_delete),
            web.post(p + "/bolimlar/ai", self.bolimlar_ai),
            web.get(p + "/buyurtmalar", self.orders),
            web.post(p + "/buyurtma/{oid}/bosqich", self.order_stage),
            web.get(p + "/hisobot", self.report),
            web.get(p + "/bilim", self.bilim_get),
            web.post(p + "/bilim", self.bilim_set),
            web.get(p + "/mijozlar", self.users),
            web.post(p + "/mijozlar/excel", self.users_excel),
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
        rol = self.store.role(int(u["id"]))
        if rol:   # ismi ro'yxatda bo'lmasa, Telegram'dagi ismini yozib qo'yamiz
            self.store.set_member_name(int(u["id"]), " ".join(filter(None, [u.get("first_name"), u.get("last_name")])))
        return web.json_response({"admin": rol is not None, "rol": rol, "id": u["id"], "kategoriyalar": KATEGORIYALAR,
                                  "bosqichlar": STAGES, "bilim": BILIM_FILES,
                                  "ranglar": {k: list(v) for k, v in RANGLAR.items()}, "materiallar": MATERIALLAR,
                                  "yoshlar": YOSHLAR})

    def _bg(self, coro) -> None:
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    # ---------- Mahsulotlar ----------
    def _product(self, p) -> dict:
        d = p.public()
        d.update(self.catalog.admin_info(p.id), tavsif=p.tavsif, yol=self.catalog.bolimlar.path_text(p.bolim_id),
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
        if describe_too:   # tavsif bo'sh bo'lsa yoziladi; qo'lda tanlangan bo'limga tegilmaydi
            src = self.catalog.original_path(pid)
            if self.catalog.get(pid) and src.exists():
                await self.tasnif(pid, src.read_bytes())

    def _photo_bytes(self, pid: int) -> bytes:
        for src in (self.catalog.original_path(pid), self.catalog.photo_path(pid)):
            if src.exists():
                return src.read_bytes()
        return b""

    def _bolim_fields(self, b: dict) -> dict:
        """So'rovdagi bo'lim va filtr maydonlari (faqat yuborilganlari)."""
        kw = {}
        if "bolim" in b:
            try:
                kw["bolim"] = int(b["bolim"]) if str(b["bolim"]).strip() else None
            except ValueError:
                raise web.HTTPBadRequest(text="Bo'lim noto'g'ri") from None
        for k in ("rang", "yosh", "material"):
            if k in b:
                kw[k] = b[k]
        return kw

    async def product_create(self, request: web.Request) -> web.Response:
        self.user(request)
        f, photo = await self._read_form(request)
        name = clean(f.get("nom"), 120)
        if not name or not photo:
            return web.json_response({"ok": False, "error": "Rasm va nom kerak"}, status=400)
        kat = f.get("kategoriya", "")
        p = self.catalog.create(name, parse_price(f.get("narx")), (f.get("izoh") or "").strip()[:500],
                                kat if kat in KATEGORIYALAR else "")
        if f.get("qoldiq", "").strip():
            p = self.catalog.set_qoldiq(p.id, parse_qoldiq(f.get("qoldiq")))
        if f.get("bolim", "").strip():   # bo'sh = AI o'zi tanlaydi
            try:
                self.catalog.bolimlar.set_product(p.id, **self._bolim_fields({"bolim": f["bolim"]}))
            except BolimError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=400)
            p = self.catalog.get(p.id)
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
                                       kat if kat in KATEGORIYALAR or "kategoriya" not in b else match_kategoriya(kat),
                                       str(b.get("tavsif", p.tavsif)).strip()[:1000])
        if "qoldiq" in b:   # bo'sh = hisoblanmaydi; son = sotuvga ochiq (band qilinganlarsiz)
            try:
                p = self.catalog.set_qoldiq(pid, parse_qoldiq(b.get("qoldiq")))
            except ValueError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=409)
        kw = self._bolim_fields(b)
        if kw:
            try:
                self.catalog.bolimlar.set_product(pid, **kw)
            except BolimError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=400)
            p = self.catalog.get(pid)
        return web.json_response({"ok": True, "product": self._product(p)})

    async def product_tasnif(self, request: web.Request) -> web.Response:
        """Bitta mahsulotni AI qayta ajratadi (bo'lim ham almashadi). Javob kutiladi (bir necha soniya)."""
        self.user(request)
        pid = int(request.match_info["pid"])
        data = self._photo_bytes(pid)
        if not self.catalog.get(pid) or not data:
            raise web.HTTPNotFound(text="Mahsulot yoki rasmi topilmadi")
        r = await self.tasnif(pid, data, majbur=True)
        if not r:
            return web.json_response({"ok": False, "error": "AI javob bermadi, keyinroq urinib ko'ring"}, status=502)
        return web.json_response({"ok": True, "product": self._product(self.catalog.get(pid))})

    # ---------- Bo'limlar daraxti ----------
    async def bolimlar(self, request: web.Request) -> web.Response:
        self.user(request)
        bol = self.catalog.bolimlar
        n = bol.counts()
        rows = [dict(b, n=n.get(b["id"], 0)) for b in bol.rows()]
        return web.json_response({"bolimlar": rows, "ai": self.ai_holat})

    async def _bolim_call(self, request: web.Request, fn) -> web.Response:
        self.user(request, faqat_admin=True)
        try:
            b = await request.json()
        except Exception:
            b = {}
        try:
            out = fn(b or {})
        except (BolimError, ValueError, TypeError) as e:
            return web.json_response({"ok": False, "error": str(e) if isinstance(e, BolimError) else "Ma'lumot noto'g'ri"},
                                     status=400)
        return web.json_response({"ok": True, **(out or {})})

    @staticmethod
    def _names(b: dict) -> tuple[str, str, str, str]:
        return tuple(clean(b.get(k), 60) for k in ("nom", "ru", "en", "kr"))

    async def bolim_add(self, request: web.Request) -> web.Response:
        def fn(b):
            parent = b.get("parent")
            return {"id": self.catalog.bolimlar.add(int(parent) if parent not in (None, "") else None, *self._names(b))}
        return await self._bolim_call(request, fn)

    async def bolim_update(self, request: web.Request) -> web.Response:
        bid = int(request.match_info["bid"])

        def fn(b):
            rasm = b.get("rasm")
            rasm = int(rasm) if str(rasm or "").isdigit() else None
            if rasm is not None and not self.catalog.get(rasm):
                raise BolimError("Rasm uchun mahsulot topilmadi")
            self.catalog.bolimlar.update(bid, *self._names(b), rasm=rasm)
        return await self._bolim_call(request, fn)

    async def bolim_move(self, request: web.Request) -> web.Response:
        bid = int(request.match_info["bid"])
        return await self._bolim_call(request, lambda b: self.catalog.bolimlar.move(bid, int(b.get("d", 1))))

    async def bolim_delete(self, request: web.Request) -> web.Response:
        bid = int(request.match_info["bid"])
        return await self._bolim_call(request, lambda b: {"kochdi": self.catalog.bolimlar.delete(bid)})

    async def bolimlar_ai(self, request: web.Request) -> web.Response:
        """Hamma mahsulotni (yoki faqat hali ajratilmaganlarini) AI rasmga qarab bo'limlarga ajratadi. Fonda."""
        self.user(request, faqat_admin=True)
        if self.ai_holat["ish"]:
            return web.json_response({"ok": False, "error": "AI hozir ishlayapti"}, status=409)
        try:
            b = await request.json()
        except Exception:
            b = {}
        hammasi = bool((b or {}).get("hammasi"))
        ids = [r[0] for r in self.catalog.db.execute(
            "SELECT id FROM products WHERE active=1" + ("" if hammasi else " AND tasnif_at IS NULL") + " ORDER BY id")]
        if not ids:
            return web.json_response({"ok": False, "error": "Ajratilmagan mahsulot qolmadi"}, status=400)
        self.ai_holat = {"ish": True, "jami": len(ids), "tayyor": 0, "xato": 0}
        self._bg(self._ai_hammasi(ids))
        return web.json_response({"ok": True, "ai": self.ai_holat})

    async def _ai_hammasi(self, ids: list[int]) -> None:
        try:
            for pid in ids:
                data = self._photo_bytes(pid)
                r = await self.tasnif(pid, data, majbur=True) if data else {}
                self.ai_holat["tayyor" if r else "xato"] += 1
                await asyncio.sleep(1.5)   # AI tarifi limitiga tushmaslik uchun
        except Exception:
            log.exception("Bo'limlarga ajratish to'xtadi")
        finally:
            self.ai_holat["ish"] = False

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
        holds = self.inventory.hold_statuses()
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
                        "telegram": pc.get("telegram") or "", "sana": o.get("createdAt") or "",
                        "band": holds.get(o["id"])})
        return web.json_response({"ok": True, "orders": out})

    async def order_stage(self, request: web.Request) -> web.Response:
        self.user(request)
        stage = (await request.json()).get("stage")
        if not UUID_RE.fullmatch(request.match_info["oid"]):   # CRM yo'liga boshqa narsa qo'shib bo'lmasin
            return web.json_response({"ok": False, "error": "Buyurtma ID noto'g'ri"}, status=400)
        if stage not in dict(STAGES):
            return web.json_response({"ok": False, "error": "Bosqich noto'g'ri"}, status=400)
        crm_id = request.match_info["oid"]
        target = {"CUSTOMER": "fulfilled", "BEKOR": "cancelled"}.get(stage)
        status = self.inventory.hold_statuses().get(crm_id)
        if status and status["state"] in {"fulfilled", "cancelled"} and status["state"] != target:
            return web.json_response({"ok": False, "error": "Buyurtma omborda yakunlangan."}, status=409)
        try:
            if target:
                self.inventory.change_hold(crm_id, target)
            await self.twenty.request("PATCH", f"/rest/opportunities/{crm_id}", {"stage": stage})
        except StockError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=409)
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
        self.user(request, faqat_admin=True)
        files = {}
        for name in BILIM_FILES:
            p = self.bilim_dir / name
            files[name] = p.read_text(encoding="utf-8") if p.exists() else ""
        return web.json_response({"files": files})

    async def bilim_set(self, request: web.Request) -> web.Response:
        u = self.user(request, faqat_admin=True)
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

    # ---------- Ilovada ro'yxatdan o'tgan mijozlar ----------
    async def users(self, request: web.Request) -> web.Response:
        self.user(request)
        tz = ZoneInfo(self.tz)
        out = []
        for u in self.store.users():
            u["sana"] = datetime.fromtimestamp(u.pop("created_at"), tz).strftime("%d.%m.%Y %H:%M")
            out.append(u)
        return web.json_response({"mijozlar": out})

    async def users_excel(self, request: web.Request) -> web.Response:
        """Mijozlar ro'yxatini Excel (.xlsx) qilib, adminning bot chatiga yuboradi. viloyat berilsa, faqat o'sha."""
        u = self.user(request)
        if self.send_file is None:
            return web.json_response({"ok": False, "error": "Fayl yuborish sozlanmagan"}, status=503)
        try:
            b = await request.json()
        except Exception:
            b = {}
        viloyat = clean((b or {}).get("viloyat"), 80)
        rows = [r for r in self.store.users() if not viloyat or r["viloyat"] == viloyat]
        if not rows:
            return web.json_response({"ok": False, "error": "Ro'yxat bo'sh"}, status=400)
        now = datetime.now(ZoneInfo(self.tz))
        data = await asyncio.to_thread(users_xlsx, rows, self.tz)
        name = f"mijozlar_{now:%Y-%m-%d}" + (f"_{re.sub(r'[^A-Za-z0-9]+', '_', viloyat).strip('_')}" if viloyat else "")
        caption = (f"📥 Ilovada ro'yxatdan o'tgan mijozlar: {len(rows)} ta"
                   + (f" ({viloyat})" if viloyat else "") + f"\n{now:%d.%m.%Y %H:%M} holatiga")
        try:
            await self.send_file(int(u["id"]), data, name + ".xlsx", caption)
        except Exception:
            log.exception("Excel fayl adminga yuborilmadi")
            return web.json_response({"ok": False, "error": "Botga yuborib bo'lmadi. Avval botga /start deb yozing."},
                                     status=500)
        return web.json_response({"ok": True, "soni": len(rows)})

    # ---------- Adminlar ----------
    async def admins(self, request: web.Request) -> web.Response:
        u = self.user(request, faqat_admin=True)
        return web.json_response({"admins": self.store.admins(), "me": u["id"]})

    async def admin_add(self, request: web.Request) -> web.Response:
        u = self.user(request, faqat_admin=True)
        b = await request.json()
        try:
            uid = int(str(b.get("user_id", "")).strip())
        except ValueError:
            return web.json_response({"ok": False, "error": "User ID raqam bo'lishi kerak"}, status=400)
        if uid <= 0:
            return web.json_response({"ok": False, "error": "User ID noto'g'ri"}, status=400)
        rol = b.get("rol") or "admin"
        if rol not in self.store.ROLLAR:
            return web.json_response({"ok": False, "error": "Rol noto'g'ri"}, status=400)
        if uid == int(u["id"]) and rol != "admin":
            return web.json_response({"ok": False, "error": "O'zingizni xodimga tushira olmaysiz"}, status=400)
        if self.store.role(uid) == "admin" and rol != "admin" and self.store.admin_count() <= 1:
            return web.json_response({"ok": False, "error": "Oxirgi adminni xodimga tushirib bo'lmaydi"}, status=400)
        self.store.add_admin(uid, clean(b.get("name"), 60), int(u["id"]), rol)
        return web.json_response({"ok": True})

    async def admin_remove(self, request: web.Request) -> web.Response:
        u = self.user(request, faqat_admin=True)
        uid = int(request.match_info["uid"])
        if uid == int(u["id"]):
            return web.json_response({"ok": False, "error": "O'zingizni o'chira olmaysiz"}, status=400)
        if self.store.role(uid) == "admin" and self.store.admin_count() <= 1:
            return web.json_response({"ok": False, "error": "Oxirgi adminni o'chirib bo'lmaydi"}, status=400)
        self.store.remove_admin(uid)
        return web.json_response({"ok": True})
