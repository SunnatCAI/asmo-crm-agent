"""Kompyuterdagi rasmlardan katalogga mahsulot qo'shish va rasmlarga qayta ishlov berish.

  python -m bot.katalog_qosh "Soat - 15000" /import/3.webp ["Metal lego - 30000" /import/4.webp ...]
  python -m bot.katalog_qosh --qayta     # hamma mahsulotni qayta tavsiflash (tavsif + bo'lim)
  python -m bot.katalog_qosh --bolimla [--hammasi]   # AI: bo'lim, rang, yosh, material (tavsifga tegmaydi)
  python -m bot.katalog_qosh --rasm      # ko'rsatiladigan rasmlarni asl rasmdan qayta yasash
  python -m bot.katalog_qosh --papka /import/tayyor      # papkadagi "01 - Nom.jpg" rasmlarni narxsiz qo'shish
  python -m bot.katalog_qosh --royxat /data/narxlar.csv  # narx yozish uchun ro'yxat (id;nom;bolim;narx)
  python -m bot.katalog_qosh --narx /data/narxlar.csv    # ro'yxatdagi narx (va nom)larni katalogga yozish

Raqamli rasmlar ("001-Mahsulot nomi.png") va raqam bo'yicha narxlar ("001 55.000") — KATALOG_YUKLASH.md:
  python -m bot.katalog_qosh --tekshir /import/yangi                 # faqat ko'rib chiqish, hech narsa yozilmaydi
  python -m bot.katalog_qosh --yangi /import/yangi [--narxlar /import/narxlar.txt] [--almashtir] [--tavsifsiz]
  python -m bot.katalog_qosh --narxlar /import/narxlar.txt           # "001 55.000" qatorlari -> narxlar

Rasm o'zgartirilmaydi (faqat EXIF va o'lcham). Asl: /data/katalog/asl/<id>.jpg, ko'rsatiladigan: /data/katalog/<id>.jpg.
"""
from __future__ import annotations

import asyncio
import csv
import io
import re
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageOps

from .ai import Agent
from .bolimlar import tasnifla
from .config import Config
from .katalog import fmt_price, fmt_raqam, parse_caption, parse_narxlar
from .rasm import PhotoWorker
from .store import Store


def to_jpeg(path: Path) -> bytes:
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def setup() -> tuple[Store, Agent, PhotoWorker]:
    cfg = Config.load()
    store = Store(cfg.db_path)
    agent = Agent(cfg, None, store, None)
    return store, agent, PhotoWorker(store.catalog)


async def main(pairs: list[tuple[str, str]]) -> None:
    store, agent, worker = setup()
    for caption, img in pairs:
        name, price, note = parse_caption(caption)
        data = Path(img).read_bytes()
        p, _ = store.catalog.upsert(name, price, note, "")
        await worker.set_original(p.id, data)
        await describe(agent, store, p.id, store.catalog.original_path(p.id).read_bytes())


async def describe(agent: Agent, store: Store, pid: int, data: bytes, majbur: bool = False) -> dict:
    """AI: tavsif (bo'sh bo'lsa), bo'lim, rang, yosh, material (bot/bolimlar.py)."""
    r = await tasnifla(agent, store.catalog, pid, data, majbur=majbur)
    p = store.catalog.get(pid)
    print(f"#{p.id} {p.name} — {fmt_price(p.price)} [{r.get('yol') or '?'}] "
          f"rang={','.join(r.get('rang') or []) or '-'} yosh={r.get('yosh') or '-'} material={r.get('material') or '-'}"
          f"\n   🤖 {p.tavsif or '(tavsif yo‘q)'}")
    return r


async def bolimla(hammasi: bool, pauza: float = 4.0) -> None:
    """Mahsulotlarni AI rasmga qarab bo'limlarga ajratadi (rang, yosh, material ham). Tavsifga tegmaydi.
    hammasi=False: faqat hali ajratilmaganlari (qayta ishga tushirsa davom etadi)."""
    store, agent, _ = setup()
    ids = [r[0] for r in store.catalog.db.execute(
        "SELECT id FROM products WHERE active=1" + ("" if hammasi else " AND tasnif_at IS NULL") + " ORDER BY id")]
    print(f"{len(ids)} ta mahsulot ajratiladi")
    for pid in ids:
        src = store.catalog.original_path(pid)
        if not src.exists():
            src = store.catalog.photo_path(pid)
        if not src.exists():
            print(f"#{pid}: rasm yo'q")
            continue
        for urinish in range(3):  # AI limitga tushsa javob bo'sh: kutib qayta urinadi
            if await describe(agent, store, pid, src.read_bytes(), majbur=True):
                break
            print(f"   ! javob yo'q, {30 * (urinish + 1)} s kutiladi")
            await asyncio.sleep(30 * (urinish + 1))
        await asyncio.sleep(pauza)


