"""Telegram bot: mijozlar xabarlari, Telegram Business, kanal kommentariyalari, xodimlar guruhi, haftalik hisobot."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiohttp import web
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
import aiohttp
from aiogram.types import (BufferedInputFile, BusinessConnection, FSInputFile,InlineKeyboardButton, InlineKeyboardMarkup,
                           InputMediaPhoto, MenuButtonWebApp, Message, ReactionTypeEmoji, WebAppInfo)

from .ai import Agent, ChatCtx
from .config import Config
from .facebook import Facebook
from .hudud import Hududlar
from .instagram import Instagram
from .kunlik import daily_report_loop
from .bolimlar import tasnifla
from .katalog import KATEGORIYALAR, ParseError, fmt_price, match_kategoriya, parse_caption, parse_narxlar
from .report import build_report, last_week
from .admin import Admin
from .rasm import PhotoWorker
from .shop import WEB_DIR, XIZMAT_BY_KAT, OrderLine, Shop, order_summary, security_headers
from .store import Store
from .sync import sync_loop
from .threads import Threads
from .twenty import Twenty
from .qidiruv import Qidiruv

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

cfg = Config.load()
store = Store(cfg.db_path)
# Ilovadagi aqlli qidiruv (har qanday til, ta'rif bo'yicha). Embedding uchun Gemini kaliti kerak.
qidiruv = Qidiruv(store.catalog, cfg.gemini_api_key, [cfg.gemini_model, cfg.gemini_fallback_model])
twenty = Twenty(cfg.twenty_url, cfg.twenty_api_key)
hududlar = Hududlar(WEB_DIR / "hudud.json")
bot = Bot(cfg.telegram_token, default=DefaultBotProperties())
dp = Dispatcher()
locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
business_owner: dict[str, int] = {}   # business_connection_id -> egasining user_id
BOT_USERNAME = ""

class RateLimit:
    """Bitta mijozdan juda ko'p xabar kelsa (spam), AI kvotasi va CRM'ni himoya qiladi."""

    def __init__(self, limit: int = 12, window_s: float = 600):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque] = defaultdict(deque)
        self.warned: dict[str, float] = {}

    def check(self, key: str) -> str:
        """'ok' | 'first' (chegaradan birinchi marta oshdi) | 'block'."""
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) < self.limit:
            q.append(now)
            self.warned.pop(key, None)
            return "ok"
        if key in self.warned and now - self.warned[key] < self.window:
            return "block"
        self.warned[key] = now
        return "first"


rate = RateLimit()
SPAM_TEXT = "Xabarlaringiz juda ko'p bo'ldi. Menejerimiz tez orada o'zi javob beradi 🙏"


async def over_limit(ctx: ChatCtx, text: str) -> str | None:
    """Chegaradan oshsa mijozga bitta javob matnini (yoki jim turish uchun '') qaytaradi."""
    r = rate.check(ctx.chat_key)
    if r == "ok":
        return None
    if r == "first":
        await notify_staff(ctx, "🚫 Juda ko'p xabar (bot 10 daqiqa javob bermaydi)", text[:500])
        return SPAM_TEXT
    return ""


WELCOME = ("Assalomu alaykum! 😊 Men {name} yordamchi botiman.\n"
           "Kanselyariya, bog'cha uchun ish rejalar, pechat va bayram bezaklari bo'yicha savolingizni yozing.")


def display_name(m: Message) -> tuple[str, str]:
    u = m.from_user
    if not u:
        return "Noma'lum", ""
    name = " ".join(filter(None, [u.first_name, u.last_name])) or "Mijoz"
    uname = f"@{u.username}" if u.username else ""
    return (f"{name} ({uname})" if uname else name), uname


async def send(chat_id: int, text: str, business_connection_id: str | None = None,
               reply_to: int | None = None) -> Message:
    return await bot.send_message(chat_id, text, business_connection_id=business_connection_id,
                                  reply_to_message_id=reply_to)


async def send_products(chat_id: int, products: list, business_connection_id: str | None = None) -> None:
    """Katalog mahsulotlarini rasmi, nomi va narxi bilan yuboradi (bitta bo'lsa rasm, ko'p bo'lsa albom)."""
    if not products:
        return
    try:
        products = products[:10]
        if len(products) == 1:
            p = products[0]
            sent = [await bot.send_photo(chat_id, photo_input(p), caption=p.caption(),
                                         business_connection_id=business_connection_id)]
        else:
            media = [InputMediaPhoto(media=photo_input(p), caption=p.caption()) for p in products]
            sent = await bot.send_media_group(chat_id, media, business_connection_id=business_connection_id)
        for p, msg in zip(products, sent):   # fayldan yuklangan rasm: keyingi safar file_id bilan tez yuboriladi
            if not p.photo_file_id and msg.photo:
                store.catalog.set_file_id(p.id, msg.photo[-1].file_id)
    except Exception:
        log.exception("Mahsulot rasmlari yuborilmadi")
        await send(chat_id, "\n".join(f"• {p.name} — {fmt_price(p.price)}" for p in products),
                   business_connection_id)


def photo_input(p):
    """Telegram file_id bo'lsa o'shani, bo'lmasa /data/katalog/<id>.jpg faylini beradi."""
    return p.photo_file_id or FSInputFile(store.catalog.photo_path(p.id))


def products_as_text(products: list) -> str:
    """Instagram/Facebook uchun: rasm o'rniga nom va narx matn bilan."""
    if not products:
        return ""
    return "\n\n" + "\n".join(f"• {p.name} — {fmt_price(p.price)}" for p in products)


async def notify_staff(ctx: ChatCtx, title: str, body: str) -> None:
    if not cfg.staff_chat_id:
        log.warning("STAFF_CHAT_ID sozlanmagan: %s | %s", title, body)
        return
    text = (f"{title}\n👤 {ctx.display}\n\n{body}\n\n"
            f"↩️ Mijozga javob berish uchun shu xabarga *reply* qilib yozing. "
            f"Botni bu mijozga qayta yoqish: reply qilib /bot_yoq")
    msg = await bot.send_message(cfg.staff_chat_id, text)
    store.link_staff_message(msg.message_id, ctx.chat_key)


async def handle_customer(m: Message, business_connection_id: str | None = None) -> None:
    text = m.text or m.caption
    image = None
    if m.photo:
        try:
            buf = await bot.download(m.photo[-1].file_id)
            image = (buf.read(), "image/jpeg")
        except Exception:
            log.exception("Mijoz rasmini yuklab bo'lmadi")
        text = text or "(mijoz shu rasmni yubordi)"
    if not text:
        if m.document or m.voice:
            text = "(mijoz fayl/ovozli xabar yubordi, matni yo'q)"
        else:
            return
    chat_key = f"tg:{m.chat.id}"
    disp, uname = display_name(m)
    store.upsert_customer(chat_key, m.chat.id, business_connection_id, disp)
    limited = await over_limit(ChatCtx(chat_key, disp, uname), text)
    if limited is not None:
        if limited and not store.is_paused(chat_key):
            await send(m.chat.id, limited, business_connection_id)
        return
    if store.is_paused(chat_key):
        # Xodim gaplashyapti: bot jim, lekin xabarni xodimlarga yetkazadi
        await notify_staff(ChatCtx(chat_key, disp, uname), "💬 Mijoz yozdi (bot to'xtatilgan)", text[:1500])
        return
    async with locks[chat_key]:
        await bot.send_chat_action(m.chat.id, "typing", business_connection_id=business_connection_id)
        ctx = ChatCtx(chat_key, disp, uname)
        answer = await agent.reply(ctx, text, image=image)
        await send_products(m.chat.id, ctx.photos, business_connection_id)
        await send(m.chat.id, answer, business_connection_id)


# ---------- Ilova-do'kon (Telegram Mini App) ----------
SHOP_URL = ""   # https://.../shop — tunnel yoki SHOP_URL dan


def shop_keyboard() -> InlineKeyboardMarkup | None:
    if not SHOP_URL:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🛍 Do'konni ochish", web_app=WebAppInfo(url=SHOP_URL))]])


async def set_shop_url(url: str) -> None:
    """Ilova manzilini o'rnatadi: bot menyusidagi "Do'kon" tugmasi shu manzilni ochadi."""
    global SHOP_URL
    if url == SHOP_URL:
        return
    SHOP_URL = url
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="🛍 Do'kon", web_app=WebAppInfo(url=url)))
    log.info("Ilova manzili: %s", url)


