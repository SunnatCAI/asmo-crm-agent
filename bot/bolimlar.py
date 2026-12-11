"""Katalog bo'limlari daraxti (Uzum kabi): bo'lim -> pastki bo'lim -> yana pastki bo'lim.

Mahsulot bitta bo'limga (eng aniq, chuqur bo'limga) bog'lanadi: products.bolim_id. Ota bo'limni ochgan mijoz
uning ichidagi hamma mahsulotni ko'radi. products.kategoriya = eng yuqori (ildiz) bo'lim nomi (eski kod,
CRM xizmat turi va kassa shundan foydalanadi).

Filtrlar uchun AI rasmga qarab mahsulotning rangi, yoshi va materialini ham yozadi (aniqlay olmasa bo'sh qoladi).
Bo'limlarni admin panel tahrirlaydi: qo'shish, nomini o'zgartirish, tartibi, doira rasmi, o'chirish.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import time

log = logging.getLogger(__name__)

# (nom, ruscha, inglizcha, kirillcha, [pastki bo'limlar])
DARAXT = [
    ("O'yinchoqlar", "Игрушки", "Toys", "Ўйинчоқлар", [
        ("Yumshoq o'yinchoqlar", "Мягкие игрушки", "Soft toys", "Юмшоқ ўйинчоқлар", []),
        ("Figuralar va hayvonlar", "Фигурки и животные", "Figures & animals", "Фигуралар ва ҳайвонлар", [
            ("Dinozavrlar", "Динозавры", "Dinosaurs", "Динозаврлар", []),
            ("Ferma hayvonlari", "Животные фермы", "Farm animals", "Ферма ҳайвонлари", []),
            ("Dengiz hayvonlari", "Морские животные", "Sea animals", "Денгиз ҳайвонлари", []),
        ]),
        ("Rolli o'yinlar", "Сюжетно-ролевые игры", "Pretend play", "Ролли ўйинлар", [
            ("Oshxona va idishlar", "Кухня и посуда", "Kitchen & dishes", "Ошхона ва идишлар", []),
            ("Usta asboblari", "Инструменты", "Tool sets", "Уста асбоблари", []),
            ("Yo'l va transport", "Дорога и транспорт", "Roads & transport", "Йўл ва транспорт", []),
            ("Meva va sabzavotlar", "Фрукты и овощи", "Fruits & vegetables", "Мева ва сабзавотлар", []),
        ]),
        ("Musiqali o'yinchoqlar", "Музыкальные игрушки", "Musical toys", "Мусиқали ўйинчоқлар", []),
        ("Poyezd va treklar", "Поезда и треки", "Trains & tracks", "Поезд ва треклар", []),
        ("Qum va suv o'yinchoqlari", "Для песка и воды", "Sand & water toys", "Қум ва сув ўйинчоқлари", []),
        ("Harakatli o'yinlar", "Подвижные игры", "Active play", "Ҳаракатли ўйинлар", [
            ("Bouling va uloqtirish", "Боулинг и броски", "Bowling & throwing", "Боулинг ва улоқтириш", []),
            ("Muvozanat va massaj", "Баланс и массаж", "Balance & massage", "Мувозанат ва массаж", []),
        ]),
    ]),
    ("Rivojlantiruvchi o'yinchoqlar", "Развивающие игрушки", "Learning toys", "Ривожлантирувчи ўйинчоқлар", [
        ("Saralash va moslash", "Сортеры и сопоставление", "Sorting & matching", "Саралаш ва мослаш", []),
        ("Labirintlar", "Лабиринты", "Mazes", "Лабиринтлар", []),
        ("Piramida va minoralar", "Пирамидки и башни", "Stacking toys", "Пирамида ва миноралар", []),
        ("Sanoq va matematika", "Счёт и математика", "Counting & maths", "Саноқ ва математика", []),
        ("Harflar va o'qish", "Буквы и чтение", "Letters & reading", "Ҳарфлар ва ўқиш", []),
        ("Soat va vaqt", "Часы и время", "Clocks & time", "Соат ва вақт", []),
        ("Mayda motorika", "Мелкая моторика", "Fine motor skills", "Майда моторика", []),
        ("Logopedik o'yinlar", "Логопедические игры", "Speech therapy games", "Логопедик ўйинлар", []),
    ]),
    ("Konstruktorlar", "Конструкторы", "Building sets", "Конструкторлар", [
        ("Magnitli konstruktorlar", "Магнитные конструкторы", "Magnetic sets", "Магнитли конструкторлар", [
            ("Magnit tayoqchalar", "Магнитные палочки", "Magnetic sticks", "Магнит таёқчалар", []),
            ("Magnit plastinkalar", "Магнитные плитки", "Magnetic tiles", "Магнит пластинкалар", []),
        ]),
        ("Lego uslubidagi", "Типа Лего", "Brick sets", "Лего услубидаги", [
            ("Chelakli", "В ведёрке", "In a bucket", "Челакли", []),
            ("Idishli", "В контейнере", "In a container", "Идишли", []),
            ("Qutili", "В коробке", "In a box", "Қутили", []),
        ]),
        ("Yog'och konstruktorlar", "Деревянные конструкторы", "Wooden sets", "Ёғоч конструкторлар", []),
        ("Metall konstruktorlar", "Металлические конструкторы", "Metal sets", "Металл конструкторлар", []),
    ]),
    ("Pazllar va jumboqlar", "Пазлы и головоломки", "Puzzles", "Пазллар ва жумбоқлар", [
        ("Yog'och pazllar", "Деревянные пазлы", "Wooden puzzles", "Ёғоч пазллар", []),
        ("Rasmli pazllar", "Пазлы с картинками", "Picture puzzles", "Расмли пазллар", []),
        ("Jumboqlar", "Головоломки", "Brain teasers", "Жумбоқлар", []),
    ]),
    ("Stol o'yinlari", "Настольные игры", "Board games", "Стол ўйинлари", [
        ("Oilaviy o'yinlar", "Семейные игры", "Family games", "Оилавий ўйинлар", []),
        ("Shaxmat va mantiq", "Шахматы и логика", "Chess & logic", "Шахмат ва мантиқ", []),
        ("Epchillik o'yinlari", "Игры на ловкость", "Dexterity games", "Эпчиллик ўйинлари", []),
        ("Xotira va diqqat", "Память и внимание", "Memory & attention", "Хотира ва диққат", []),
    ]),
    ("Ilm-fan va tajriba", "Наука и опыты", "Science", "Илм-фан ва тажриба", [
        ("Mikroskop va lupalar", "Микроскопы и лупы", "Microscopes & magnifiers", "Микроскоп ва лупалар", []),
        ("Inson tanasi", "Тело человека", "Human body", "Инсон танаси", []),
        ("Globus va xaritalar", "Глобусы и карты", "Globes & maps", "Глобус ва хариталар", []),
        ("Tajriba to'plamlari", "Наборы для опытов", "Experiment kits", "Тажриба тўпламлари", []),
    ]),
    ("Kanselyariya va kitoblar", "Канцтовары и книги", "Stationery & books", "Канцелярия ва китоблар", [
        ("LCD planshet va doskalar", "LCD-планшеты и доски", "LCD tablets & boards", "LCD планшет ва доскалар", []),
        ("Kitoblar", "Книги", "Books", "Китоблар", []),
    ]),
    ("Bezaklar va sovg'alar", "Украшения и подарки", "Decor & gifts", "Безаклар ва совғалар", []),
    ("Bog'cha hujjatlari", "Документы для детсада", "Kindergarten documents", "Боғча ҳужжатлари", []),
    ("Boshqa", "Другое", "Other", "Бошқа", []),
]

# Eski (bir darajali) bo'limdan yangi ildiz bo'limga: AI qayta ajratguncha mahsulot shu yerda turadi
ESKI = {"O'yinchoqlar": "O'yinchoqlar", "Stol o'yinlari": "Stol o'yinlari", "Konstruktor va pazllar": "Konstruktorlar",
        "Bezaklar": "Bezaklar va sovg'alar", "Kanselyariya": "Kanselyariya va kitoblar",
        "Bog'cha hujjatlari": "Bog'cha hujjatlari", "Boshqa": "Boshqa"}

# Filtrlar: kalit -> (o'zbekcha nomi, rang kodi). Ilova nomlarni o'z tilida ko'rsatadi.
RANGLAR = {"qizil": ("Qizil", "#e5484d"), "pushti": ("Pushti", "#f47ab4"), "zargaldoq": ("Zarg'aldoq", "#ff8a1f"),
           "sariq": ("Sariq", "#ffd23f"), "yashil": ("Yashil", "#30a46c"), "moviy": ("Moviy", "#5ac8fa"),
           "kok": ("Ko'k", "#2f6fe4"), "binafsha": ("Binafsha", "#8e4ec6"), "jigarrang": ("Jigarrang", "#9a6b45"),
           "bej": ("Bej", "#e8d5b5"), "oq": ("Oq", "#ffffff"), "kulrang": ("Kulrang", "#8e8e93"),
           "qora": ("Qora", "#1c1c1e"), "oltin": ("Oltin", "#d4a537"), "rangbarang": ("Rang-barang", "")}
MATERIALLAR = {"yogoch": "Yog'och", "plastmassa": "Plastmassa", "metall": "Metall", "mato": "Mato",
               "karton": "Qog'oz va karton", "silikon": "Silikon va rezina", "magnit": "Magnitli"}
YOSHLAR = (0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 14)

SCHEMA = """
CREATE TABLE IF NOT EXISTS bolimlar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id INTEGER REFERENCES bolimlar(id),
    nom TEXT NOT NULL,
    nom_ru TEXT NOT NULL DEFAULT '',
    nom_en TEXT NOT NULL DEFAULT '',
    nom_kr TEXT NOT NULL DEFAULT '',
    rasm_pid INTEGER,               -- doira rasmi uchun mahsulot (NULL = avtomatik tanlanadi)
    tartib INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS bolimlar_parent ON bolimlar(parent_id, tartib);