async def qayta() -> None:
    store, agent, _ = setup()
    for p in store.catalog.all():
        src = store.catalog.original_path(p.id)
        if not src.exists():
            src = store.catalog.photo_path(p.id)
        if src.exists():
            store.catalog.set_tavsif(p.id, "")
            await describe(agent, store, p.id, src.read_bytes(), majbur=True)


async def rasmlar() -> None:
    """Ko'rsatiladigan rasmlarni asl rasmdan qayta yasaydi (saqlangan qo'lda burish bilan).
    Asl rasm hali ajratilmagan bo'lsa (eski mahsulotlar), hozirgi rasm asl deb saqlanadi."""
    store, _, worker = setup()
    for p in store.catalog.all():
        orig, cur = store.catalog.original_path(p.id), store.catalog.photo_path(p.id)
        if not orig.exists() and cur.exists():
            orig.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cur, orig)
        if not orig.exists():
            print(f"#{p.id} {p.name}: rasm yo'q")
            continue
        try:
            await worker.reprocess(p.id)
            print(f"#{p.id} {p.name}: tayyor (burish {store.catalog.admin_info(p.id)['rotate']}°)")
        except Exception as e:  # noqa: BLE001
            print(f"#{p.id} {p.name}: XATO {e}")


_TAIL_RE = re.compile(r"\s+(birinchi|ikkinchi|uchinchi)\s+surat$|\s+0?\d$", re.IGNORECASE)


# Ba'zi fayl nomlari turkcha/eski yozuvda: "ōyini", "planşet", "ğildiragi" -> oddiy o'zbek lotini
_HARFLAR = {"ş": "sh", "Ş": "Sh", "ç": "ch", "Ç": "Ch", "ō": "o'", "Ō": "O'", "ğ": "g'", "Ğ": "G'",
            "ö": "o'", "Ö": "O'", "‘": "'", "’": "'", "ʻ": "'", "ʼ": "'", "`": "'"}


def lotinla(s: str) -> str:
    return "".join(_HARFLAR.get(ch, ch) for ch in s)


def nom_fayldan(path: Path) -> str:
    """'10 - Forest Journey kitobi.jpg' -> 'Forest Journey kitobi' (tartib raqami va 'ikkinchi surat' olib tashlanadi)."""
    name = lotinla(re.sub(r"^\s*\d+\s*[-–—._)]?\s*", "", path.stem)).strip()
    return _TAIL_RE.sub("", name).strip() or path.stem