META_SYNCED = ""   # Meta webhook'lari shu manzilga moslangan


async def sync_meta_webhooks(base: str) -> None:
    """Instagram/Facebook Callback URL'ini joriy manzilga moslaydi (bir marta muvaffaqiyatli bo'lguncha)."""
    global META_SYNCED
    if base == META_SYNCED or not (cfg.facebook_app_id and cfg.facebook_app_secret):
        return
    tokens = {"instagram": cfg.instagram_verify_token if ig else "",
              "page": cfg.facebook_verify_token if fb else ""}
    if not any(tokens.values()):
        return
    from .meta_webhook import graph_api, sync_callbacks
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
            api = graph_api(s, cfg.instagram_api_version, cfg.facebook_app_id, cfg.facebook_app_secret)
            updated, failed = await sync_callbacks(api, cfg.facebook_app_id, base, tokens)
    except Exception as e:  # noqa: BLE001
        log.warning("Meta webhook obunalari o'qilmadi: %s", e)
        return
    if updated:
        log.info("Meta webhook manzili yangilandi (%s): %s", ", ".join(updated), base)
    if not failed:
        META_SYNCED = base


async def shop_url_loop() -> None:
    """Cloudflare quick tunnel manzili har qayta ishga tushganda o'zgaradi: uni kuzatib, menyu tugmasini va
    Instagram/Facebook webhook manzilini yangilaydi."""
    while True:
        try:
            if cfg.shop_url:
                base = cfg.shop_url
            else:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
                    async with s.get(f"{cfg.tunnel_metrics_url}/quicktunnel") as r:
                        host = (await r.json(content_type=None)).get("hostname", "")
                base = f"https://{host}" if host else ""
            if base:
                await set_shop_url(base + "/shop")
                await sync_meta_webhooks(base)
        except Exception as e:  # noqa: BLE001
            log.warning("Tunnel manzili olinmadi: %s", e)
        if cfg.shop_url and META_SYNCED:
            return
        await asyncio.sleep(60)


