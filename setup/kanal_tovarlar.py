"""Telegram kanal/guruh eksportidan (Telegram Desktop, JSON) tovar rasmlarini ajratish.

  python setup/kanal_tovarlar.py <eksport papkasi> <natija papkasi> [--chiqar K0012,K0759-K0794] [--shubhali K0120-K0125]

- Faqat do'kon nomidan (kanal) joylangan rasmlar olinadi, mijozlar yuborgan rasmlar tashlanadi.
- Ko'rinishi bir xil rasmlar (perceptual hash) bitta bo'ladi. Izohdagi o'lcham yoki narx boshqa bo'lsa, alohida qoladi.
- Natija: <natija>/K0001-Nom.jpg ... va kanal-tovarlar.xlsx (kod, nom, kanal №, o'lcham, narx, sana, nusxalar).
  Dublikatlar <natija>/_chiqarilgan/dublikat/ ga, --chiqar dagi kodlar _chiqarilgan/tovar-emas/ ga,
  --shubhali dagilar _shubhali/ ga (egasi qarab chiqadi). Kodlar chiqarilganlar bilan ham o'zgarmaydi.
- Asl eksport papkasiga tegilmaydi.
"""
from __future__ import annotations

import collections
import json
import re
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageOps

HAMMING = 6   # 64 bitli dHash farqi: shundan kam bo'lsa bir xil rasm

BOILER = re.compile(r"(laminatsiya|po'?kak|dekorativ burchak|bts|taxi|manzil|murojat|aloqa|instagram|telegram|"
                    r"xaridingiz|\+998|@\w+|^\s*a[345]\s*$)", re.I)
NUM = re.compile(r"(?:№|No[:.]?)\s*(\d{1,4})", re.I)
PRICE = re.compile(r"narx\w*\s*:?\s*([\d][\d .,/]*\d)", re.I)
SIZE = re.compile(r"(\d+(?:[.,]\d+)?\s?(?:sm|cm|mm|m|metr|kg|gr|g|l|litr|ml)\b|\b[ABА][0-6]\b|\b\d+\s?x\s?\d+\b|"
                  r"\b(?:XXL|XL|L|M|S|XS)\b|\b\d+\s?(?:ta|dona|li|lik)\b)", re.I)
EMOJI = re.compile(r"[^\w\s'‘’`№:.,/()+\-x×]", re.U)


def text_of(m: dict) -> str:
    t = m.get("text")
    return t if isinstance(t, str) else "".join(x if isinstance(x, str) else x.get("text", "") for x in t)


def title_of(caption: str) -> str:
    """Izohdagi tovar nomi: reklama qatorlarisiz birinchi mazmunli qator, № va emojilarsiz."""
    m = re.search(r"\[([^\]]+)\]", caption)          # "🛒 [Archa oyinchogi] 💰 Narxi: ..." formati
    if m:
        return m.group(1).strip()
    for line in caption.splitlines():
        if not line.strip() or BOILER.search(line):
            continue
        line = NUM.sub("", EMOJI.sub(" ", line))
        line = re.sub(r"\s+", " ", line).strip(" .,:-")
        if len(line) >= 3:
            return line[:80]
    return ""


def price_of(caption: str) -> str:
    m = PRICE.search(caption)
    return re.sub(r"\s+", "", m.group(1)) if m else ""


def sizes_of(caption: str, title: str) -> str:
    """O'lcham: nom qatori va izohning reklama bo'lmagan qatorlaridan (umumiy "A4 A3 laminatsiya" hisobga olinmaydi)."""
    lines = [title] + [ln for ln in caption.splitlines() if ln.strip() and not BOILER.search(ln)]
    found = []
    for ln in lines:
        for s in SIZE.findall(ln):
            s = re.sub(r"\s+", "", s).lower()
            if s not in found:
                found.append(s)
    return ", ".join(found)


def dhash(path: Path) -> int:
    with Image.open(path) as im:
        g = ImageOps.exif_transpose(im).convert("L").resize((9, 8), Image.LANCZOS)
        px = list(g.tobytes())
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return bits


def safe_name(s: str) -> str:
    s = re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:60] or "nomsiz"


def collect(export: Path) -> list[dict]:
    msgs = json.loads((export / "result.json").read_text(encoding="utf-8"))["messages"]
    own = [m for m in msgs if m.get("type") == "message" and "photo" in m
           and str(m.get("from_id", "")).startswith("channel") and (export / m["photo"]).exists()]
    groups = collections.defaultdict(list)
    for m in own:
        groups[(m["from_id"], m["date"])].append(m)
    items = []
    for m in own:
        cap = text_of(m).strip()
        if not cap:   # albomdagi izohsiz rasm: albomda bittagina izoh bo'lsa, o'shani oladi
            caps = {text_of(x).strip() for x in groups[(m["from_id"], m["date"])]} - {""}
            cap = caps.pop() if len(caps) == 1 else ""
        title = title_of(cap)
        path = export / m["photo"]
        with Image.open(path) as im:
            w, h = im.size
        n = NUM.search(cap)
        items.append({"msg": m["id"], "date": m["date"][:10], "path": path, "caption": cap, "title": title,
                      "num": n.group(1) if n else "", "price": price_of(cap), "size": sizes_of(cap, title),
                      "px": w * h, "hash": dhash(path)})
    return items