async def papka(folder: str, pauza: float = 5.0) -> None:
    """Papkadagi hamma rasmni narxsiz (kelishiladi) qo'shadi. Shu nomli mahsulot bo'lsa o'tkazib yuboradi,
    shuning uchun qayta ishga tushirsa bo'ladi. AI bepul tarif limitiga tushmasligi uchun pauza bilan."""
    store, agent, worker = setup()
    files = sorted(f for f in Path(folder).iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    bor = {p.name.lower() for p in store.catalog.all()}
    for f in files:
        name = nom_fayldan(f)
        if name.lower() in bor:
            print(f"= {name}: katalogda bor, o'tkazildi")
            continue
        p = store.catalog.create(name, None, "", "")
        bor.add(name.lower())
        await worker.set_original(p.id, to_jpeg(f))
        for urinish in range(3):  # AI limitga tushsa tavsif bo'sh qaytadi: kutib qayta urinadi
            await describe(agent, store, p.id, store.catalog.original_path(p.id).read_bytes())
            if store.catalog.get(p.id).tavsif:
                break
            print(f"   ! tavsif bo'sh, {30 * (urinish + 1)} s kutiladi")
            await asyncio.sleep(30 * (urinish + 1))
        await asyncio.sleep(pauza)


RASM_TURLARI = (".jpg", ".jpeg", ".png", ".webp")


def raqam_fayldan(path: Path) -> int | None:
    """'001-Mahsulot nomi.png' -> 1. Boshida raqam bo'lmasa None."""
    m = re.match(r"^\s*(\d{1,4})(?!\d)", path.stem)
    return int(m.group(1)) if m else None


def papkani_tekshir(folder: str) -> tuple[list[tuple[int, str, Path]], list[str]]:
    """Papkadagi rasmlarni (raqam, nom, fayl) ro'yxatiga aylantiradi va muammolarni qaytaradi."""
    rows, xato = [], []
    files = sorted(f for f in Path(folder).iterdir() if f.is_file() and f.suffix.lower() in RASM_TURLARI)
    seen: dict[int, Path] = {}
    for f in files:
        r = raqam_fayldan(f)
        if r is None:
            xato.append(f"Raqamsiz fayl (o'tkazildi): {f.name}")
            continue
        if r in seen:
            xato.append(f"Bir xil raqam {r:03d}: {seen[r].name} va {f.name}")
            continue
        seen[r] = f
        rows.append((r, nom_fayldan(f), f))
    rows.sort()
    if rows:
        bor = {r for r, _, _ in rows}
        yoq = [n for n in range(rows[0][0], rows[-1][0] + 1) if n not in bor]
        if yoq:
            xato.append("Tushib qolgan raqamlar (xato emas, ma'lumot uchun): "
                        + ", ".join(f"{n:03d}" for n in yoq[:40]) + (" ..." if len(yoq) > 40 else ""))
    return rows, xato


def narxlar_fayldan(path: str | None) -> dict[int, int | None]:
    if not path:
        return {}
    rows, bad = parse_narxlar(Path(path).read_text(encoding="utf-8-sig"))
    for b in bad:
        print(f"! Narx qatori tushunilmadi: {b}")
    return dict(rows)


async def yangi(folder: str, narx_fayl: str | None, almashtir: bool, tavsif: bool, pauza: float = 5.0) -> None:
    """Raqamli rasmlar papkasini ("001-Nom.png") katalogga yuklaydi.
    - Shu raqamli mahsulot bor bo'lsa: rasmi va nomi yangilanadi (narxi saqlanadi, yangi narx berilsa almashadi).
    - Yo'q bo'lsa: yangi mahsulot qo'shiladi.
    - almashtir=True: papkada yo'q eski mahsulotlar (raqamsiz yoki boshqa raqamli) katalogdan olib tashlanadi.
    Qayta ishga tushirsa bo'ladi: tayyor bo'lganlar takror yaratilmaydi."""
    rows, xato = papkani_tekshir(folder)
    for x in xato:
        print("! " + x)
    if any(x.startswith("Bir xil raqam") for x in xato):
        raise SystemExit("Bir xil raqamli fayllar bor: avval nomlarini tuzating.")
    if not rows:
        raise SystemExit(f"{folder} da raqamli rasm topilmadi (kutilgan nom: 001-Mahsulot nomi.png).")
    narxlar = narxlar_fayldan(narx_fayl)
    store, agent, worker = setup()
    yangi_soni = yangilangan = 0
    for raqam, name, f in rows:
        p = store.catalog.by_raqam(raqam)
        if p:
            if name != p.name:
                store.catalog.rename(p.id, name)
            yangilangan += 1
        else:
            p = store.catalog.create(name, None, "", "")
            store.catalog.set_raqam(p.id, raqam)
            yangi_soni += 1
        if raqam in narxlar:
            store.catalog.set_price(p.id, narxlar[raqam])
        await worker.set_original(p.id, to_jpeg(f))
        p = store.catalog.get(p.id)
        if tavsif:
            for urinish in range(3):  # AI limitga tushsa tavsif bo'sh qaytadi: kutib qayta urinadi
                await describe(agent, store, p.id, store.catalog.original_path(p.id).read_bytes())
                if store.catalog.get(p.id).tavsif:
                    break
                print(f"   ! tavsif bo'sh, {30 * (urinish + 1)} s kutiladi")
                await asyncio.sleep(30 * (urinish + 1))
            await asyncio.sleep(pauza)
        else:
            print(f"#{p.id} {p.title} — {fmt_price(p.price)}")
    olib_tashlandi = 0
    if almashtir:
        bor = {r for r, _, _ in rows}
        for p in store.catalog.all():
            if p.raqam is None or p.raqam not in bor:
                store.catalog.deactivate(p.id)
                olib_tashlandi += 1
                print(f"🗑 #{p.id} {p.name}: papkada yo'q, katalogdan olindi")
    for r in sorted(set(narxlar) - {r for r, _, _ in rows}):
        print(f"❌ Narx berilgan, lekin papkada {r:03d} raqamli rasm yo'q")
    narxsiz = [p for p in store.catalog.all() if p.price is None]
    print(f"\nTayyor: {yangi_soni} ta yangi, {yangilangan} ta yangilandi, {olib_tashlandi} ta olib tashlandi. "
          f"Narxi kiritilmagan: {len(narxsiz)} ta"
          + (" (" + ", ".join(fmt_raqam(p.raqam) or f"#{p.id}" for p in narxsiz[:30]) + ")" if narxsiz else ""))


def narxlar_yoz(path: str) -> None:
    """'001 55.000' qatorli fayldan narxlarni raqam bo'yicha yozadi."""
    store, _, _ = setup()
    rows, bad = parse_narxlar(Path(path).read_text(encoding="utf-8-sig"))
    done, missing = store.catalog.apply_narxlar(rows)
    for d in done:
        print("✅ " + d)
    for m in missing:
        print(f"❌ {m:03d}: bunday raqamli mahsulot yo'q")
    for b in bad:
        print(f"⚠️ tushunilmadi: {b}")
    print(f"\n{len(done)} ta narx yozildi, {len(missing)} ta raqam topilmadi, {len(bad)} ta qator tushunilmadi.")


def royxat(path: str) -> None:
    store, _, _ = setup()
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["id", "nom", "bolim", "narx"])
        for p in sorted(store.catalog.all(), key=lambda x: x.id):
            w.writerow([p.id, p.name, p.kategoriya, "" if p.price is None else p.price])
    print(f"Yozildi: {path}")