APP_TIL = {"uz": "o'zbek tilida, YANGI lotin alifbosida (sh o'rniga ş, ch o'rniga ç, o' o'rniga ō, g' o'rniga ğ: "
                 "ōyinçoq, ğildirak, şakl)", "kr": "o'zbek tilida, KIRILL yozuvida (Ўзбекча)",
           "ru": "rus tilida", "en": "ingliz tilida"}


async def on_app_ai(user: dict, text: str, image: bytes | None, lang: str = "uz") -> tuple[str, list]:
    """Ilovadagi "AI yordamchi" bo'limi. Suhbat bot bilan bir xil (tg:<id>): xodim javobi botga keladi."""
    uid = int(user["id"])
    chat_key = f"tg:{uid}"
    uname = f"@{user['username']}" if user.get("username") else ""
    full = " ".join(filter(None, [user.get("first_name"), user.get("last_name")])) or "Mijoz"
    disp = f"{full} ({uname})" if uname else full
    store.upsert_customer(chat_key, uid, None, disp)
    text = text or "(mijoz ilovada shu rasmni yubordi: qaysi mahsulot ekanini toping)"
    ctx = ChatCtx(chat_key, disp, uname)
    if store.is_paused(chat_key):
        await notify_staff(ctx, "💬 Mijoz ilovadagi AI'ga yozdi (bot to'xtatilgan)", text[:1500])
        return ("Menejerimiz siz bilan shaxsan gaplashyapti. Savolingizni unga yetkazdim, javob bot chatiga "
                "keladi 😊"), []
    async with locks[chat_key]:
        til = APP_TIL.get(lang, APP_TIL["uz"])
        answer = await agent.reply(ctx, f"[ilovadagi AI bo'limidan; ilova tili tanlangan: javobni {til} yozing] " + text,
                                   image=(image, "image/jpeg") if image else None)
    return answer, ctx.photos


def _app_ctx(user: dict) -> ChatCtx:
    uid = int(user["id"])
    chat_key = f"tg:{uid}"
    uname = f"@{user['username']}" if user.get("username") else ""
    full = " ".join(filter(None, [user.get("first_name"), user.get("last_name")])) or "Mijoz"
    disp = f"{full} ({uname})" if uname else full
    store.upsert_customer(chat_key, uid, None, disp)
    return ChatCtx(chat_key, disp, uname)


async def on_shop_register(user: dict, prof: dict) -> None:
    """Ilovada ro'yxatdan o'tdi: CRM'da mijoz kartasi (ism, telefon, manzil) yaratiladi yoki yangilanadi."""
    ctx = _app_ctx(user)
    yangi = store.get_customer(ctx.chat_key)["person_id"] is None
    manzil = hududlar.matn(prof["viloyat"], prof["tuman"], prof["mahalla"])
    out, err = await agent.run_tool(ctx, "mijoz_malumotini_saqlash", {
        "ism": prof["ism"], "familiya": prof["familiya"], "telefon": "+998" + prof["telefon"],
        "mijoz_turi": "NOMALUM", "tashkilot_nomi": "", "izoh": "", "manzil": manzil})
    if err:
        raise RuntimeError(out)
    if yangi:
        await notify_staff(ctx, "🆕 Ilovada yangi mijoz ro'yxatdan o'tdi",
                           f"👤 {prof['ism']} {prof['familiya']}\n📞 +998{prof['telefon']}\n📍 {manzil}")


async def on_shop_order(user: dict, lines: list[OrderLine], form: dict) -> str:
    uid = int(user["id"])
    chat_key = f"tg:{uid}"
    uname = f"@{user['username']}" if user.get("username") else ""
    full = " ".join(filter(None, [user.get("first_name"), user.get("last_name")])) or "Mijoz"
    disp = f"{full} ({uname})" if uname else full
    store.upsert_customer(chat_key, uid, None, disp)
    ctx = ChatCtx(chat_key, disp, uname)
    parts = form["ism"].split(maxsplit=1)
    out, err = await agent.run_tool(ctx, "mijoz_malumotini_saqlash", {
        "ism": parts[0], "familiya": parts[1] if len(parts) > 1 else "", "telefon": "+998" + form["telefon"],
        "mijoz_turi": "NOMALUM", "tashkilot_nomi": "", "izoh": ""})
    if err:
        raise RuntimeError(out)
    person_id = store.get_customer(chat_key)["person_id"]

    text, total, deal = order_summary(lines)
    olish = "Pochta orqali: " + form["manzil"] if form["yetkazish"] == "pochta" else "Do'kondan olib ketadi"
    first = lines[0].name if len(lines) == 1 else f"{lines[0].name} va yana {len(lines) - 1} ta"
    fields: dict = {
        "name": f"Ilova: {first}"[:120], "stage": "NEW", "pointOfContactId": person_id,
        "xizmatTuri": sorted({XIZMAT_BY_KAT.get(ln.kategoriya, "BOSHQA") for ln in lines}),
        "izoh": f"[Telegram ilova, {disp}]\n{text}\nOlish: {olish}"
                + (f"\nManzil: {form['hudud']}" if form.get("hudud") else "")
                + (f"\nIzoh: {form['izoh']}" if form["izoh"] else ""),
    }
    if total:
        fields["amount"] = {"amountMicros": total * 1_000_000, "currencyCode": "UZS"}
    opp = await twenty.create_opportunity(fields)
    agent.inventory.accept_hold(form["hold_id"], opp["id"])
    order_no = opp["id"][:6].upper()

    sum_line = f"Jami: {fmt_price(total)}" + (" + kelishiladigan mahsulotlar" if deal else "")
    until = form["reserved_until"]
    hold_line = ("\n📦 Band muddati: " + datetime.fromtimestamp(until, ZoneInfo(cfg.timezone)).strftime("%d.%m %H:%M")
                 if until else "")
    try:
        await notify_staff(ctx, f"🛍 Ilovadan buyurtma №{order_no}",
                           f"{text}\n\n💰 {sum_line}\n📞 {form['ism']}, +998{form['telefon']}"
                           + (f"\n📍 {form['hudud']}" if form.get("hudud") else "") + f"\n🚚 {olish}{hold_line}"
                           + (f"\n💬 {form['izoh']}" if form["izoh"] else "") + f"\nCRM ID: {opp['id']}")
    except Exception:
        log.warning("Buyurtma %s: xodimlarga Telegram xabari yuborilmadi", opp["id"], exc_info=True)
    try:
        await bot.send_message(uid, f"✅ Buyurtmangiz qabul qilindi (№{order_no})\n\n{text}\n\n💰 {sum_line}\n🚚 {olish}{hold_line}\n\n"
                                    "Menejerimiz tez orada siz bilan bog'lanib, buyurtmani tasdiqlaydi 😊")
    except Exception:
        log.warning("Mijozga tasdiq xabari yuborilmadi (uid=%s)", uid)
    return opp["id"]


