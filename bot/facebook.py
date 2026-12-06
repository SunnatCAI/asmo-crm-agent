"""Facebook sahifa: Messenger xabarlari va post kommentariyalari (Graph API, Page access token).

Webhook'lar Instagram bilan bir xil tunnel orqali keladi: /facebook/webhook.
Sahifa tokeni muddatsiz: uni `python -m bot.fb_token` bir marta olib, bazaga yozadi.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from typing import TYPE_CHECKING, Awaitable, Callable

import aiohttp
from aiohttp import web

from .instagram import _Seen

if TYPE_CHECKING:
    from .store import Store

log = logging.getLogger(__name__)
MAX_CHARS = 1900   # Messenger matn chegarasi 2000 belgi


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[: MAX_CHARS - 3] + "..."


class Facebook:
    def __init__(self, store: "Store", app_id: str, app_secret: str, verify_token: str,
                 api_version: str = "v27.0"):
        self.store = store
        self.app_id = app_id
        self.app_secret = app_secret.encode()
        self.verify_token = verify_token
        self.base = f"https://graph.facebook.com/{api_version}"
        self.seen = _Seen()
        self._session: aiohttp.ClientSession | None = None

    @property
    def page_token(self) -> str:
        return self.store.kv_get("facebook_page_token") or ""

    @property
    def page_id(self) -> str:
        return self.store.kv_get("facebook_page_id") or ""

    @property
    def ready(self) -> bool:
        return bool(self.page_token and self.page_id and self.app_secret)

    async def _s(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        return self._session

    async def api(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
        s = await self._s()
        p = dict(params or {})
        p["access_token"] = self.page_token
        async with s.request(method, f"{self.base}{path}", json=body, params=p) as r:
            data = await r.json(content_type=None)
            if r.status >= 400:
                # Javobda token bo'lmaydi; so'rov URL'ini (tokenli) logga yozmaymiz
                raise RuntimeError(f"Facebook API {method} {path} -> {r.status}: {str(data)[:400]}")
            return data

    async def page_name(self) -> str:
        return (await self.api("GET", f"/{self.page_id}", params={"fields": "name"})).get("name", "")

    async def send_text(self, psid: int | str, text: str) -> None:
        await self.api("POST", f"/{self.page_id}/messages",
                       {"recipient": {"id": str(psid)}, "messaging_type": "RESPONSE",
                        "message": {"text": _clip(text)}})

    async def reply_comment(self, comment_id: str, text: str) -> None:
        await self.api("POST", f"/{comment_id}/comments", {"message": _clip(text)})

    async def name_of(self, psid: str) -> str:
        try:
            info = await self.api("GET", f"/{psid}", params={"fields": "first_name,last_name"})
            return " ".join(filter(None, [info.get("first_name"), info.get("last_name")]))
        except RuntimeError:
            return ""

    async def post_text(self, post_id: str) -> str:
        try:
            return (await self.api("GET", f"/{post_id}", params={"fields": "message"})).get("message", "")
        except RuntimeError:
            return ""

    # ---------------- Webhook ----------------
    def _valid_signature(self, body: bytes, header: str) -> bool:
        if not self.app_secret or not header.startswith("sha256="):
            return False
        expected = hmac.new(self.app_secret, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, header[7:])

    def routes(self, on_message: Callable[[dict], Awaitable[None]],
               on_comment: Callable[[dict], Awaitable[None]],
               on_staff_echo: Callable[[str], Awaitable[None]]) -> list[web.RouteDef]:
        async def verify(req: web.Request) -> web.Response:
            q = req.query
            if q.get("hub.mode") == "subscribe" and self.verify_token and \
                    hmac.compare_digest(q.get("hub.verify_token", ""), self.verify_token):
                log.info("Facebook webhook tasdiqlandi")
                return web.Response(text=q.get("hub.challenge", ""))
            return web.Response(status=403)

        async def receive(req: web.Request) -> web.Response:
            body = await req.read()
            if not self._valid_signature(body, req.headers.get("X-Hub-Signature-256", "")):
                log.warning("Facebook webhook: imzo noto'g'ri, rad etildi")
                return web.Response(status=403)
            try:
                payload = json.loads(body)
            except ValueError:
                return web.Response(status=400)
            if payload.get("object") != "page":
                return web.Response(text="EVENT_RECEIVED")
            for entry in payload.get("entry", []):
                page_id = str(entry.get("id", ""))
                if self.page_id and page_id != self.page_id:
                    continue
                for ev in entry.get("messaging", []):
                    msg = ev.get("message") or {}
                    if msg.get("is_echo"):
                        # Sahifa nomidan yuborilgan xabar. Bizning bot emas (xodim Inbox'dan yozdi) bo'lsa,
                        # bot shu mijozga jim turadi.
                        if str(msg.get("app_id", "")) != str(self.app_id):
                            user = str((ev.get("recipient") or {}).get("id", ""))
                            if user:
                                asyncio.create_task(_safe(on_staff_echo(user)))
                        continue
                    if str((ev.get("sender") or {}).get("id")) == page_id:
                        continue
                    if msg.get("mid") and self.seen.add("m:" + msg["mid"]):
                        asyncio.create_task(_safe(on_message(ev)))
                for ch in entry.get("changes", []):
                    v = ch.get("value") or {}
                    if ch.get("field") != "feed" or v.get("item") != "comment" or v.get("verb") != "add":
                        continue
                    cid = v.get("comment_id")
                    frm = str((v.get("from") or {}).get("id", ""))
                    if cid and frm and frm != page_id and v.get("message") and self.seen.add("c:" + cid):
                        asyncio.create_task(_safe(on_comment(v)))
            return web.Response(text="EVENT_RECEIVED")

        return [web.get("/facebook/webhook", verify), web.post("/facebook/webhook", receive)]


async def _safe(coro: Awaitable[None]) -> None:
    try:
        await coro
    except Exception:  # noqa: BLE001
        log.exception("Facebook hodisasini ishlashda xato")