def narx(path: str) -> None:
    """id;nom;bolim;narx ro'yxatidan narx va o'zgargan nomni yozadi. Bo'sh narx = kelishiladi."""
    store, _, _ = setup()
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    for r in rows:
        p = store.catalog.get(int(r["id"]))
        if not p:
            print(f"#{r['id']}: topilmadi")
            continue
        raw = re.sub(r"\D", "", r.get("narx") or "")
        price = int(raw) if raw else None
        if price != p.price:
            store.catalog.set_price(p.id, price)
        nom = (r.get("nom") or "").strip()
        if nom and nom != p.name:
            store.catalog.rename(p.id, nom)
        print(f"#{p.id} {nom or p.name} — {fmt_price(price)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--yangi" and len(a) >= 2:
        flags = a[2:]
        nf = flags[flags.index("--narxlar") + 1] if "--narxlar" in flags[:-1] else None
        asyncio.run(yangi(a[1], nf, "--almashtir" in flags, "--tavsifsiz" not in flags))
    elif a and a[0] == "--tekshir" and len(a) == 2:
        rows, xato = papkani_tekshir(a[1])
        for r, n, f in rows:
            print(f"{r:03d}  {n}   ({f.name})")
        for x in xato:
            print("! " + x)
        print(f"\n{len(rows)} ta raqamli rasm.")
    elif len(a) == 2 and a[0] == "--narxlar":
        narxlar_yoz(a[1])
    elif len(a) == 2 and a[0] == "--papka":
        asyncio.run(papka(a[1]))
    elif len(a) == 2 and a[0] == "--royxat":
        royxat(a[1])
    elif len(a) == 2 and a[0] == "--narx":
        narx(a[1])
    elif a and a[0] == "--bolimla":
        asyncio.run(bolimla("--hammasi" in a))
    elif a == ["--qayta"]:
        asyncio.run(qayta())
    elif a == ["--rasm"]:
        asyncio.run(rasmlar())
    elif not a or len(a) % 2:
        raise SystemExit(__doc__)
    else:
        asyncio.run(main(list(zip(a[::2], a[1::2]))))