# ---------- Oddiy shaxsiy chat (mijoz botga yozadi) ----------
@dp.message(CommandStart(), F.chat.type == "private")
async def on_start(m: Message) -> None:
    await m.answer(WELCOME.format(name=cfg.business_name), reply_markup=shop_keyboard())


@dp.message(Command("dokon"), F.chat.type == "private")
async def on_dokon(m: Message) -> None:
    kb = shop_keyboard()
    await m.answer("Do'konimizni oching 👇" if kb else "Do'kon hozir sozlanmoqda, birozdan so'ng urinib ko'ring.",
                   reply_markup=kb)


@dp.message(Command("id"))
async def on_id(m: Message) -> None:
    await m.reply(f"Sizning Telegram ID raqamingiz: `{m.from_user.id}`\n"
                  "Admin yoki xodim qilish uchun shu raqamni admin paneldagi «Jamoa» bo'limiga kiritish kerak.",
                  parse_mode="Markdown")


@dp.message(Command("admin"), F.chat.type.in_({"group", "supergroup"}))
async def on_admin_group(m: Message) -> None:
    """Xodimlar guruhining egasi yoki Telegram'dagi admini /admin yozsa, bot uni panel admini qiladi."""
    if not is_staff_chat(m) or not m.from_user:
        return
    member = await bot.get_chat_member(m.chat.id, m.from_user.id)
    if member.status not in ("creator", "administrator"):
        await m.reply("Admin panelga faqat guruh egasi yoki guruh adminlari shu yo'l bilan qo'shiladi. "
                      "Boshqalarni admin paneldagi «Adminlar» bo'limidan qo'shish mumkin.")
        return
    store.add_admin(m.from_user.id, m.from_user.full_name, m.from_user.id)
    await m.reply(f"✅ {m.from_user.full_name} admin qilindi (ID {m.from_user.id}).\n"
                  f"Panelni ochish uchun botning o'ziga (@{BOT_USERNAME}) /admin deb yozing.")


@dp.message(Command("admin"), F.chat.type == "private")
async def on_admin(m: Message) -> None:
    rol = store.role(m.from_user.id)
    if rol is None:
        await m.answer(f"Siz admin yoki xodim emassiz. Sizning ID: `{m.from_user.id}`\n"
                       "Panelga kirish uchun shu raqamni adminga yuboring.", parse_mode="Markdown")
        return
    if not SHOP_URL:
        await m.answer("Ilova hozir sozlanmoqda, bir daqiqadan so'ng qayta urinib ko'ring.")
        return
    await m.answer("⚙️ Admin panel: mahsulotlar, buyurtmalar, mijozlar, hisobot, ma'lumotlar va jamoa."
                   if rol == "admin" else "⚙️ Xodim paneli: mahsulotlar, buyurtmalar, mijozlar va hisobot.",
                   reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                       text="⚙️ Admin panelni ochish", web_app=WebAppInfo(url=SHOP_URL + "/admin"))]]))


async def on_private(m: Message) -> None:  # oxirida ro'yxatdan o'tadi (buyruqlardan keyin)
    await handle_customer(m)


# ---------- Telegram Business (bot shaxsiy akkauntga ulangan) ----------
@dp.business_connection()
async def on_business_connection(bc: BusinessConnection) -> None:
    business_owner[bc.id] = bc.user.id
    log.info("Business ulanish: %s (faol=%s)", bc.user.full_name, bc.is_enabled)


@dp.business_message()
async def on_business_message(m: Message) -> None:
    bcid = m.business_connection_id
    if bcid not in business_owner:
        bc = await bot.get_business_connection(bcid)
        business_owner[bcid] = bc.user.id
    if m.from_user and m.from_user.id == business_owner[bcid]:
        # Akkaunt egasi (xodim) o'zi yozdi: bot bu mijozga 6 soat jim turadi
        store.pause(f"tg:{m.chat.id}", hours=6)
        return
    await handle_customer(m, business_connection_id=bcid)


