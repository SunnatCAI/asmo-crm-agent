"""BTS Express punktlari ro'yxatini bts.uz/uz/nashi-ofisi sahifalaridan yig'ib, web/bts.json ga yozadi.

Ishlatish (internet kerak):  python setup/bts_qur.py
Natija: {"manba", "olingan", "v": [{"n": viloyat, "p": [[kod, nom, tuman, manzil, moljal, vaqt, lat, lng], ...]}]}
Ilova xaritada shu punktlarni ko'rsatadi, mijoz bittasini tanlaydi; buyurtmada punkt kodi saqlanadi.
"""
import json
import re
import sys
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://bts.uz/uz/nashi-ofisi?id="
# bts.uz dagi hudud raqamlari (sahifadagi "regions" ro'yxatidan). Chet el filiallari kiritilmaydi.
REGIONS = {6: "Toshkent shahri", 11: "Qoraqalpog'iston Respublikasi", 2: "Andijon viloyati", 7: "Buxoro viloyati",
           15: "Farg'ona viloyati", 9: "Jizzax viloyati", 3: "Namangan viloyati", 10: "Navoiy viloyati",
           14: "Qashqadaryo viloyati", 8: "Samarqand viloyati", 12: "Sirdaryo viloyati", 13: "Surxondaryo viloyati",
           5: "Toshkent viloyati", 4: "Xorazm viloyati"}
OUT = Path(__file__).resolve().parent.parent / "web" / "bts.json"
COORD = re.compile(r"query=(-?\d+\.\d+),(-?\d+\.\d+)")


def toza(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


class Jadval(HTMLParser):
    """<h1>tuman</h1> ... <table> <tr><td>kod</td><td>nom</td><td><span>manzil</span><a href=...query=lat,lng>
    </td><td><span>mo'ljal</span>...</td><td>ish vaqti</td>... </tr>"""

    def __init__(self):
        super().__init__()
        self.rows, self.tuman = [], ""
        self.in_h1 = self.in_table = False
        self.h1 = ""
        self.row = None          # joriy qator: kataklar ro'yxati
        self.cell = None         # joriy katak: {"text", "span", "href"}
        self.span_depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h1":
            self.in_h1, self.h1 = True, ""
        elif tag == "table":
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.row = []
        elif self.row is not None and tag == "td":
            self.cell = {"text": "", "span": None, "href": ""}
        elif self.cell is not None:
            if tag == "span":
                self.span_depth += 1
                if self.cell["span"] is None:
                    self.cell["span"] = ""
            elif tag == "a" and "query=" in (a.get("href") or ""):
                self.cell["href"] = a["href"]
            elif tag == "br":
                self.cell["text"] += " "

    def handle_endtag(self, tag):
        if tag == "h1" and self.in_h1:
            self.in_h1, self.tuman = False, toza(self.h1)
        elif tag == "table":
            self.in_table = False
        elif tag == "span" and self.cell is not None and self.span_depth:
            self.span_depth -= 1
        elif tag == "td" and self.cell is not None:
            self.row.append(self.cell)
            self.cell, self.span_depth = None, 0
        elif tag == "tr" and self.row is not None:
            if len(self.row) >= 5:
                self.rows.append((self.tuman, self.row))
            self.row = None

    def handle_data(self, data):
        if self.in_h1:
            self.h1 += data
        if self.cell is not None:
            self.cell["text"] += data
            if self.span_depth == 1 and self.cell["span"] is not None:
                self.cell["span"] += data


def vaqt_matn(text: str) -> str:
    t = toza(text)
    return re.sub(r"\s*;\s*", "; ", t).strip("; ")


def yig(rid: int) -> list[list]:
    req = urllib.request.Request(BASE + str(rid), headers={"User-Agent": "Mozilla/5.0 (asmo-katalog)"})
    html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    p = Jadval()
    p.feed(html)
    out = []
    for tuman, cells in p.rows:
        kod, nom = toza(cells[0]["text"]), toza(cells[1]["text"])
        m = COORD.search(cells[2]["href"])
        if not kod or not m:
            continue
        manzil = toza(cells[2]["span"] if cells[2]["span"] is not None else cells[2]["text"])
        moljal = toza(cells[3]["span"] if cells[3]["span"] is not None else "")
        lat, lng = round(float(m.group(1)), 6), round(float(m.group(2)), 6)
        if not (37 <= lat <= 46 and 55 <= lng <= 74):    # O'zbekistondan tashqari = xato koordinata
            print(f"  ! {kod} {nom}: koordinata noto'g'ri ({lat}, {lng}), tashlab ketildi", file=sys.stderr)
            continue
        out.append([kod, nom, tuman, manzil, moljal, vaqt_matn(cells[4]["text"]), lat, lng])
    return out


def main():
    v, kodlar = [], set()
    for rid, name in REGIONS.items():
        rows = [r for r in yig(rid) if r[0] not in kodlar]
        kodlar.update(r[0] for r in rows)
        print(f"{name}: {len(rows)} ta punkt")
        v.append({"n": name, "p": rows})
        time.sleep(0.5)
    total = sum(len(x["p"]) for x in v)
    if total < 200:
        sys.exit(f"Juda kam punkt topildi ({total}): sayt tuzilishi o'zgargan bo'lishi mumkin. Fayl yozilmadi.")
    OUT.write_text(json.dumps({"manba": "bts.uz/uz/nashi-ofisi", "olingan": time.strftime("%Y-%m-%d"), "v": v},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Jami {total} ta punkt -> {OUT}")


if __name__ == "__main__":
    main()
