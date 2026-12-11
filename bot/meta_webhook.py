"""Instagram/Facebook webhook manzilini tunnel manziliga moslash.

Cloudflare quick tunnel manzili har qayta ishga tushganda o'zgaradi. Meta ilovasidagi Callback URL eski manzilda
qolsa, Instagram Direct, Messenger va kommentariyalar botga kelmay qoladi. Bu modul ilova obunalarini
(`/{app-id}/subscriptions`) o'qiydi va manzili boshqa bo'lganlarini shu obunadagi maydonlar bilan qayta yozadi.
Meta yangi manzilni darhol GET (hub.challenge) bilan tekshiradi, shuning uchun webhook marshrutlari ishlab turishi kerak.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

log = logging.getLogger("meta_webhook")

PATHS = {"instagram": "/instagram/webhook", "page": "/facebook/webhook"}
# Obunada maydon bo'lmasa (Meta "fields": null qaytaradi): bot ishlatadigan maydonlar (META_ULASH.md)
DEFAULT_FIELDS = {"instagram": "messages,comments", "page": "messages,message_echoes,feed"}

Api = Callable[[str, str, dict], Awaitable[dict]]   # (method, path, params) -> javob


async def sync_callbacks(api: Api, app_id: str, base_url: str, verify_tokens: dict[str, str]) -> tuple[list[str], list[str]]:
    """Obunalarni base_url ga moslaydi. Qaytaradi: (yangilangan obyektlar, xato bo'lganlari)."""
    base_url = base_url.rstrip("/")
    subs = (await api("GET", f"/{app_id}/subscriptions", {})).get("data", [])
    updated, failed = [], []
    for sub in subs:
        obj = sub.get("object")
        if obj not in PATHS or not verify_tokens.get(obj):
            continue
        want = base_url + PATHS[obj]
        fields = ",".join(f["name"] if isinstance(f, dict) else str(f) for f in sub.get("fields") or [])
        if sub.get("callback_url") == want and fields:
            continue
        fields = fields or DEFAULT_FIELDS[obj]
        try:
            res = await api("POST", f"/{app_id}/subscriptions", {
                "object": obj, "callback_url": want, "verify_token": verify_tokens[obj], "fields": fields})
            (updated if res.get("success") else failed).append(obj)
        except Exception as e:  # noqa: BLE001  tarmoq yoki Meta xatosi: keyingi urinishda qayta
            log.warning("Meta webhook (%s) yangilanmadi: %s", obj, e)
            failed.append(obj)
    return updated, failed


def graph_api(session, version: str, app_id: str, app_secret: str) -> Api:
    """aiohttp sessiyasi orqali Graph API chaqiruvi (ilova tokeni bilan). Xato javobda istisno."""
    async def call(method: str, path: str, params: dict) -> dict:
        p = dict(params, access_token=f"{app_id}|{app_secret}")
        async with session.request(method, f"https://graph.facebook.com/{version}{path}", params=p) as r:
            data = await r.json(content_type=None)
            if r.status >= 400 or "error" in data:
                msg = (data.get("error") or {}).get("message", "") if isinstance(data, dict) else ""
                raise RuntimeError(f"HTTP {r.status}: {msg[:200]}")
            return data
    return call
