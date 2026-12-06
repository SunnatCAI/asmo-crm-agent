"""Facebook sahifa tokenini bir marta olish va sahifani webhook'ga ulash.

Ishga tushirish (agent/.env da FACEBOOK_APP_ID, FACEBOOK_APP_SECRET, FACEBOOK_USER_TOKEN bo'lishi kerak):
    docker compose run --rm agent python -m bot.fb_token

Qisqa muddatli foydalanuvchi tokeni -> uzoq muddatli -> muddatsiz sahifa tokeni. Natija botning bazasiga
yoziladi (ekranga token chiqarilmaydi). Shundan keyin FACEBOOK_USER_TOKEN ni .env dan o'chirsa bo'ladi.
"""
import asyncio
import os
import sys

import aiohttp

from .config import Config
from .store import Store

FIELDS = "messages,message_echoes,feed"


async def main() -> None:
    cfg = Config.load()
    user_token = os.environ.get("FACEBOOK_USER_TOKEN", "").strip()
    if not (cfg.facebook_app_id and cfg.facebook_app_secret and user_token):
        sys.exit(".env da FACEBOOK_APP_ID, FACEBOOK_APP_SECRET va FACEBOOK_USER_TOKEN kerak")
    base = f"https://graph.facebook.com/{cfg.instagram_api_version}"
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async def get(path: str, **params) -> dict:
            async with s.get(base + path, params=params) as r:
                data = await r.json(content_type=None)
                if r.status >= 400:
                    sys.exit(f"Xato {path}: {(data.get('error') or {}).get('message', data)}")
                return data

        long = await get("/oauth/access_token", grant_type="fb_exchange_token", client_id=cfg.facebook_app_id,
                         client_secret=cfg.facebook_app_secret, fb_exchange_token=user_token)
        pages = (await get("/me/accounts", access_token=long["access_token"], fields="id,name,access_token,tasks"))
        pages = pages.get("data", [])
        if not pages:
            sys.exit("Bu Facebook akkaunt hech qaysi sahifaning admini emas (yoki sahifaga ruxsat berilmagan).")
        want = os.environ.get("FACEBOOK_PAGE_ID", "").strip()
        if want:
            pages = [p for p in pages if p["id"] == want]
        if len(pages) != 1:
            print("Bir nechta sahifa bor. .env ga FACEBOOK_PAGE_ID=<id> yozib qayta ishga tushiring:")
            for p in pages:
                print(f"  {p['id']}  {p['name']}")
            sys.exit(1)
        page = pages[0]
        async with s.post(f"{base}/{page['id']}/subscribed_apps",
                          params={"subscribed_fields": FIELDS, "access_token": page["access_token"]}) as r:
            sub = await r.json(content_type=None)
            if r.status >= 400:
                sys.exit(f"Sahifani webhook'ga ulashda xato: {(sub.get('error') or {}).get('message', sub)}")
    store = Store(cfg.db_path)
    store.kv_set("facebook_page_token", page["access_token"])
    store.kv_set("facebook_page_id", page["id"])
    print(f"✓ Sahifa ulandi: {page['name']} (id {page['id']}), obuna: {FIELDS}")
    print("  Sahifa tokeni botning bazasiga saqlandi. Endi .env dagi FACEBOOK_USER_TOKEN ni o'chirib qo'ying.")


if __name__ == "__main__":
    asyncio.run(main())
