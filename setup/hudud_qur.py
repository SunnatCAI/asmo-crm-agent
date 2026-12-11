"""O'zbekiston viloyat -> tuman/shahar -> mahalla ro'yxatini (web/hudud.json) yig'adi.

Manba: https://github.com/pdlpad/SOATO (CC BY 4.0), 9 471 mahalla, SOATO kodlari bilan.
Yangilash:
  git clone --depth 1 https://github.com/pdlpad/SOATO.git /tmp/soato
  python setup/hudud_qur.py /tmp/soato/data web/hudud.json

Natija (ixcham JSON):
  {"manba": "...", "v": [{"n": lotin, "k": kirill, "t": [{"n", "k", "sh": 1 (shahar bo'lsa), "m": [[lotin, kirill], ...]}]}]}
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

LOTIN = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ь": "", "ы": "i", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
    # qoraqalpoq harflari
    "ә": "a", "ө": "o'", "ү": "u", "ң": "ng", "і": "i", "ı": "i",
}
UNLI = set("аеёиоуэюяўәөүіы")


def lotin(s: str) -> str:
    out = []
    for i, ch in enumerate(s):
        lo = ch.lower()
        prev = s[i - 1].lower() if i else ""
        if lo == "е":
            r = "ye" if (not prev or not prev.isalpha() or prev in UNLI or prev in "ъь") else "e"
        elif lo == "ц":
            r = "ts" if prev in UNLI else "s"
        elif lo in LOTIN:
            r = LOTIN[lo]
        else:
            out.append(ch)
            continue
        if ch != lo and r:   # bosh harf: "Ш" -> "Sh", butun so'z katta bo'lsa "SH"
            nxt = s[i + 1] if i + 1 < len(s) else ""
            r = r.upper() if (nxt.isupper() and len(r) > 1 and r[1] != "'") else r[0].upper() + r[1:]
        out.append(r)
    return "".join(out)


def toza(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip().strip(",")
    name = re.sub(r"\s*\b(МФЙ|MFY|ОФЙ|ҚФЙ|ШФЙ)\.?$", "", name, flags=re.I).strip()
    return name


def viloyat_nomi(kir: str, soato: str) -> str:
    if soato == "1726":
        return "Тошкент шаҳри"
    if soato == "1735":
        return "Қорақалпоғистон Республикаси"
    kir = re.sub(r"\s+в\.$", "", kir)              # "Тошкент в." -> "Тошкент"
    return kir if "вилоят" in kir.lower() else kir + " вилояти"


def main(src: Path, dest: Path) -> None:
    regions = []
    nomalum = set()
    jami = 0
    for rj in sorted((src / "regions").glob("*.json")):
        r = json.loads(rj.read_text(encoding="utf-8"))
        rs = r["soato"]
        tumanlar = []
        for dj in sorted((src / "districts" / rs).glob("*.json")):
            d = json.loads(dj.read_text(encoding="utf-8"))
            ds = d["soato"].replace("+", "_")
            csv_path = src / "mahallas" / rs / f"{ds}.csv"
            if not csv_path.exists():
                continue
            with csv_path.open(encoding="utf-8", newline="") as f:
                rows = [x for x in csv.DictReader(f) if "no_data" not in (x.get("quality_flags") or "")]
            seen, mahallalar = set(), []
            for x in rows:
                k = toza(x["name"])
                if not k or k.lower() in seen:
                    continue
                seen.add(k.lower())
                lt = lotin(k)
                nomalum.update(c for c in lt if c.isalpha() and not c.isascii())
                mahallalar.append([lt, k])
            mahallalar.sort(key=lambda m: m[0].lower().replace("'", ""))
            jami += len(mahallalar)
            # manbada ba'zan shahar va tuman bitta ro'yxat: "Наманган шаҳри; Наманган тумани"
            dk = toza(d["name_soato"]).replace("; ", " ва ")
            t = {"n": lotin(dk), "k": dk, "m": mahallalar}
            if ds[4] == "4":                     # SOATO: 4xx = viloyatga bo'ysunuvchi shahar
                t["sh"] = 1
            tumanlar.append(t)
        # avval shaharlar, keyin tumanlar (alifbo bo'yicha)
        tumanlar.sort(key=lambda t: (0 if t.get("sh") else 1, t["n"].lower().replace("'", "")))
        vk = viloyat_nomi(r["name"], rs)
        regions.append({"n": lotin(vk), "k": vk, "s": rs, "t": tumanlar})
    tartib = lambda v: (0 if v["s"] == "1726" else 1 if v["s"] == "1735" else 2, v["n"].lower().replace("'", ""))
    regions.sort(key=tartib)
    for v in regions:
        del v["s"]
    out = {"manba": "pdlpad/SOATO (CC BY 4.0), https://github.com/pdlpad/SOATO", "v": regions}
    dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(regions)} viloyat, {sum(len(v['t']) for v in regions)} tuman/shahar, {jami} mahalla -> {dest}")
    if nomalum:
        print("O'girilmagan harflar:", "".join(sorted(nomalum)))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
