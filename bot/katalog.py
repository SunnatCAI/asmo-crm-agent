"""Mahsulotlar katalogi: rasm + nom + narx. Xodimlar guruhidan to'ldiriladi, AI mijozga rasmini yuboradi."""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .bolimlar import DARAXT, ESKI, Bolimlar, default_bolim

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    price INTEGER,              -- so'mda; NULL = kelishiladi
    note TEXT NOT NULL DEFAULT '',
    photo_file_id TEXT NOT NULL,  -- Telegram file_id; bo'sh bo'lsa rasm katalog/<id>.jpg dan yuklanadi
    active INTEGER NOT NULL DEFAULT 1,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_price_changes (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    previous_price INTEGER,
    price INTEGER,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS catalog_price_changes_product ON catalog_price_changes(product_id, id);
CREATE TRIGGER IF NOT EXISTS log_catalog_price_change
AFTER UPDATE OF price ON products
WHEN OLD.price IS NOT NEW.price
BEGIN
    INSERT INTO catalog_price_changes(product_id, previous_price, price, created_at)
    VALUES (NEW.id, OLD.price, NEW.price, CAST(strftime('%s', 'now') AS INTEGER));
END;
"""
# qoldiq ombordan (bot/inventory.py) olinadi: sotuvga ochiq son = fizik qoldiq - buyurtmaga band qilingan.
# Ombor yozuvi yo'q mahsulot = qoldiq yuritilmaydi (None). products.qoldiq ustuni faqat eski bazadan ko'chirish uchun.
COLS = ("id, name, price, note, photo_file_id, tavsif, kategoriya, updated_at, raqam, kalitlar, "
        "nom_ru, nom_en, nom_kr, "
        "(SELECT quantity FROM available_inventory av WHERE av.product_id=products.id) AS qoldiq, "
        "bolim_id, rang, yosh, material")

# Eng yuqori (ildiz) bo'limlar. To'liq daraxt (pastki bo'limlar) bot/bolimlar.py da, admin panel tahrirlaydi.
KATEGORIYALAR = [d[0] for d in DARAXT]


def match_kategoriya(text: str) -> str:
    t = re.sub(r"[^a-zа-я]", "", (text or "").lower())
    for k in [*KATEGORIYALAR, *ESKI]:
        if re.sub(r"[^a-z]", "", k.lower()) in t:
            return ESKI.get(k, k)
    return "Boshqa"

# "Qorbobo katta - 25000", "Qorbobo 25 000 so'm", "Daftar: 5.000 сум", "Bezak to'plami - kelishiladi"
_PRICE_RE = re.compile(r"[\s\-–—:=]*(\d[\d\s.,]*\d|\d)\s*(?:so['ʻ’`]?m|сўм|сум|sum|uzs)?\.?\s*$", re.IGNORECASE)
_DEAL_RE = re.compile(r"[\s\-–—:=]*(kelishiladi|келишилади|kelishamiz)\s*$", re.IGNORECASE)


class ParseError(ValueError):
    pass


def parse_caption(caption: str) -> tuple[str, int | None, str]:
    """Rasm izohidan (nom, narx, qo'shimcha izoh) ajratadi. 1-qator: 'Nom - narx', qolgan qatorlar: izoh."""
    lines = [ln.strip() for ln in (caption or "").strip().splitlines() if ln.strip()]
    if not lines:
        raise ParseError("izoh bo'sh")
    first, note = lines[0], "\n".join(lines[1:])
    m = _DEAL_RE.search(first)
    if m:
        name, price = first[:m.start()], None
    else:
        m = _PRICE_RE.search(first)
        if not m:
            raise ParseError("narx topilmadi")
        price = int(re.sub(r"\D", "", m.group(1)))
        name = first[:m.start()]
    name = name.strip(" -–—:=,")
    if not name:
        raise ParseError("nom topilmadi")
    return name, price, note


def fmt_price(price: int | None) -> str:
    return "kelishiladi" if price is None else f"{price:,}".replace(",", " ") + " so'm"


def fmt_raqam(raqam: int | None) -> str:
    """Katalog raqami (rasm fayli boshidagi tartib raqami): 1 -> '001'."""
    return "" if raqam is None else f"{raqam:03d}"


# Raqam bo'yicha narx qatorlari: "001 55.000", "001-Mahsulot nomi.png 55.000", "№12 - 30 000 so'm", "7 kelishiladi"
_NARX_QATOR_RE = re.compile(r"^\s*(?:№|#)?\s*(\d{1,4})(?!\d)(.*)$", re.IGNORECASE)
_NARX_OXIR_RE = re.compile(r"(\d{1,3}(?:[ .,'’]\d{3})+|\d+)\s*(?:so['ʻ’`]?m|сўм|сум|sum|uzs|ming)?\.?\s*$",
                           re.IGNORECASE)


def parse_narxlar(text: str) -> tuple[list[tuple[int, int | None]], list[str]]:
    """Ko'p qatorli matndan [(raqam, narx yoki None=kelishiladi)] va tushunilmagan qatorlarni ajratadi.
    Birinchi son: mahsulot raqami. Qator oxiridagi son: narx ('55.000', '55 000', '55000' -> 55000).
    Narx 'ming' bilan yozilsa ('55 ming') ming so'm deb olinadi."""
    out, bad = [], []
    for raw in (text or "").splitlines():
        line = raw.strip().strip("•-*").strip()
        if not line:
            continue
        m = _NARX_QATOR_RE.match(line)
        if not m:
            bad.append(raw.strip())
            continue
        raqam, rest = int(m.group(1)), m.group(2).strip()
        if _DEAL_RE.search(rest) or rest.lower().strip(" -–—:=") in ("kelishiladi", "-", "yo'q"):
            out.append((raqam, None))
            continue
        pm = _NARX_OXIR_RE.search(rest)
        if not pm:
            bad.append(raw.strip())
            continue
        price = int(re.sub(r"\D", "", pm.group(1)))
        if "ming" in pm.group(0).lower():
            price *= 1000
        if price < 100:   # so'mdagi narx 100 dan kam bo'lmaydi: "Kubik 3 yosh" dagi 3 narx emas
            bad.append(raw.strip())
            continue
        out.append((raqam, price))
    return out, bad


@dataclass
class Product:
    id: int
    name: str
    price: int | None
    note: str
    photo_file_id: str
    tavsif: str = ""   # AI rasmga qarab yozgan ko'rinish tavsifi (mijoz ta'rifi/rasmini tanish uchun)
    kategoriya: str = ""
    updated_at: float = 0.0
    raqam: int | None = None   # mijozga ko'rinadigan katalog raqami (rasm fayli: "001-Nom.png" -> 1)
    kalitlar: str = ""         # AI yozgan qidiruv so'zlari: ruscha, inglizcha, kirillcha, xalq nomlari
    nom_ru: str = ""           # AI tarjimalari (ilovada til tanlanganda ko'rinadi)
    nom_en: str = ""
    nom_kr: str = ""           # o'zbekcha kirill yozuvida
    qoldiq: int | None = None  # omborda necha dona (None = hisoblanmaydi, 0 = tugagan)
    bolim_id: int | None = None  # eng aniq bo'lim (bot/bolimlar.py)
    rang: str = ""               # filtr: "qizil,sariq"
    yosh: int | None = None      # filtr: necha yoshdan
    material: str = ""           # filtr: "yogoch"

    def public(self) -> dict:
        """Ilova (Mini App) uchun: ichki maydonlarsiz."""
        return {"id": self.id, "raqam": fmt_raqam(self.raqam), "name": self.name, "price": self.price,
                "note": self.note, "kategoriya": self.kategoriya or "Boshqa", "v": int(self.updated_at),
                "s": f"{self.kalitlar} {self.tavsif}".strip(),
                "ru": self.nom_ru, "en": self.nom_en, "kr": self.nom_kr,   # s: qidiruv, ru/en/kr: til
                "q": self.qoldiq,                                         # q: omborda qolgan (None = noma'lum)
                "b": self.bolim_id, "rang": [r for r in self.rang.split(",") if r],   # b: bo'lim; filtrlar
                "yosh": self.yosh, "mat": self.material}

    @property
    def title(self) -> str:
        """Mijozga ko'rinadigan nom: '№001 Nom' (raqami bo'lmasa faqat nom)."""
        return f"№{fmt_raqam(self.raqam)} {self.name}" if self.raqam is not None else self.name

    def line(self) -> str:
        s = f"#{self.id} {self.title} — {fmt_price(self.price)}"
        return s + (f" ({self.note.replace(chr(10), '; ')})" if self.note else "")

    def prompt_line(self) -> str:
        return self.line() + (f"\n    ko'rinishi: {self.tavsif}" if self.tavsif else "")

    def caption(self) -> str:
        return f"{self.title}\n💰 {fmt_price(self.price)}" + (f"\n{self.note}" if self.note else "")


class Catalog:
    def __init__(self, db: sqlite3.Connection, photo_dir: Path | None = None):
        self.db = db
        self.photo_dir = photo_dir or Path("/data/katalog")
        self.db.executescript(SCHEMA)
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(products)")]
        if "tavsif" not in cols:
            self.db.execute("ALTER TABLE products ADD COLUMN tavsif TEXT NOT NULL DEFAULT ''")
        for col, ddl in (("kategoriya", "TEXT NOT NULL DEFAULT ''"),
                         ("rotate", "INTEGER NOT NULL DEFAULT 0"),      # asl rasmni qancha burish (soat yo'nalishida)
                         ("rejim", "TEXT NOT NULL DEFAULT 'auto'"),     # auto: fon olinadi | asl: rasm o'zi joylanadi
                         ("ishlov", "TEXT NOT NULL DEFAULT ''"),        # '' tayyor | jarayonda | xato
                         ("raqam", "INTEGER"),                          # rasm faylidagi tartib raqami (001 -> 1)
                         ("kalitlar", "TEXT NOT NULL DEFAULT ''"),       # qidiruv so'zlari (ko'p tilda)
                         ("vektor", "BLOB"),                               # ma'no bo'yicha qidiruv (embedding)
                         ("qidiruv_hash", "TEXT NOT NULL DEFAULT ''"),  # nom+tavsif o'zgarsa qayta hisoblanadi
                         ("nom_ru", "TEXT NOT NULL DEFAULT ''"),          # nom tarjimalari (ilova tili)
                         ("nom_en", "TEXT NOT NULL DEFAULT ''"),
                         ("nom_kr", "TEXT NOT NULL DEFAULT ''"),          # o'zbekcha kirill yozuvida
                         ("tarjima_hash", "TEXT NOT NULL DEFAULT ''"),   # nom o'zgarsa qayta tarjima qilinadi
                         ("qoldiq", "INTEGER")):                          # omborda necha dona (NULL = hisoblanmaydi)
            if col not in cols:
                self.db.execute(f"ALTER TABLE products ADD COLUMN {col} {ddl}")
        self.db.commit()
        from .inventory import migrate as ombor_migrate   # (aylanma import bo'lmasin: shu yerda)
        ombor_migrate(self.db)
        self._qoldiqni_omborga_kochir()
        self.bolimlar = Bolimlar(self.db)

    def _qoldiqni_omborga_kochir(self) -> None:
        """Bir martalik: admin paneldan products.qoldiq ga yozilgan sonlar ombor jadvaliga o'tadi."""
        rows = self.db.execute("SELECT id, qoldiq FROM products WHERE qoldiq IS NOT NULL").fetchall()
        if not rows:
            return
        now = int(time.time())
        with self.db:
            for pid, qty in rows:
                if not self.db.execute("SELECT 1 FROM inventory WHERE product_id=?", (pid,)).fetchone():
                    self.db.execute("INSERT INTO inventory(product_id, quantity) VALUES (?, ?)", (pid, max(0, qty)))
                    self.db.execute("INSERT INTO inventory_movements(product_id, delta, request_id, created_at) "
                                    "VALUES (?, ?, ?, ?)", (pid, max(0, qty), f"initial:{pid}", now))
                self.db.execute("UPDATE products SET qoldiq=NULL WHERE id=?", (pid,))

    def _row(self, r) -> Product:
        return Product(*r)

    def price_history(self, pid: int) -> list[dict]:
        rows = self.db.execute(
            "SELECT previous_price, price, created_at FROM catalog_price_changes "
            "WHERE product_id=? ORDER BY id DESC LIMIT 50", (pid,)
        )
        return [dict(previous_price=previous, price=price, created_at=created) for previous, price, created in rows]

    def photo_path(self, pid: int) -> Path:
        """Tayyor (ishlov berilgan) rasm."""
        return self.photo_dir / f"{pid}.jpg"

    def original_path(self, pid: int) -> Path:
        """Asl rasm (o'zgartirilmaydi, qayta ishlov shundan qilinadi)."""
        return self.photo_dir / "asl" / f"{pid}.jpg"

    def admin_info(self, pid: int) -> dict:
        r = self.db.execute("SELECT rotate, rejim, ishlov FROM products WHERE id=?", (pid,)).fetchone()
        return {"rotate": r[0], "rejim": r[1], "ishlov": r[2]} if r else {}

    def set_photo_state(self, pid: int, **kw) -> None:
        """rotate / rejim / ishlov ni yangilaydi. Rasm o'zgarganda file_id tozalanadi."""
        sets, vals = [], []
        for k in ("rotate", "rejim", "ishlov"):
            if k in kw:
                sets.append(f"{k}=?")
                vals.append(kw[k])
        if kw.get("photo_changed"):
            sets += ["photo_file_id=''", "updated_at=?"]
            vals.append(time.time())
        if sets:
            self.db.execute(f"UPDATE products SET {', '.join(sets)} WHERE id=?", (*vals, pid))
            self.db.commit()

    def update_fields(self, pid: int, name: str, price: int | None, note: str, kategoriya: str,
                      tavsif: str) -> Product | None:
        self.db.execute("UPDATE products SET name=?, price=?, note=?, kategoriya=?, tavsif=?, updated_at=? "
                        "WHERE id=? AND active=1", (name, price, note, kategoriya, tavsif, time.time(), pid))
        self.db.commit()
        return self.get(pid)

    def create(self, name: str, price: int | None, note: str, kategoriya: str) -> Product:
        with self.db:
            return self.insert(name, price, note, kategoriya)

    def insert(self, name: str, price: int | None, note: str, kategoriya: str) -> Product:
        """Insert within the caller's transaction."""
        cur = self.db.execute("INSERT INTO products(name, price, note, photo_file_id, kategoriya, updated_at) "
                              "VALUES(?,?,?,?,?,?)", (name, price, note, "", kategoriya, time.time()))
        default_bolim(self.db, cur.lastrowid, kategoriya)
        return self.get(cur.lastrowid)

    def upsert(self, name: str, price: int | None, note: str, photo_file_id: str) -> tuple[Product, bool]:
        """Shu nomli faol mahsulot bo'lsa yangilaydi, bo'lmasa yangisini qo'shadi. (mahsulot, yangimi)"""
        row = self.db.execute("SELECT id FROM products WHERE active=1 AND lower(name)=lower(?)", (name,)).fetchone()
        now = time.time()
        if row:
            self.db.execute("UPDATE products SET price=?, note=?, photo_file_id=?, tavsif='', updated_at=? "
                            "WHERE id=?", (price, note, photo_file_id, now, row[0]))
            pid, new = row[0], False
        else:
            cur = self.db.execute(
                "INSERT INTO products(name, price, note, photo_file_id, updated_at) VALUES(?,?,?,?,?)",
                (name, price, note, photo_file_id, now))
            pid, new = cur.lastrowid, True
            default_bolim(self.db, pid, "")
        self.db.commit()
        return self.get(pid), new

    def get(self, pid: int) -> Product | None:
        r = self.db.execute(f"SELECT {COLS} FROM products WHERE id=? AND active=1", (pid,)).fetchone()
        return self._row(r) if r else None

    def all(self) -> list[Product]:
        rows = self.db.execute(f"SELECT {COLS} FROM products WHERE active=1 ORDER BY name COLLATE NOCASE").fetchall()
        return [self._row(r) for r in rows]

    def search(self, word: str) -> list[Product]:
        w = word.lower().lstrip("№#")
        if w.isdigit():
            p = self.by_raqam(int(w))
            if p:
                return [p]
        return [p for p in self.all() if w in p.name.lower() or w in p.note.lower() or w in p.tavsif.lower()
                or w in p.kalitlar.lower()]

    def by_raqam(self, raqam: int) -> Product | None:
        r = self.db.execute(f"SELECT {COLS} FROM products WHERE raqam=? AND active=1 ORDER BY id DESC LIMIT 1",
                            (raqam,)).fetchone()
        return self._row(r) if r else None

    def set_raqam(self, pid: int, raqam: int | None) -> Product | None:
        self.db.execute("UPDATE products SET raqam=?, updated_at=? WHERE id=? AND active=1", (raqam, time.time(), pid))
        self.db.commit()
        return self.get(pid)

    def apply_narxlar(self, rows: list[tuple[int, int | None]]) -> tuple[list[str], list[int]]:
        """Raqam bo'yicha narxlarni yozadi. (bajarilganlar matni, topilmagan raqamlar)."""
        done, missing = [], []
        for raqam, price in rows:
            p = self.by_raqam(raqam)
            if not p:
                missing.append(raqam)
                continue
            if price != p.price:
                p = self.set_price(p.id, price)
            done.append(f"№{fmt_raqam(raqam)} {p.name} — {fmt_price(price)}")
        return done, missing

    def set_file_id(self, pid: int, file_id: str) -> None:
        """Rasm Telegram'ga birinchi marta yuklangach, keyingi safar tez yuborish uchun (updated_at o'zgarmaydi)."""
        self.db.execute("UPDATE products SET photo_file_id=? WHERE id=?", (file_id, pid))
        self.db.commit()

    def set_tavsif(self, pid: int, tavsif: str) -> Product | None:
        self.db.execute("UPDATE products SET tavsif=?, updated_at=? WHERE id=? AND active=1",
                        (tavsif.strip(), time.time(), pid))
        self.db.commit()
        return self.get(pid)

    def set_kategoriya(self, pid: int, kategoriya: str) -> Product | None:
        self.db.execute("UPDATE products SET kategoriya=?, updated_at=? WHERE id=? AND active=1",
                        (kategoriya, time.time(), pid))
        self.db.commit()
        self.bolimlar.set_root_by_name(pid, kategoriya)   # bo'limlar daraxtida ham shu ildizga
        return self.get(pid)

    def set_qoldiq(self, pid: int, qoldiq: int | None) -> Product | None:
        """Admin paneldan: sotuvga ochiq qoldiqni (band qilinganlarsiz) belgilaydi. None = qoldiq yuritilmaydi.

        Ombordagi fizik son = kiritilgan son + buyurtmalarga band qilingan son. Har o'zgarish ombor
        harakati sifatida yoziladi (kassadagi sanoq shu orqali o'zgarishni sezadi).
        Band qilingan buyurtmasi bor mahsulotni "yuritilmaydi" qilib bo'lmaydi -> ValueError.
        """
        p = self.get(pid)
        if p is None or p.qoldiq == qoldiq:
            return p
        with self.db:
            row = self.db.execute("SELECT i.quantity, i.quantity - a.quantity FROM inventory i "
                                  "JOIN available_inventory a USING (product_id) WHERE i.product_id=?", (pid,)).fetchone()
            physical, band = row if row else (0, 0)
            if qoldiq is None:
                if band:
                    raise ValueError(f"{band} dona buyurtmaga band qilingan: avval buyurtmani yakunlang yoki bekor qiling")
                if self.db.execute("SELECT 1 FROM inventory WHERE product_id=? AND (barcode IS NOT NULL OR weight_g>0)",
                                   (pid,)).fetchone():
                    raise ValueError("Mahsulot kassada (shtrix-kod/vazn bilan) yuritiladi: qoldiqni bo'sh emas, 0 qiling")
                self.db.execute("DELETE FROM inventory WHERE product_id=?", (pid,))
                yangi = 0
            else:
                yangi = qoldiq + band
                self.db.execute("INSERT INTO inventory(product_id, quantity) VALUES (?, ?) "
                                "ON CONFLICT(product_id) DO UPDATE SET quantity=excluded.quantity", (pid, yangi))
            if yangi != physical:
                self.db.execute("INSERT INTO inventory_movements(product_id, delta, request_id, created_at) "
                                "VALUES (?, ?, ?, ?)", (pid, yangi - physical, f"admin:{time.time_ns()}", int(time.time())))
        return self.get(pid)

    def set_price(self, pid: int, price: int | None) -> Product | None:
        self.db.execute("UPDATE products SET price=?, updated_at=? WHERE id=? AND active=1", (price, time.time(), pid))
        self.db.commit()
        return self.get(pid)

    def rename(self, pid: int, name: str) -> Product | None:
        self.db.execute("UPDATE products SET name=?, updated_at=? WHERE id=? AND active=1", (name, time.time(), pid))
        self.db.commit()
        return self.get(pid)

    def deactivate(self, pid: int) -> Product | None:
        p = self.get(pid)
        if p:
            self.db.execute("UPDATE products SET active=0, updated_at=? WHERE id=?", (time.time(), pid))
            self.db.commit()
        return p

    def version(self) -> float:
        """Katalog o'zgarganini bilish uchun (AI tizim matnini qayta qurish)."""
        r = self.db.execute("SELECT COALESCE(MAX(updated_at), 0), COUNT(*) FROM products").fetchone()
        return float(r[0]) + r[1]

    def prompt_text(self) -> str:
        items = self.all()
        if not items:
            return "(katalog hali bo'sh)"
        return "\n".join(p.prompt_line() for p in items)
