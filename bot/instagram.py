"""Instagram (Instagram API with Instagram Login): Direct xabarlar va post kommentariyalari.

Meta webhook'larni ochiq HTTPS manzilga yuboradi (cloudflared tunnel orqali), bu modul ularni qabul qiladi,
imzoni tekshiradi va javobni Graph API orqali qaytaradi.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import time
from collections import OrderedDict
from typing import TYPE_CHECKING, Awaitable, Callable

import aiohttp
from aiohttp import web

if TYPE_CHECKING:
    from .ai import Agent, ChatCtx
    from .store import Store

log = logging.getLogger(__name__)
MAX_TEXT_BYTES = 1000


def _clip(text: str) -> str:
    b = text.encode("utf-8")
    if len(b) <= MAX_TEXT_BYTES:
        return text
    return b[: MAX_TEXT_BYTES - 3].decode("utf-8", "ignore") + "..."


class _Seen:
    """Meta webhook'ni qayta yuborishi mumkin: bir xil xabarni ikki marta ishlamaslik uchun."""

    def __init__(self, size: int = 2000):
        self.d: OrderedDict[str, None] = OrderedDict()
        self.size = size

    def add(self, key: str) -> bool:
        if key in self.d:
            return False
        self.d[key] = None
        if len(self.d) > self.size:
            self.d.popitem(last=False)
        return True


