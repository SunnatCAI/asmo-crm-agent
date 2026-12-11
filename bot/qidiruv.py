"""Ilovadagi aqlli qidiruv: har qanday tilda (o'zbek lotin/kirill, rus, ingliz) va ta'rif bo'yicha.

Ikki qism:
1. Kalit so'zlar: AI har bir mahsulotga ruscha, inglizcha, kirillcha nomlar va xalq orasidagi nomlarni yozadi
   (`kalitlar` ustuni). Ilova ularni o'zida tez qidiradi (web/index.html, kirill<->lotin va imlo xatolari bilan).
2. Ma'no bo'yicha qidiruv: mahsulot matni (nom + kalitlar + tavsif) Gemini embedding bilan vektorga aylanadi.
   Mijoz "bolaga harf o'rgatadigan narsa" deb yozsa, so'rov vektori eng yaqin mahsulotlar bilan solishtiriladi.

Nom yoki tavsif o'zgarsa (xodim tuzatsa, yangi rasm qo'shilsa), fon jarayoni kalitlar va vektorni o'zi yangilaydi.
numpy ishlatilmaydi (server protsessorida AVX yo'q): 344 x 768 skalyar ko'paytma oddiy Python'da ~20 ms.
"""
from __future__ import annotations

import array
import asyncio
import hashlib
import json
import logging
import math
import re
import time
from collections import OrderedDict

from .katalog import Catalog

log = logging.getLogger(__name__)

EMBED_MODEL = "gemini-embedding-001"
DIM = 768
BATCH = 20               # kalit so'zlar uchun bitta AI so'rovidagi mahsulotlar
MIN_SCORE = 0.60         # bundan past o'xshashlik natijaga kirmaydi
MAX_RESULTS = 12

KALIT_PROMPT = """Siz o'zbekistondagi bolalar o'yinchoqlari va kanselyariya do'koni uchun qidiruv so'zlari yozasiz.
Har bir mahsulot uchun mijoz uni qidirishda yozishi mumkin bo'lgan so'zlarni bering:
- ruscha nomi va 3-6 ta ruscha sinonim/xalq nomi (masalan: кукла, игрушка, настольная игра, конструктор)
- inglizcha nomi va 2-4 ta sinonim
- o'zbekcha kirill yozuvidagi nomi
- o'zbekcha lotin yozuvidagi xalq nomlari va sinonimlar (masalan: qo'g'irchoq, kukla, mashinka, o'yinchoq)
- qaysi yoshga mosligi va nimani o'rgatishi (masalan: 3 yosh, harf o'rganish, motorika)
Faqat mahsulotga tegishli so'zlar. Narx yozmang. Har mahsulot uchun bitta qator, so'zlar vergul bilan.
Javob faqat JSON: {"<id>": "so'zlar, ...", ...}

Mahsulotlar:
"""


TARJIMA_PROMPT = """Bolalar o'yinchoqlari va kanselyariya do'koni mahsulot nomlarini tarjima qiling.
Har bir nom uchun:
- "ru": ruscha nom (tabiiy, do'kon katalogidagidek)
- "en": inglizcha nom
- "kr": o'zbekcha nomning kirill yozuvidagi ko'rinishi (o'zbek kirill alifbosi: ў, қ, ғ, ҳ). Inglizcha brend va
  qutidagi yozuvlar (Science, Toy Story, Magnetic Sticks, LCD) lotincha qoladi, o'lchov va raqamlar o'zgarmaydi.
Ma'nosini o'zgartirmang, qo'shimcha so'z qo'shmang.
Javob faqat JSON: {"<id>": {"ru": "...", "en": "...", "kr": "..."}, ...}

Nomlar:
"""


def _hash(name: str, tavsif: str) -> str:
    return hashlib.sha1(f"{name}\n{tavsif}".encode()).hexdigest()[:16]


def _norm(v: list[float]) -> array.array:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return array.array("f", (x / n for x in v))


