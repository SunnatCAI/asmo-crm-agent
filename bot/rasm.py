"""Mahsulot rasmlari: yuklangan rasm o'zgartirilmay saqlanadi.

Faqat EXIF bo'yicha to'g'rilanadi (telefon rasmi yonboshlab qolmasin) va hajmi kichraytiriladi (1600 px).
Fon olib tashlash, logo qo'yish yoki avtomatik burish YO'Q: tayyor rasmni foydalanuvchi o'zi tayyorlaydi
(masalan GPT Image bilan) va admin paneldan yuklaydi. Admin xohlasa ↺ ↻ bilan qo'lda buradi.

Asl yuklangan rasm alohida saqlanadi (katalog/asl/<id>.jpg); burish har doim asldan qilinadi (sifat yo'qolmaydi).
"""
from __future__ import annotations

import asyncio
import io
import logging

from PIL import Image, ImageOps

log = logging.getLogger(__name__)

MAX_SIDE = 1600


def normalize_original(data: bytes) -> bytes:
    """Yuklangan har qanday rasmni (webp, png, katta jpg) EXIF bo'yicha to'g'rilangan JPEG'ga aylantiradi."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    if img.mode in ("RGBA", "LA", "P"):            # shaffof fon (png) oq bo'ladi
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img, mask=img.getchannel("A"))
        img = bg
    img = img.convert("RGB")
    img.thumbnail((2400, 2400))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def process(data: bytes, rotate_cw: int = 0) -> bytes:
    """Asl rasmdan ko'rsatiladigan rasm: kerak bo'lsa qo'lda burilgan, 1600 px gacha kichraytirilgan."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    if rotate_cw % 360:
        img = img.rotate(-rotate_cw, expand=True)
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()


class PhotoWorker:
    """Rasmni saqlash va (qo'lda) burish. Yengil ish, lekin fonda bajariladi: bot to'xtab qolmaydi."""

    def __init__(self, catalog):
        self.catalog = catalog
        self.lock = asyncio.Lock()

    async def set_original(self, pid: int, data: bytes) -> None:
        """Yangi yuklangan rasmni asl sifatida saqlaydi va ko'rsatiladigan rasmni yasaydi (burilmagan)."""
        orig = await asyncio.to_thread(normalize_original, data)
        path = self.catalog.original_path(pid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(orig)
        self.catalog.set_photo_state(pid, rotate=0, rejim="asl")
        await self.reprocess(pid)

    async def reprocess(self, pid: int) -> None:
        """Asl rasmdan saqlangan burchak bo'yicha ko'rsatiladigan rasmni qayta yasaydi."""
        src = self.catalog.original_path(pid)
        if not src.exists():
            raise FileNotFoundError("asl rasm yo'q")
        st = self.catalog.admin_info(pid)
        self.catalog.set_photo_state(pid, ishlov="jarayonda")
        try:
            async with self.lock:
                out = await asyncio.to_thread(process, src.read_bytes(), st["rotate"])
            dest = self.catalog.photo_path(pid)
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(out)
            tmp.replace(dest)
            self.catalog.set_photo_state(pid, ishlov="", photo_changed=True)
        except Exception:
            log.exception("Rasm saqlanmadi #%s", pid)
            self.catalog.set_photo_state(pid, ishlov="xato")
            raise
