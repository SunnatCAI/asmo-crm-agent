"""Threads: postlaringizga yozilgan javoblarga (kommentariyalarga) bot javob beradi.

Threads webhook'lari faqat Meta tekshiruvidan (Live + Business Verification) keyin ishlaydi, shuning uchun
bot har bir necha daqiqada oxirgi postlaringizdagi yangi javoblarni o'zi tekshiradi. Tunnel kerak emas.
Threads API orqali Direct xabarlar yo'q.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Awaitable, Callable

import aiohttp

if TYPE_CHECKING:
    from .store import Store

log = logging.getLogger(__name__)
BASE = "https://graph.threads.com"
MAX_CHARS = 490          # Threads post chegarasi 500 belgi
POSTS_TO_WATCH = 5       # oxirgi nechta postni kuzatish
MAX_AGE_S = 2 * 86400    # bundan eski javoblarga javob bermaydi


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[: MAX_CHARS - 3] + "..."


def _ts(s: str) -> float:
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (TypeError, ValueError):
        return 0.0


class Threads:
    def __init__(self, store: "Store", access_token: str, app_secret: str, poll_s: int = 180):
        self.store = store
        self._env_token = access_token
        self.app_secret = app_secret
        self.poll_s = poll_s
        self.own_id = ""
        self.username = ""
        self._session: aiohttp.ClientSession | None = None

    @property
    def token(self) -> str:
        return self.store.kv_get("threads_token") or self._env_token

    async def _s(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        return self._session

    async def api(self, method: str, path: str, params: dict | None = None, versioned: bool = True) -> dict:
        s = await self._s()
        p = dict(params or {})
        p["access_token"] = self.token
        url = f"{BASE}/v1.0{path}" if versioned else f"{BASE}{path}"
        async with s.request(method, url, params=p) as r:
            data = await r.json(content_type=None)
            if r.status >= 400:
                raise RuntimeError(f"Threads API {method} {path} -> {r.status}: {str(data)[:400]}")
            return data

    async def me(self) -> dict:
        info = await self.api("GET", "/me", {"fields": "id,username"})
        self.own_id, self.username = str(info.get("id", "")), info.get("username", "")
        return info

    async def ensure_long_lived(self) -> None:
        """Dashboard bergan qisqa (1 soatlik) tokenni 60 kunlikka almashtiradi (bir marta)."""
        if self.store.kv_get("threads_token") or not self.app_secret:
            return
        try:
            data = await self.api("GET", "/access_token", {"grant_type": "th_exchange_token",
                                                          "client_secret": self.app_secret}, versioned=False)
            self.store.kv_set("threads_token", data["access_token"])
            self.store.kv_set("threads_token_refreshed", str(time.time()))
            log.info("Threads tokeni uzoq muddatliga almashtirildi")
        except (RuntimeError, KeyError):
            log.info("Threads tokeni almashtirilmadi (ehtimol allaqachon uzoq muddatli)")

    async def refresh_token_loop(self) -> None:
        while True:
            last = float(self.store.kv_get("threads_token_refreshed") or 0)
            if time.time() - last > 7 * 86400:
                try:
                    data = await self.api("GET", "/refresh_access_token", {"grant_type": "th_refresh_token"},
                                          versioned=False)
                    self.store.kv_set("threads_token", data["access_token"])
                    self.store.kv_set("threads_token_refreshed", str(time.time()))
                    log.info("Threads tokeni yangilandi")
                except (RuntimeError, KeyError, aiohttp.ClientError) as e:
                    log.warning("Threads tokeni yangilanmadi: %s", e)
            await asyncio.sleep(6 * 3600)

    async def reply(self, reply_to_id: str, text: str) -> None:
        c = await self.api("POST", "/me/threads", {"media_type": "TEXT", "text": _clip(text),
                                                   "reply_to_id": reply_to_id})
        await asyncio.sleep(30)   # Meta: nashr qilishdan oldin ~30 soniya kuting
        await self.api("POST", "/me/threads_publish", {"creation_id": c["id"]})

    def _seen(self, rid: str) -> bool:
        return self.store.kv_get("th_seen:" + rid) is not None

    def _mark(self, rid: str) -> None:
        self.store.kv_set("th_seen:" + rid, "1")

    async def poll_once(self, on_reply: Callable[[str, dict], Awaitable[None]]) -> int:
        first_run = self.store.kv_get("threads_initialized") is None
        posts = (await self.api("GET", "/me/threads", {"fields": "id,text,timestamp",
                                                       "limit": POSTS_TO_WATCH})).get("data", [])
        new = 0
        for post in posts:
            replies = (await self.api("GET", f"/{post['id']}/replies",
                                      {"fields": "id,text,username,timestamp"})).get("data", [])
            for r in replies:
                rid = str(r.get("id", ""))
                if not rid or self._seen(rid):
                    continue
                self._mark(rid)
                if first_run or r.get("username") == self.username or not r.get("text"):
                    continue   # birinchi ishga tushishda eski javoblarga javob bermaydi
                if time.time() - _ts(r.get("timestamp", "")) > MAX_AGE_S:
                    continue
                new += 1
                asyncio.create_task(_safe(on_reply(post.get("text", ""), r)))
        if first_run:
            self.store.kv_set("threads_initialized", str(time.time()))
        return new

    async def poll_loop(self, on_reply: Callable[[str, dict], Awaitable[None]]) -> None:
        while True:
            try:
                await self.poll_once(on_reply)
            except (RuntimeError, aiohttp.ClientError, asyncio.TimeoutError) as e:
                log.warning("Threads tekshiruvida xato: %s", e)
            await asyncio.sleep(self.poll_s)


async def _safe(coro: Awaitable[None]) -> None:
    try:
        await coro
    except Exception:  # noqa: BLE001
        log.exception("Threads javobini ishlashda xato")