class Qidiruv:
    def __init__(self, catalog: Catalog, gemini_api_key: str, gemini_models: list[str]):
        self.catalog = catalog
        self.models = [m for m in gemini_models if m]
        self.client = None
        if gemini_api_key:
            from google import genai
            from google.genai import types
            self.client = genai.Client(api_key=gemini_api_key, http_options=types.HttpOptions(timeout=30_000))
        self._vecs: dict[int, array.array] = {}
        self._vecs_version = -1.0
        self._cache: OrderedDict[str, array.array] = OrderedDict()

    @property
    def ready(self) -> bool:
        return self.client is not None

    # ---------------- AI chaqiruvlari ----------------
    async def embed(self, text: str, task: str) -> array.array:
        from google.genai import types
        r = await self.client.aio.models.embed_content(
            model=EMBED_MODEL, contents=text,
            config=types.EmbedContentConfig(output_dimensionality=DIM, task_type=task))
        return _norm(r.embeddings[0].values)

    async def _kalitlar(self, items: list[tuple[int, str, str]]) -> dict[int, str]:
        from google.genai import errors as genai_errors
        from google.genai import types
        body = "\n".join(f'{pid}: {name} — {tavsif[:300]}' for pid, name, tavsif in items)
        cfg = types.GenerateContentConfig(response_mime_type="application/json")
        last = None
        for m in self.models:
            try:
                r = await self.client.aio.models.generate_content(model=m, contents=KALIT_PROMPT + body, config=cfg)
                data = json.loads(r.text or "{}")
                return {int(k): " ".join(str(v).split())[:600] for k, v in data.items() if str(k).isdigit()}
            except (genai_errors.APIError, json.JSONDecodeError, ValueError) as e:
                last = e
                log.warning("Kalit so'zlar (%s) olinmadi: %s", m, e)
        raise RuntimeError(f"kalit so'zlar olinmadi: {last}")

    # ---------------- To'ldirish (fon jarayoni) ----------------
    def _stale(self) -> list[tuple[int, str, str, str]]:
        rows = self.catalog.db.execute(
            "SELECT id, name, tavsif, kalitlar, qidiruv_hash FROM products WHERE active=1 ORDER BY id").fetchall()
        return [(pid, name, tavsif, kal) for pid, name, tavsif, kal, h in rows if h != _hash(name, tavsif)]

    async def toldir(self, pauza: float = 1.0, log_fn=None) -> int:
        """Nomi/tavsifi o'zgargan yoki yangi mahsulotlarga kalit so'z va vektor yozadi. Nechtasi yangilandi."""
        if not self.ready:
            return 0
        stale = self._stale()
        done = 0
        for i in range(0, len(stale), BATCH):
            chunk = stale[i:i + BATCH]
            try:
                kal = await self._kalitlar([(pid, name, tavsif) for pid, name, tavsif, _ in chunk])
            except RuntimeError:
                await asyncio.sleep(30)
                continue
            for pid, name, tavsif, _ in chunk:
                k = kal.get(pid, "")
                try:
                    vec = await self.embed(f"{name}\n{k}\n{tavsif}", "RETRIEVAL_DOCUMENT")
                except Exception as e:  # noqa: BLE001
                    log.warning("Vektor #%s olinmadi: %s", pid, e)
                    await asyncio.sleep(10)
                    continue
                # updated_at o'zgartirilmaydi: rasm keshi va AI tizim matni behuda yangilanmasin
                self.catalog.db.execute("UPDATE products SET kalitlar=?, vektor=?, qidiruv_hash=? WHERE id=?",
                                        (k, vec.tobytes(), _hash(name, tavsif), pid))
                self.catalog.db.commit()
                done += 1
                if log_fn:
                    log_fn(f"#{pid} {name}: {k[:120]}")
                await asyncio.sleep(pauza)
        if done:
            self._vecs_version = -1
        return done

    async def _json(self, prompt: str) -> dict:
        from google.genai import errors as genai_errors
        from google.genai import types
        cfg = types.GenerateContentConfig(response_mime_type="application/json")
        last = None
        for m in self.models:
            try:
                r = await self.client.aio.models.generate_content(model=m, contents=prompt, config=cfg)
                return json.loads(r.text or "{}")
            except (genai_errors.APIError, json.JSONDecodeError, ValueError) as e:
                last = e
                log.warning("AI JSON (%s) olinmadi: %s", m, e)
        raise RuntimeError(str(last))

    async def tarjima(self, log_fn=None) -> int:
        """Nomi yangi yoki o'zgargan mahsulotlar nomini ruscha, inglizcha va o'zbek kirilliga tarjima qiladi."""
        if not self.ready:
            return 0
        rows = [(pid, name) for pid, name, h in self.catalog.db.execute(
            "SELECT id, name, tarjima_hash FROM products WHERE active=1 ORDER BY id") if h != _hash(name, "")]
        done = 0
        for i in range(0, len(rows), 25):
            chunk = rows[i:i + 25]
            try:
                data = await self._json(TARJIMA_PROMPT + "\n".join(f"{pid}: {name}" for pid, name in chunk))
            except RuntimeError:
                await asyncio.sleep(30)
                continue
            for pid, name in chunk:
                t = data.get(str(pid)) or {}
                if not isinstance(t, dict) or not all(isinstance(t.get(k), str) and t[k].strip()
                                                      for k in ("ru", "en", "kr")):
                    continue
                vals = [" ".join(t[k].split())[:160] for k in ("ru", "en", "kr")]
                self.catalog.db.execute("UPDATE products SET nom_ru=?, nom_en=?, nom_kr=?, tarjima_hash=? WHERE id=?",
                                        (*vals, _hash(name, ""), pid))
                done += 1
                if log_fn:
                    log_fn(f"#{pid} {name} | {' | '.join(vals)}")
            self.catalog.db.commit()
            await asyncio.sleep(2)
        return done

    async def loop(self) -> None:
        while True:
            try:
                t = await self.tarjima()
                n = await self.toldir()
                if n or t:
                    log.info("Qidiruv: %s ta mahsulot yangilandi, %s ta tarjima qilindi", n, t)
            except Exception:
                log.exception("Qidiruv ma'lumotini yangilashda xato")
            await asyncio.sleep(300)

    # ---------------- Qidirish ----------------
    def _load_vecs(self) -> dict[int, array.array]:
        v = self.catalog.version()
        if v != self._vecs_version:
            out = {}
            for pid, blob in self.catalog.db.execute(
                    "SELECT id, vektor FROM products WHERE active=1 AND vektor IS NOT NULL"):
                a = array.array("f")
                a.frombytes(blob)
                if len(a) == DIM:
                    out[pid] = a
            self._vecs, self._vecs_version = out, v
        return self._vecs

    async def search(self, query: str) -> list[tuple[int, float]]:
        """So'rovga ma'no bo'yicha eng yaqin mahsulotlar: [(id, o'xshashlik)], kamayish tartibida."""
        q = " ".join((query or "").split())[:200].lower()
        if not q or not self.ready:
            return []
        qv = self._cache.get(q)
        if qv is None:
            qv = await self.embed(q, "RETRIEVAL_QUERY")
            self._cache[q] = qv
            if len(self._cache) > 1000:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(q)
        scored = [(pid, sum(a * b for a, b in zip(qv, v))) for pid, v in self._load_vecs().items()]
        scored.sort(key=lambda x: -x[1])
        best = scored[0][1] if scored else 0
        # eng yaxshisidan juda uzoq bo'lganlarni tashlaymiz: ro'yxat aniqroq bo'ladi
        return [(pid, s) for pid, s in scored[:MAX_RESULTS] if s >= MIN_SCORE and s >= best - 0.08]


    def oxshash(self, pid: int, n: int = 12) -> list[int]:
        """Mahsulotga ma'nosi eng yaqin boshqa mahsulotlar (saqlangan vektorlar bo'yicha, AI chaqirilmaydi)."""
        vecs = self._load_vecs()
        key = (pid, n, self._vecs_version)
        cache = self.__dict__.setdefault("_ox_cache", OrderedDict())
        if key in cache:
            return cache[key]
        v = vecs.get(pid)
        if v is None:
            return []
        scored = [(sum(a * b for a, b in zip(v, w)), q) for q, w in vecs.items() if q != pid]
        scored.sort(reverse=True)
        out = [q for _, q in scored[:n]]
        cache[key] = out
        if len(cache) > 2000:
            cache.popitem(last=False)
        return out