# ---------- Xodimlar guruhi ----------
def is_staff_chat(m: Message) -> bool:
    return cfg.staff_chat_id is not None and m.chat.id == cfg.staff_chat_id


@dp.message(Command("chat_id"))
async def on_chat_id(m: Message) -> None:
    await m.reply(f"Bu chat ID: `{m.chat.id}`")


@dp.message(Command("hisobot"))
async def on_report(m: Message) -> None:
    if not is_staff_chat(m):
        return
    start, end = last_week(cfg.timezone)
    parts = (m.text or "").split()
    if len(parts) > 1 and parts[1] == "joriy":
        today = datetime.now(ZoneInfo(cfg.timezone)).date()
        start, end = today - timedelta(days=today.weekday()), today
    await m.reply(await build_report(twenty, start, end, cfg.timezone), parse_mode="Markdown")


@dp.message(Command("bot_yoq"))
async def on_resume(m: Message) -> None:
    if not is_staff_chat(m) or not m.reply_to_message:
        return
    chat_key = store.chat_for_staff_message(m.reply_to_message.message_id)
    if chat_key:
        store.resume(chat_key)
        await m.reply("✅ Bot bu mijozga yana javob beradi.")


# ---------- Mahsulotlar katalogi (xodimlar guruhida) ----------
KATALOG_HELP = (
    "📸 *Katalogga mahsulot qo'shish:* rasmni yuboring, izohiga nomi va narxini yozing:\n"
    "`Qorbobo katta rasm - 25000`\n"
    "Ikkinchi qatordan qo'shimcha ma'lumot yozish mumkin (o'lcham, rang).\n"
    "Narx kelishiladigan bo'lsa: `Bog'cha to'liq bezagi - kelishiladi`\n"
    "Shu nom bilan qayta yuborsangiz, rasm va narx yangilanadi. Har bir rasmni alohida xabarda yuboring.\n\n"
    "/katalog: ro'yxat (`/katalog qorbobo`: qidirish)\n"
    "/mahsulot 12: rasmini ko'rish\n"
    "/narx 12 30000: narxni o'zgartirish (12 = ichki # raqam)\n"
    "/narxlar va keyingi qatorlarda `001 55.000`: ko'p narxni katalog raqami (№) bo'yicha yozish\n"
    "/nom 12 Yangi nom: nomini o'zgartirish\n"
    "/tavsif 12 matn: AI tavsifini tuzatish\n"
    "/kategoriya 12 O'yinchoqlar: ilovadagi bo'limini o'zgartirish\n"
    "/ochir 12: katalogdan olib tashlash"
)


def _args(m: Message) -> list[str]:
    return (m.text or "").split(maxsplit=2)[1:]


@dp.message(F.photo, ~F.reply_to_message, F.chat.type.in_({"group", "supergroup"}))
async def on_staff_photo(m: Message) -> None:
    if not is_staff_chat(m):
        return await on_group(m)
    if not m.caption:
        await m.reply("Rasm katalogga qo'shilmadi: izohiga nomi va narxini yozing.\n\n" + KATALOG_HELP,
                      parse_mode="Markdown")
        return
    try:
        name, price, note = parse_caption(m.caption)
    except ParseError as e:
        await m.reply(f"Tushunmadim ({e}).\n\n" + KATALOG_HELP, parse_mode="Markdown")
        return
    photo = m.photo[-1]
    p, new = store.catalog.upsert(name, price, note, "")
    title = "✅ Katalogga qo'shildi" if new else "♻️ Yangilandi"
    reply = await m.reply(f"{title}: #{p.id} {p.name} — {fmt_price(p.price)}" + (f"\n{p.note}" if p.note else "")
                          + "\n🤖 AI rasmni o'rganmoqda...")
    data = b""
    try:
        data = (await bot.download(photo.file_id)).read()
        await worker.set_original(p.id, data)      # rasm o'zgartirilmay saqlanadi (EXIF + o'lcham)
    except Exception:
        log.exception("Katalog rasmiga ishlov berilmadi")
    r = await tasnifla(agent, store.catalog, p.id, data) if data else {}
    tavsif = (store.catalog.get(p.id) or p).tavsif
    await reply.edit_text(reply.text.replace("🤖 AI rasmni o'rganmoqda...", "")
                          + (f"🤖 AI tavsifi: {tavsif}\n📂 Bo'lim: {r.get('yol') or 'Boshqa'}\n"
                             f"(tuzatish: /tavsif {p.id} matn, bo'lim va filtrlar: admin panel)"
                             if tavsif else "⚠️ AI rasmni tavsiflay olmadi, /tavsif bilan qo'lda yozing."))