"""
PRODUCT_COLS = (("bolim_id", "INTEGER"),                       # eng aniq bo'lim
                ("rang", "TEXT NOT NULL DEFAULT ''"),          # "qizil,sariq" (RANGLAR kalitlari)
                ("yosh", "INTEGER"),                           # necha yoshdan (NULL = noma'lum)
                ("material", "TEXT NOT NULL DEFAULT ''"),      # MATERIALLAR kaliti
                ("tasnif_at", "REAL"))                         # AI oxirgi marta ajratgan vaqt


class BolimError(ValueError):
    pass


def kalit(s: str) -> str:
    return re.sub(r"[^a-zа-яё0-9]", "", str(s or "").lower().replace("ʻ", "").replace("'", ""))


def rang_list(raw) -> list[str]:
    items = raw if isinstance(raw, list) else str(raw or "").split(",")
    out = []
    for x in items:
        k = kalit(x)
        k = {"kuk": "kok", "havorang": "moviy", "korangli": "rangbarang", "koprangli": "rangbarang"}.get(k, k)
        if k in RANGLAR and k not in out:
            out.append(k)
    return out[:5]


def material_key(raw) -> str:
    k = kalit(raw)
    if k in MATERIALLAR:
        return k
    for key, nom in MATERIALLAR.items():
        if k and (k == kalit(nom) or kalit(nom).startswith(k)):
            return key
    return ""


def yosh_val(raw) -> int | None:
    m = re.search(r"\d{1,2}", str(raw if raw is not None else ""))
    if not m:
        return None
    n = int(m.group())
    return n if 0 <= n <= 18 else None


def migrate(db: sqlite3.Connection) -> None:
    db.executescript(SCHEMA)
    cols = [r[1] for r in db.execute("PRAGMA table_info(products)")]
    for col, ddl in PRODUCT_COLS:
        if col not in cols:
            db.execute(f"ALTER TABLE products ADD COLUMN {col} {ddl}")
    if not db.execute("SELECT 1 FROM bolimlar LIMIT 1").fetchone():
        _seed(db, None, DARAXT)
    # Bo'limi yo'q mahsulotlar eski bo'lim nomi bo'yicha ildiz bo'limga qo'yiladi
    rows = db.execute("SELECT id, kategoriya FROM products WHERE bolim_id IS NULL").fetchall()
    for pid, kat in rows:
        default_bolim(db, pid, kat)
    if rows:
        _sync_kategoriya(db, [r[0] for r in rows])
    db.commit()


def default_bolim(db: sqlite3.Connection, pid: int, kategoriya: str) -> None:
    """Bo'limi yo'q mahsulot: eski/ildiz bo'lim nomi bo'yicha ildizga, tanilmasa "Boshqa"ga (kategoriya o'zgarmaydi)."""
    roots = {kalit(n): i for i, n in db.execute("SELECT id, nom FROM bolimlar WHERE parent_id IS NULL AND active=1")}
    kat = kategoriya or ""
    bid = roots.get(kalit(ESKI.get(kat, kat))) or roots.get(kalit("Boshqa"))
    if bid:
        db.execute("UPDATE products SET bolim_id=? WHERE id=? AND bolim_id IS NULL", (bid, pid))


def _seed(db: sqlite3.Connection, parent: int | None, items) -> None:
    for i, (nom, ru, en, kr, kids) in enumerate(items):
        cur = db.execute("INSERT INTO bolimlar(parent_id, nom, nom_ru, nom_en, nom_kr, tartib) VALUES (?,?,?,?,?,?)",
                         (parent, nom, ru, en, kr, i))
        _seed(db, cur.lastrowid, kids)


def _sync_kategoriya(db: sqlite3.Connection, pids) -> None:
    """products.kategoriya = mahsulot bo'limining ildizi (eng yuqori bo'lim) nomi. Kassada qo'lda yozilgan
    boshqa toifa nomi (ildiz yoki eski bo'lim nomi emas) o'zgartirilmaydi."""
    tree = {i: (p, n) for i, p, n in db.execute("SELECT id, parent_id, nom FROM bolimlar")}
    known = {kalit(n) for _, n in tree.values()} | {kalit(k) for k in ESKI} | {""}

    def root(bid):
        seen = 0
        while bid in tree and tree[bid][0] is not None and seen < 20:
            bid, seen = tree[bid][0], seen + 1
        return tree[bid][1] if bid in tree else ""
    for pid in set(pids):
        row = db.execute("SELECT bolim_id, kategoriya FROM products WHERE id=?", (pid,)).fetchone()
        if not row or row[0] is None or kalit(row[1]) not in known:
            continue
        r = root(row[0])
        if r and r != row[1]:
            db.execute("UPDATE products SET kategoriya=?, updated_at=? WHERE id=?", (r, time.time(), pid))


class Bolimlar:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        migrate(db)

    # ---------- O'qish ----------
    def rows(self) -> list[dict]:
        cur = self.db.execute("SELECT id, parent_id, nom, nom_ru, nom_en, nom_kr, rasm_pid, tartib FROM bolimlar "
                              "WHERE active=1 ORDER BY tartib, id")
        return [dict(id=r[0], parent=r[1], nom=r[2], ru=r[3], en=r[4], kr=r[5], rasm=r[6], tartib=r[7]) for r in cur]

    def get(self, bid) -> dict | None:
        return next((b for b in self.rows() if b["id"] == bid), None)

    def children(self, bid: int | None) -> list[dict]:
        return [b for b in self.rows() if b["parent"] == bid]

    def path(self, bid: int | None) -> list[dict]:
        by = {b["id"]: b for b in self.rows()}
        out = []
        while bid in by and len(out) < 20:
            out.insert(0, by[bid])
            bid = by[bid]["parent"]
        return out

    def path_text(self, bid: int | None) -> str:
        return " › ".join(b["nom"] for b in self.path(bid))

    def subtree(self, bid: int) -> set[int]:
        rows, out, todo = self.rows(), {bid}, [bid]
        while todo:
            cur = todo.pop()
            for b in rows:
                if b["parent"] == cur and b["id"] not in out:
                    out.add(b["id"])
                    todo.append(b["id"])
        return out

    def root_names(self) -> list[str]:
        return [b["nom"] for b in self.children(None)]

    def by_name(self, name: str) -> dict | None:
        k = kalit(name)
        return next((b for b in self.rows() if kalit(b["nom"]) == k), None)

    def prompt_text(self) -> str:
        """AI uchun: har bo'lim bitta qatorda, to'liq yo'li bilan."""
        return "\n".join(f"{b['id']}: {self.path_text(b['id'])}" for b in self.rows())

    def counts(self) -> dict[int, int]:
        """Har bo'limda (ichidagilari bilan) nechta faol mahsulot."""
        direct = dict(self.db.execute("SELECT bolim_id, COUNT(*) FROM products WHERE active=1 AND bolim_id IS NOT NULL "
                                      "GROUP BY bolim_id").fetchall())
        rows = self.rows()
        out = {}
        for b in rows:
            out[b["id"]] = sum(direct.get(i, 0) for i in self.subtree(b["id"]))
        return out

    def public(self, products: list[dict]) -> list[dict]:
        """Ilova uchun: mahsuloti bor bo'limlar, doira rasmi (mahsulot id) va soni bilan."""
        rows = self.rows()
        by_b: dict[int, list[dict]] = {}
        for p in products:
            if p.get("b") is not None:
                by_b.setdefault(p["b"], []).append(p)
        pids = {p["id"] for p in products}
        out = []
        for b in rows:
            sub = self.subtree(b["id"])
            items = [p for i in sub for p in by_b.get(i, [])]
            if not items:
                continue
            img = b["rasm"] if b["rasm"] in pids else self._auto_cover(items, b["id"], by_b)
            out.append({"id": b["id"], "p": b["parent"], "nom": b["nom"], "ru": b["ru"], "en": b["en"], "kr": b["kr"],
                        "n": len(items), "img": img})
        return out

    @staticmethod
    def _auto_cover(items: list[dict], bid: int, by_b: dict) -> int:
        """Doira rasmi: avval shu bo'limning o'zidagi, omborda bori, keyin katalog raqami kichigi."""
        own = set(p["id"] for p in by_b.get(bid, []))
        best = min(items, key=lambda p: (p["id"] not in own, p.get("q") == 0, p.get("raqam") in ("", None),
                                         int(p["raqam"]) if str(p.get("raqam") or "").isdigit() else 10**6, p["id"]))
        return best["id"]

    # ---------- Tahrirlash (admin panel) ----------
    def _check_name(self, nom: str) -> str:
        nom = re.sub(r"\s+", " ", str(nom or "")).strip()[:60]
        if not nom:
            raise BolimError("Bo'lim nomini yozing")
        return nom

    def add(self, parent: int | None, nom: str, ru: str = "", en: str = "", kr: str = "") -> int:
        nom = self._check_name(nom)
        if parent is not None and not self.get(parent):
            raise BolimError("Ota bo'lim topilmadi")
        if parent is not None and len(self.path(parent)) >= 4:
            raise BolimError("Bo'limlar 4 darajadan chuqur bo'lmasin")
        if any(kalit(b["nom"]) == kalit(nom) for b in self.children(parent)):
            raise BolimError("Bu yerda shu nomli bo'lim bor")
        last = self.db.execute("SELECT COALESCE(MAX(tartib), -1) FROM bolimlar WHERE parent_id IS ?", (parent,)).fetchone()[0]
        cur = self.db.execute("INSERT INTO bolimlar(parent_id, nom, nom_ru, nom_en, nom_kr, tartib) VALUES (?,?,?,?,?,?)",
                              (parent, nom, ru.strip()[:60], en.strip()[:60], kr.strip()[:60], last + 1))
        self.db.commit()
        return cur.lastrowid

    def update(self, bid: int, nom: str, ru: str = "", en: str = "", kr: str = "", rasm: int | None = None) -> None:
        b = self.get(bid)
        if not b:
            raise BolimError("Bo'lim topilmadi")
        nom = self._check_name(nom)
        if any(kalit(x["nom"]) == kalit(nom) and x["id"] != bid for x in self.children(b["parent"])):
            raise BolimError("Bu yerda shu nomli bo'lim bor")
        self.db.execute("UPDATE bolimlar SET nom=?, nom_ru=?, nom_en=?, nom_kr=?, rasm_pid=? WHERE id=?",
                        (nom, ru.strip()[:60], en.strip()[:60], kr.strip()[:60], rasm, bid))
        if b["parent"] is None and nom != b["nom"]:   # ildiz nomi o'zgardi: mahsulotlar kategoriyasi ham
            self.db.execute("UPDATE products SET kategoriya=?, updated_at=? WHERE kategoriya=?", (nom, time.time(), b["nom"]))
        self.db.commit()

    def move(self, bid: int, delta: int) -> None:
        b = self.get(bid)
        if not b:
            raise BolimError("Bo'lim topilmadi")
        sib = self.children(b["parent"])
        i = next(k for k, x in enumerate(sib) if x["id"] == bid)
        j = max(0, min(len(sib) - 1, i + (1 if delta > 0 else -1)))
        sib.insert(j, sib.pop(i))
        for k, x in enumerate(sib):
            self.db.execute("UPDATE bolimlar SET tartib=? WHERE id=?", (k, x["id"]))
        self.db.commit()

    def delete(self, bid: int) -> int:
        """Bo'limni o'chiradi: mahsulotlari ota bo'limga o'tadi (ildiz bo'lsa "Boshqa"ga). Ichida bo'lim bo'lsa - yo'q."""
        b = self.get(bid)
        if not b:
            raise BolimError("Bo'lim topilmadi")
        if self.children(bid):
            raise BolimError("Avval ichidagi bo'limlarni o'chiring yoki ko'chiring")
        target = b["parent"]
        if target is None:
            other = self.by_name("Boshqa")
            if not other or other["id"] == bid:
                raise BolimError("\"Boshqa\" bo'limini o'chirib bo'lmaydi")
            target = other["id"]
        moved = [r[0] for r in self.db.execute("SELECT id FROM products WHERE bolim_id=?", (bid,))]
        self.db.execute("UPDATE products SET bolim_id=?, updated_at=? WHERE bolim_id=?", (target, time.time(), bid))
        self.db.execute("UPDATE bolimlar SET active=0 WHERE id=?", (bid,))
        _sync_kategoriya(self.db, moved)
        self.db.commit()
        return len(moved)

    # ---------- Mahsulot ----------
    def set_product(self, pid: int, *, bolim: int | None = ..., rang=..., yosh=..., material=...,
                    ai: bool = False) -> None:
        sets, vals = [], []
        if bolim is not ...:
            if bolim is not None and not self.get(bolim):
                raise BolimError("Bo'lim topilmadi")
            sets.append("bolim_id=?")
            vals.append(bolim)
        if rang is not ...:
            sets.append("rang=?")
            vals.append(",".join(rang_list(rang)))
        if yosh is not ...:
            sets.append("yosh=?")
            vals.append(yosh_val(yosh))
        if material is not ...:
            sets.append("material=?")
            vals.append(material_key(material))
        if ai:
            sets.append("tasnif_at=?")
            vals.append(time.time())
        if not sets:
            return
        self.db.execute(f"UPDATE products SET {', '.join(sets)}, updated_at=? WHERE id=?", (*vals, time.time(), pid))
        if bolim is not ...:
            _sync_kategoriya(self.db, [pid])
        self.db.commit()

    def set_root_by_name(self, pid: int, kategoriya: str) -> None:
        """Eski yo'l (/kategoriya buyrug'i): mahsulot hozir shu ildiz ichida bo'lmasa, ildizning o'ziga o'tadi."""
        root = next((b for b in self.children(None) if kalit(b["nom"]) == kalit(ESKI.get(kategoriya, kategoriya))), None)
        if not root:
            return
        cur = self.db.execute("SELECT bolim_id FROM products WHERE id=?", (pid,)).fetchone()
        if cur and cur[0] in self.subtree(root["id"]):
            return
        self.set_product(pid, bolim=root["id"])


# ---------- AI: rasmga qarab bo'lim, rang, yosh, material ----------
def tasnif_prompt(name: str, bolimlar_text: str, tavsif_kerak: bool) -> str:
    rang = ", ".join(RANGLAR)
    mat = ", ".join(MATERIALLAR)
    return (f"Bu bolalar do'konidagi mahsulot rasmi. Nomi: \"{name}\".\n"
            "Faqat bitta JSON obyekt qaytaring (boshqa matnsiz):\n"
            '{"tavsif": "...", "bolim": 12, "rang": ["qizil"], "yosh": 3, "material": "yogoch"}\n'
            + ("- tavsif: mahsulotning o'zini (fon, stol, qo'l emas) o'zbek tilida (lotin) 1-2 gapda: nima ekanligi, "
               "materiali, ranglari, qahramonlari, qadoqdagi yozuvlar. Narx yozmang.\n" if tavsif_kerak else
               '- tavsif: "" (kerak emas)\n')
            + "- bolim: quyidagi ro'yxatdan mahsulotga eng aniq mos (iloji boricha eng chuqur) bo'limning raqami.\n"
            f"- rang: mahsulotning o'zidagi asosiy ranglar, ko'pi bilan 4 ta, faqat shulardan: {rang}. "
            "Ko'p rangli bo'lsa \"rangbarang\" ham qo'shing.\n"
            "- yosh: qadoqda yozilgan necha yoshdan (masalan 3+ -> 3). Yozilmagan bo'lsa null.\n"
            f"- material: asosiy materiali, faqat shulardan biri: {mat}.\n"
            "Rasmdan aniqlab bo'lmagan maydonga null yozing, taxmin qilmang.\n\nBo'limlar:\n" + bolimlar_text)


def parse_tasnif(text: str, valid_ids: set[int]) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group())
    except ValueError:
        return {}
    out = {}
    tav = d.get("tavsif")
    if isinstance(tav, str) and tav.strip():
        out["tavsif"] = tav.strip(" *")[:1000]
    try:
        b = int(d.get("bolim"))
        if b in valid_ids:
            out["bolim"] = b
    except (TypeError, ValueError):
        pass
    out["rang"] = rang_list(d.get("rang") or [])
    out["yosh"] = yosh_val(d.get("yosh")) if d.get("yosh") is not None else None
    out["material"] = material_key(d.get("material") or "")
    return out