class RateLimitIP:
    def __init__(self, limit: int = 40, window_s: float = 60):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, list[float]] = {}

    def ok(self, key: str) -> bool:
        now = time.monotonic()
        q = [t for t in self.hits.get(key, []) if now - t < self.window]
        if len(q) >= self.limit:
            self.hits[key] = q
            return False
        q.append(now)
        self.hits[key] = q
        if len(self.hits) > 5000:
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
        return True


def client_ip(headers, remote: str | None) -> str:
    """Cloudflare tunnel orqali kelgan so'rovda haqiqiy IP shu sarlavhada."""
    ip = headers.get("CF-Connecting-IP") or (headers.get("X-Forwarded-For", "").split(",")[0].strip())
    return re.sub(r"[^0-9a-fA-F:.]", "", ip or remote or "")[:64] or "?"


if __name__ == "__main__":
    # Hammasini hozir to'ldirish: python -m bot.qidiruv  (bot ishlab turganda ham xavfsiz)
    import sys
    from .config import Config
    from .store import Store
    cfg = Config.load()
    q = Qidiruv(Store(cfg.db_path).catalog, cfg.gemini_api_key, [cfg.gemini_model, cfg.gemini_fallback_model])
    if "--hammasi" in sys.argv:
        q.catalog.db.execute("UPDATE products SET qidiruv_hash=''")
        q.catalog.db.commit()
    if "--tarjima" in sys.argv:
        print(f"Tarjima: {asyncio.run(q.tarjima(log_fn=print))} ta")
    else:
        n = asyncio.run(q.toldir(pauza=0.3, log_fn=print))
        print(f"Tayyor: {n} ta mahsulot")