def dedupe(items: list[dict]) -> tuple[list[dict], list[tuple[dict, dict]]]:
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            same_num = items[i]["num"] and items[i]["num"] == items[j]["num"]
            if same_num or bin(items[i]["hash"] ^ items[j]["hash"]).count("1") <= HAMMING:
                parent[find(i)] = find(j)
    clusters = collections.defaultdict(list)
    for i, it in enumerate(items):
        clusters[find(i)].append(it)
    keep, dropped = [], []
    for members in clusters.values():
        variants = collections.defaultdict(list)   # bir xil rasm, lekin boshqa narx/o'lcham -> alohida tovar
        for it in members:
            variants[(it["price"], it["size"])].append(it)
        plain = variants.pop(("", ""), []) if len(variants) > 1 else []   # narx/o'lchamsiz nusxa: takror
        for vs in variants.values():
            best = max(vs, key=lambda x: (bool(x["title"]), x["px"], x["date"]))
            best["copies"] = len(vs)
            best["nums"] = sorted({x["num"] for x in vs if x["num"]}, key=int)
            keep.append(best)
            dropped += [(x, best) for x in vs if x is not best]
        dropped += [(x, best) for x in plain]
    keep.sort(key=lambda x: (x["date"], x["msg"]))
    return keep, dropped


def write(keep, dropped, out: Path, exclude: dict[str, str]) -> None:
    """exclude: kod -> papka (masalan "_chiqarilgan/tovar-emas" yoki "_shubhali"). Kodlar o'zgarmaydi."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    dup_dir = out / "_chiqarilgan" / "dublikat"
    for d in [out, dup_dir] + [out / f for f in set(exclude.values())]:
        d.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Tovarlar"
    ws.append(["Kod", "Nomi (izohdan)", "Kanal №", "O'lcham", "Narx (izohdan)", "Post sanasi", "Nusxalar",
               "Fayl", "Izoh"])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="183B32")
    codes = {}
    for i, it in enumerate(keep, start=1):
        code = f"K{i:04d}"
        codes[id(it)] = code
        name = f"{code}-{safe_name(it['title'])}{it['path'].suffix.lower()}"
        target = (out / exclude[code] if code in exclude else out) / name
        shutil.copy2(it["path"], target)
        if code in exclude:
            continue
        ws.append([code, it["title"], ", ".join(it["nums"]), it["size"], it["price"], it["date"], it["copies"],
                   name, re.sub(r"\s+", " ", it["caption"])[:300]])
    for x, best in dropped:
        shutil.copy2(x["path"], dup_dir / f"{codes[id(best)]}-nusxa-{x['msg']}{x['path'].suffix.lower()}")
    for col, w in zip("ABCDEFGHI", (8, 40, 10, 14, 14, 11, 9, 40, 60)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:I{ws.max_row}"
    wb.save(out / "kanal-tovarlar.xlsx")


def codes_of(spec: str) -> list[str]:
    """"K0012,K0759-K0794" -> ["K0012", "K0759", ..., "K0794"]."""
    out = []
    for part in spec.upper().replace(" ", "").split(","):
        if "-" in part:
            a, b = (int(x.lstrip("K")) for x in part.split("-"))
            out += [f"K{i:04d}" for i in range(a, b + 1)]
        elif part:
            out.append(part)
    return out


def main(argv: list[str]) -> None:
    export, out = Path(argv[0]), Path(argv[1])
    exclude = {}
    for flag, folder in (("--chiqar", "_chiqarilgan/tovar-emas"), ("--shubhali", "_shubhali")):
        if flag in argv:
            exclude.update({c: folder for c in codes_of(argv[argv.index(flag) + 1])})
    items = collect(export)
    keep, dropped = dedupe(items)
    if out.exists():
        shutil.rmtree(out)
    write(keep, dropped, out, exclude)
    print(f"Do'kon rasmlari: {len(items)} | noyob tovar: {len(keep)} | dublikat: {len(dropped)} | "
          f"tovar emas: {sum(v.startswith('_chiq') for v in exclude.values())} | "
          f"shubhali: {sum(v == '_shubhali' for v in exclude.values())} | qoldi: {len(keep) - len(exclude)}")
    print(f"Narxli: {sum(1 for k in keep if k['price'])} | izohsiz/nomsiz: {sum(1 for k in keep if not k['title'])} | "
          f"bir xil rasm, boshqa narx/o'lcham: "
          f"{sum(1 for k in keep if k['copies'] and any(o is not k and o['hash'] == k['hash'] for o in keep))}")


if __name__ == "__main__":
    main(sys.argv[1:])