async def tasnifla(agent, catalog, pid: int, data: bytes, *, tavsif: bool = True, majbur: bool = False) -> dict:
    """AI rasmga qarab mahsulotni ajratadi va bazaga yozadi. majbur=False: admin qo'lda tanlagan bo'limga
    tegmaydi (bo'limi ildiz bo'lsa yoki yo'q bo'lsa yozadi). Topilmagan maydonlar bo'sh qoladi."""
    p = catalog.get(pid)
    if not p or not data:
        return {}
    bol = catalog.bolimlar
    prompt = tasnif_prompt(p.name, bol.prompt_text(), tavsif and not p.tavsif)
    try:
        text = await agent.ask_vision(data, prompt, "image/jpeg")
    except Exception:
        log.exception("Mahsulotni ajratib bo'lmadi #%s", pid)
        return {}
    r = parse_tasnif(text, {b["id"] for b in bol.rows()})
    if not r:
        log.warning("AI javobi tushunilmadi #%s: %s", pid, (text or "")[:200])
        return {}
    if r.get("tavsif") and not p.tavsif:
        catalog.set_tavsif(pid, r["tavsif"])
    cur = bol.get(p.bolim_id) if p.bolim_id else None
    kw = {"rang": r["rang"], "yosh": r["yosh"], "material": r["material"]}
    if "bolim" in r and (majbur or cur is None or cur["parent"] is None):
        kw["bolim"] = r["bolim"]
    bol.set_product(pid, ai=True, **kw)
    r["yol"] = bol.path_text(kw.get("bolim", p.bolim_id))
    return r