class Instagram:
    def __init__(self, store: "Store", access_token: str, app_secret: str, verify_token: str,
                 api_version: str = "v27.0", ig_user_id: str = ""):
        self.store = store
        self._env_token = access_token
        self.app_secret = app_secret.encode()
        self.verify_token = verify_token
        # IGAA... = Instagram Login tokeni (graph.instagram.com, /me). EAA... = Meta "Unified login" tizim
        # foydalanuvchisi tokeni (graph.facebook.com, Instagram akkaunt ID orqali, muddatsiz).
        self.fb_mode = access_token.startswith("EAA")
        self.ig_user_id = ig_user_id.strip()
        host = "graph.facebook.com" if self.fb_mode else "graph.instagram.com"
        self.base = f"https://{host}/{api_version}"
        self.seen = _Seen()
        self._session: aiohttp.ClientSession | None = None
        self.own_id: str | None = None

    @property
    def token(self) -> str:
        if self.fb_mode:
            return self._env_token
        return self.store.kv_get("instagram_token") or self._env_token

    async def _s(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        return self._session

    async def api(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
        s = await self._s()
        url = path if path.startswith("http") else f"{self.base}{path}"
        async with s.request(method, url, json=body, params=params,
                             headers={"Authorization": f"Bearer {self.token}"}) as r:
            data = await r.json(content_type=None)
            if r.status >= 400:
                raise RuntimeError(f"Instagram API {method} {path} -> {r.status}: {str(data)[:400]}")
            return data

    @property
    def _acc(self) -> str:
        return f"/{self.ig_user_id}" if self.fb_mode else "/me"

    async def me(self) -> dict:
        if self.fb_mode and not self.ig_user_id:
            raise RuntimeError("EAA token uchun INSTAGRAM_USER_ID kerak")
        fields = "id,username" if self.fb_mode else "user_id,username"
        info = await self.api("GET", self._acc, params={"fields": fields})
        self.own_id = str(info.get("user_id") or info.get("id"))
        return info

    async def send_text(self, igsid: int | str, text: str) -> None:
        await self.api("POST", self._acc + "/messages", {"recipient": {"id": str(igsid)}, "message": {"text": _clip(text)}})

    async def reply_comment(self, comment_id: str, text: str) -> None:
        await self.api("POST", f"/{comment_id}/replies", {"message": _clip(text)})

    async def username_of(self, igsid: str) -> str:
        try:
            info = await self.api("GET", f"/{igsid}", params={"fields": "username,name"})
            return info.get("username") or info.get("name") or ""
        except RuntimeError:
            return ""

    async def media_caption(self, media_id: str) -> str:
        try:
            return (await self.api("GET", f"/{media_id}", params={"fields": "caption"})).get("caption", "")
        except RuntimeError:
            return ""

    async def refresh_token_loop(self) -> None:
        """Uzoq muddatli token 60 kun amal qiladi: har 7 kunda yangilanadi va bazada saqlanadi."""
        if self.fb_mode:
            return  # tizim foydalanuvchisi tokeni muddatsiz
        while True:
            last = float(self.store.kv_get("instagram_token_refreshed") or 0)
            if time.time() - last > 7 * 86400:
                try:
                    s = await self._s()
                    async with s.get("https://graph.instagram.com/refresh_access_token",
                                     params={"grant_type": "ig_refresh_token", "access_token": self.token}) as r:
                        data = await r.json(content_type=None)
                    if r.status < 400 and data.get("access_token"):
                        self.store.kv_set("instagram_token", data["access_token"])
                        self.store.kv_set("instagram_token_refreshed", str(time.time()))
                        log.info("Instagram token yangilandi (%s kun)", int(data.get("expires_in", 0)) // 86400)
                    else:
                        log.error("Instagram token yangilanmadi: %s", str(data)[:300])
                except aiohttp.ClientError:
                    log.exception("Instagram token yangilashda tarmoq xatosi")
            await asyncio.sleep(6 * 3600)

    # ---------------- Webhook ----------------
    def _valid_signature(self, body: bytes, header: str) -> bool:
        if not self.app_secret or not header.startswith("sha256="):
            return False
        expected = hmac.new(self.app_secret, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, header[7:])

    def routes(self, on_message: Callable[[dict], Awaitable[None]],
               on_comment: Callable[[dict], Awaitable[None]]) -> list[web.RouteDef]:
        async def verify(req: web.Request) -> web.Response:
            q = req.query
            if q.get("hub.mode") == "subscribe" and self.verify_token and \
                    hmac.compare_digest(q.get("hub.verify_token", ""), self.verify_token):
                log.info("Instagram webhook tasdiqlandi")
                return web.Response(text=q.get("hub.challenge", ""))
            return web.Response(status=403)

        async def receive(req: web.Request) -> web.Response:
            body = await req.read()
            if not self._valid_signature(body, req.headers.get("X-Hub-Signature-256", "")):
                log.warning("Instagram webhook: imzo noto'g'ri, rad etildi")
                return web.Response(status=403)
            try:
                payload = json.loads(body)
            except ValueError:
                return web.Response(status=400)
            for entry in payload.get("entry", []):
                for ev in entry.get("messaging", []):
                    msg = ev.get("message") or {}
                    if msg.get("is_echo") or msg.get("is_deleted") or msg.get("is_self"):
                        continue
                    if msg.get("mid") and self.seen.add("m:" + msg["mid"]):
                        asyncio.create_task(_safe(on_message(ev)))
                changes = entry.get("changes", [])
                if not changes and entry.get("field") == "comments":   # hujjatdagi muqobil shakl
                    changes = [entry]
                for ch in changes:
                    if ch.get("field") != "comments":
                        continue
                    v = ch.get("value") or {}
                    cid = v.get("id") or v.get("comment_id")
                    frm = str((v.get("from") or {}).get("id", ""))
                    if cid and frm != str(entry.get("id")) and frm != self.own_id and self.seen.add("c:" + cid):
                        v["id"] = cid
                        asyncio.create_task(_safe(on_comment(v)))
            return web.Response(text="EVENT_RECEIVED")

        return [web.get("/instagram/webhook", verify), web.post("/instagram/webhook", receive)]


async def _safe(coro: Awaitable[None]) -> None:
    try:
        await coro
    except Exception:  # noqa: BLE001
        log.exception("Instagram hodisasini ishlashda xato")