@dp.message(Command("kategoriya"))
async def on_kategoriya(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    kat = match_kategoriya(a[1]) if len(a) == 2 else ""
    if len(a) < 2 or not a[0].isdigit() or (kat == "Boshqa" and "boshqa" not in a[1].lower()):
        await m.reply("Masalan: /kategoriya 12 O'yinchoqlar\nBo'limlar: " + ", ".join(KATEGORIYALAR))
        return
    p = store.catalog.set_kategoriya(int(a[0]), kat)
    await m.reply(f"✅ #{p.id} {p.name} → {kat}" if p else "Bunday raqamli mahsulot yo'q.")


@dp.message(Command("tavsif"))
async def on_tavsif(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    if len(a) < 2 or not a[0].isdigit():
        await m.reply("Masalan: /tavsif 12 yog'och soat, rangli raqamli shakllar, pingvin rasmi")
        return
    p = store.catalog.set_tavsif(int(a[0]), a[1])
    await m.reply(f"✅ #{p.id} {p.name}: tavsif yangilandi." if p else "Bunday raqamli mahsulot yo'q.")


@dp.message(Command("katalog"))
async def on_katalog(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    items = store.catalog.search(" ".join(a)) if a else store.catalog.all()
    if not items:
        await m.reply("Katalog bo'sh yoki hech narsa topilmadi.\n\n" + KATALOG_HELP, parse_mode="Markdown")
        return
    text = f"📦 Katalog ({len(items)} ta):\n" + "\n".join(p.line() for p in items)
    for i in range(0, len(text), 4000):
        await m.reply(text[i:i + 4000])


@dp.message(Command("mahsulot"))
async def on_mahsulot(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    p = store.catalog.get(int(a[0])) if a and a[0].isdigit() else None
    if not p:
        await m.reply("Masalan: /mahsulot 12")
        return
    await m.reply_photo(photo_input(p), caption=f"#{p.id} {p.caption()}"
                        + (f"\n\n🤖 {p.tavsif}" if p.tavsif else ""))


@dp.message(Command("narx"))
async def on_narx(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    if len(a) < 2 or not a[0].isdigit():
        await m.reply("Masalan: /narx 12 30000  yoki  /narx 12 kelishiladi")
        return
    digits = "".join(ch for ch in a[1] if ch.isdigit())
    if not digits and "kelish" not in a[1].lower():
        await m.reply("Narxni raqam bilan yozing, masalan: /narx 12 30000")
        return
    p = store.catalog.set_price(int(a[0]), int(digits) if digits else None)
    await m.reply(f"✅ #{p.id} {p.name} — {fmt_price(p.price)}" if p else "Bunday raqamli mahsulot yo'q.")


@dp.message(Command("narxlar"))
async def on_narxlar(m: Message) -> None:
    """Ko'p narxni bitta xabarda raqam bo'yicha yozish: /narxlar, keyingi qatorlarda '001 55.000'."""
    if not is_staff_chat(m):
        return
    text = (m.text or "").split(maxsplit=1)
    rows, bad = parse_narxlar(text[1] if len(text) > 1 else "")
    if not rows:
        await m.reply("Masalan (har qatorda mahsulot raqami va narxi):\n/narxlar\n001 55.000\n002 30 000\n"
                      "003 kelishiladi")
        return
    done, missing = store.catalog.apply_narxlar(rows)
    out = f"✅ {len(done)} ta narx yozildi" + ("\n" + "\n".join(done) if len(done) <= 40 else "")
    if missing:
        out += "\n\n❌ Bunday raqamli mahsulot yo'q: " + ", ".join(f"{r:03d}" for r in missing)
    if bad:
        out += "\n\n⚠️ Tushunilmadi:\n" + "\n".join(bad[:20])
    for i in range(0, len(out), 4000):
        await m.reply(out[i:i + 4000])


@dp.message(Command("nom"))
async def on_nom(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    if len(a) < 2 or not a[0].isdigit():
        await m.reply("Masalan: /nom 12 Qorbobo katta rasm")
        return
    p = store.catalog.rename(int(a[0]), a[1].strip())
    await m.reply(f"✅ #{p.id} {p.name} — {fmt_price(p.price)}" if p else "Bunday raqamli mahsulot yo'q.")


@dp.message(Command("ochir"))
async def on_ochir(m: Message) -> None:
    if not is_staff_chat(m):
        return
    a = _args(m)
    p = store.catalog.deactivate(int(a[0])) if a and a[0].isdigit() else None
    await m.reply(f"🗑 Katalogdan olib tashlandi: #{p.id} {p.name}" if p else "Masalan: /ochir 12")


@dp.message(F.reply_to_message, F.chat.type.in_({"group", "supergroup"}))
async def on_staff_reply(m: Message) -> None:
    """Xodim guruhdagi bildirishnomaga reply qilsa, javob mijozga yuboriladi."""
    if is_staff_chat(m):
        chat_key = store.chat_for_staff_message(m.reply_to_message.message_id)
        cust = store.get_customer(chat_key) if chat_key else None
        if not cust or not m.text:
            return
        if chat_key.startswith("ig:"):
            if not ig:
                await m.reply("Instagram ulanmagan.")
                return
            await ig.send_text(cust["chat_id"], m.text)
        elif chat_key.startswith("fb:"):
            if not (fb and fb.ready):
                await m.reply("Facebook ulanmagan.")
                return
            await fb.send_text(cust["chat_id"], m.text)
        else:
            await send(cust["chat_id"], m.text, cust["business_connection_id"])
        store.pause(chat_key, hours=6)
        await m.react([ReactionTypeEmoji(emoji="👍")])
        return
    await on_group(m)


# ---------- Kanal postlariga kommentariyalar (muhokama guruhi) ----------
@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def on_group(m: Message) -> None:
    if cfg.comments_group_id is None or m.chat.id != cfg.comments_group_id:
        return
    post = m.reply_to_message
    if not post or not post.is_automatic_forward or not m.text or (m.from_user and m.from_user.is_bot):
        return
    if rate.check(f"tgc:{m.from_user.id if m.from_user else m.chat.id}") != "ok":
        return
    disp, _ = display_name(m)
    answer = await agent.reply_comment(post.text or post.caption or "", m.text, disp,
                                       f"Telegram botimiz @{BOT_USERNAME} ga")
    if answer.strip().upper() != "SKIP":
        await m.reply(answer)


async def send_report_file(chat_id: int, data: bytes, filename: str, caption: str) -> None:
    """Kunlik hisobot fayli (Excel/PDF) HISOBOT_IDLAR dagi Telegram ID'ga."""
    await bot.send_document(chat_id, BufferedInputFile(data, filename=filename), caption=caption or None)


# ---------- Haftalik hisobot: har dushanba 09:00 ----------
async def weekly_report_loop() -> None:
    tz = ZoneInfo(cfg.timezone)
    while True:
        now = datetime.now(tz)
        days = (7 - now.weekday()) % 7
        nxt = (now + timedelta(days=days)).replace(hour=9, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=7)
        await asyncio.sleep((nxt - now).total_seconds())
        if cfg.staff_chat_id:
            try:
                start, end = last_week(cfg.timezone)
                await bot.send_message(cfg.staff_chat_id, await build_report(twenty, start, end, cfg.timezone),
                                       parse_mode="Markdown")
            except Exception:
                log.exception("Haftalik hisobot yuborilmadi")


dp.message.register(on_private, F.chat.type == "private")
agent = Agent(cfg, twenty, store, notify_staff)
worker = PhotoWorker(store.catalog)
for _aid in cfg.admin_ids:   # .env dagi ADMIN_IDS — boshlang'ich adminlar
    store.add_admin(_aid)


# ---------- Instagram: Direct va kommentariyalar ----------
ig = Instagram(store, cfg.instagram_token, cfg.instagram_app_secret, cfg.instagram_verify_token,
               cfg.instagram_api_version, cfg.instagram_user_id) if cfg.instagram_token else None


async def ig_on_message(ev: dict) -> None:
    sender = str(ev["sender"]["id"])
    msg = ev.get("message") or {}
    text = msg.get("text") or ("(mijoz rasm/fayl yubordi, matni yo'q)" if msg.get("attachments") else "")
    if not text:
        return
    chat_key = f"ig:{sender}"
    uname = await ig.username_of(sender)
    disp = f"@{uname} (Instagram)" if uname else "Instagram mijoz"
    store.upsert_customer(chat_key, int(sender), None, disp)
    ctx = ChatCtx(chat_key, disp, "", manba="INSTAGRAM", instagram_username=f"@{uname}" if uname else "")
    limited = await over_limit(ctx, text)
    if limited is not None:
        if limited and not store.is_paused(chat_key):
            await ig.send_text(sender, limited)
        return
    if store.is_paused(chat_key):
        await notify_staff(ctx, "💬 Instagram mijoz yozdi (bot to'xtatilgan)", text[:1500])
        return
    async with locks[chat_key]:
        answer = await agent.reply(ctx, text)
        await ig.send_text(sender, answer + products_as_text(ctx.photos))


async def ig_on_comment(v: dict) -> None:
    if rate.check(f"igc:{(v.get('from') or {}).get('id', '?')}") != "ok":
        return
    caption = await ig.media_caption((v.get("media") or {}).get("id", ""))
    author = "@" + ((v.get("from") or {}).get("username") or "mijoz")
    answer = await agent.reply_comment(caption, v.get("text", ""), author, "Direct'ga")
    if answer.strip().upper() != "SKIP":
        await ig.reply_comment(v["id"], answer)


# ---------- Facebook sahifa: Messenger va kommentariyalar ----------
fb = Facebook(store, cfg.facebook_app_id, cfg.facebook_app_secret, cfg.facebook_verify_token,
              cfg.instagram_api_version) if cfg.facebook_app_secret else None


async def fb_on_message(ev: dict) -> None:
    if not fb.ready:
        return
    sender = str(ev["sender"]["id"])
    msg = ev.get("message") or {}
    text = msg.get("text") or ("(mijoz rasm/fayl yubordi, matni yo'q)" if msg.get("attachments") else "")
    if not text:
        return
    chat_key = f"fb:{sender}"
    name = await fb.name_of(sender)
    disp = f"{name} (Facebook)" if name else "Facebook mijoz"
    store.upsert_customer(chat_key, int(sender), None, disp)
    ctx = ChatCtx(chat_key, disp, "", manba="FACEBOOK")
    limited = await over_limit(ctx, text)
    if limited is not None:
        if limited and not store.is_paused(chat_key):
            await fb.send_text(sender, limited)
        return
    if store.is_paused(chat_key):
        await notify_staff(ctx, "💬 Facebook mijoz yozdi (bot to'xtatilgan)", text[:1500])
        return
    async with locks[chat_key]:
        answer = await agent.reply(ctx, text)
        await fb.send_text(sender, answer + products_as_text(ctx.photos))


async def fb_on_staff_echo(user_psid: str) -> None:
    """Xodim sahifa Inbox'idan o'zi yozdi: bot bu mijozga 6 soat jim turadi."""
    store.pause(f"fb:{user_psid}", hours=6)


async def fb_on_comment(v: dict) -> None:
    if not fb.ready or rate.check(f"fbc:{(v.get('from') or {}).get('id', '?')}") != "ok":
        return
    post = await fb.post_text(v.get("post_id", ""))
    author = (v.get("from") or {}).get("name") or "mijoz"
    answer = await agent.reply_comment(post, v.get("message", ""), author, "sahifamizga Messenger orqali")
    if answer.strip().upper() != "SKIP":
        await fb.reply_comment(v["comment_id"], answer)


# ---------- Threads: postlarga yozilgan javoblar ----------
th = Threads(store, cfg.threads_token, cfg.threads_app_secret) if cfg.threads_token else None


async def th_on_reply(post_text: str, r: dict) -> None:
    if rate.check(f"thc:{r.get('username', '?')}") != "ok":
        return
    hint = "Instagram Direct'ga" + (f" yoki Telegram botimiz @{BOT_USERNAME} ga" if BOT_USERNAME else "")
    answer = await agent.reply_comment(post_text, r.get("text", ""), "@" + (r.get("username") or "mijoz"), hint)
    if answer.strip().upper() != "SKIP":
        await th.reply(r["id"], answer)
        log.info("Threads: @%s ga javob berildi", r.get("username"))


async def send_admin_file(chat_id: int, data: bytes, filename: str, caption: str) -> None:
    """Admin paneldan so'ralgan faylni (masalan Excel) adminning bot chatiga yuboradi."""
    await bot.send_document(chat_id, BufferedInputFile(data, filename), caption=caption)


async def start_webhook_server() -> web.AppRunner:
    app = web.Application(client_max_size=2 * 1024 * 1024, middlewares=[security_headers])
    app.add_routes([web.get("/health", lambda r: web.Response(text="ok"))])
    app.add_routes(Shop(store.catalog, cfg.telegram_token, cfg.business_name, on_shop_order, on_app_ai,
                        qidiruv, store=store, hududlar=hududlar, on_register=on_shop_register).routes())
    app.add_routes(Admin(store=store, twenty=twenty, worker=worker, bot_token=cfg.telegram_token,
                         bilim_dir=cfg.bilim_dir, timezone=cfg.timezone,
                         tasnif=lambda pid, data, majbur=False: tasnifla(agent, store.catalog, pid, data, majbur=majbur),
                         send_file=send_admin_file).routes())
    if ig:
        app.add_routes(ig.routes(ig_on_message, ig_on_comment))
    if fb:
        app.add_routes(fb.routes(fb_on_message, fb_on_comment, fb_on_staff_echo))
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 8080).start()
    log.info("Webhook va ilova server: 8080 (Instagram %s, Facebook %s)", "yoqilgan" if ig else "o'chiq",
             "yoqilgan" if fb else "o'chiq")
    return runner


async def main() -> None:
    global BOT_USERNAME
    need = [("TELEGRAM_BOT_TOKEN", cfg.telegram_token), ("TWENTY_API_KEY", cfg.twenty_api_key)]
    if cfg.provider == "gemini":
        need.append(("GEMINI_API_KEY", cfg.gemini_api_key))
    missing = [n for n, v in need if not v]
    if missing:
        raise SystemExit(f"agent/.env da yo'q: {', '.join(missing)}")
    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    log.info("Bot ishga tushdi: @%s, AI=%s (%s)", BOT_USERNAME, cfg.provider,
             cfg.gemini_model if cfg.provider == "gemini" else cfg.model)
    asyncio.create_task(weekly_report_loop())
    asyncio.create_task(daily_report_loop(store.db, send_report_file))
    asyncio.create_task(sync_loop(twenty))
    if qidiruv.ready:
        asyncio.create_task(qidiruv.loop())
    asyncio.create_task(shop_url_loop())
    if ig:
        if not cfg.instagram_app_secret or not cfg.instagram_verify_token:
            raise SystemExit("Instagram uchun INSTAGRAM_APP_SECRET va INSTAGRAM_VERIFY_TOKEN kerak")
        try:
            info = await ig.me()
            log.info("Instagram akkaunt: @%s (id=%s)", info.get("username"), ig.own_id)
        except RuntimeError:
            log.exception("Instagram tokeni ishlamadi")
        asyncio.create_task(ig.refresh_token_loop())
    if fb:
        if not cfg.facebook_app_id:
            raise SystemExit("Facebook uchun FACEBOOK_APP_ID ham kerak")
        if fb.ready:
            try:
                log.info("Facebook sahifa: %s", await fb.page_name())
            except RuntimeError:
                log.exception("Facebook sahifa tokeni ishlamadi")
        else:
            log.warning("Facebook: sahifa tokeni yo'q. Ishga tushiring: python -m bot.fb_token")
    if th:
        await th.ensure_long_lived()
        try:
            info = await th.me()
            log.info("Threads akkaunt: @%s", info.get("username"))
            asyncio.create_task(th.poll_loop(th_on_reply))
            asyncio.create_task(th.refresh_token_loop())
        except (RuntimeError, OSError):
            log.exception("Threads tokeni ishlamadi")
    runner = await start_webhook_server()
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await runner.cleanup()
        await twenty.close()


if __name__ == "__main__":
    asyncio.run(main())
