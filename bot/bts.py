"""BTS Express topshirish punktlari (web/bts.json, setup/bts_qur.py yig'adi).

Mijoz ilovada xaritadan punkt tanlaydi; server punkt kodini tekshiradi va buyurtmaga manzil matnini yozadi.
"""
import gzip
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Punkt:
    kod: str
    nom: str
    viloyat: str
    tuman: str
    manzil: str
    moljal: str
    vaqt: str
    lat: float
    lng: float

    def matn(self) -> str:
        """Buyurtma va xodimlarga xabar uchun: BTS #0101 YAKKASAROY — Toshkent shahri, Bobur ko'chasi 22."""
        s = f"BTS #{self.kod} {self.nom} — {self.viloyat}, {self.manzil}"
        return s + (f" (mo'ljal: {self.moljal})" if self.moljal and self.moljal not in self.manzil else "")

    def public(self) -> dict:
        return {"kod": self.kod, "nom": self.nom, "viloyat": self.viloyat, "tuman": self.tuman,
                "manzil": self.manzil, "moljal": self.moljal, "vaqt": self.vaqt}


class BtsPunktlar:
    def __init__(self, path: Path):
        raw = path.read_bytes()
        data = json.loads(raw)
        self.gz = gzip.compress(raw, 9)          # ilovaga siqilgan holda beriladi
        self.olingan = data.get("olingan", "")
        self._by_kod: dict[str, Punkt] = {}
        for v in data["v"]:
            for kod, nom, tuman, manzil, moljal, vaqt, lat, lng in v["p"]:
                self._by_kod[kod] = Punkt(kod, nom, v["n"], tuman, manzil, moljal, vaqt, lat, lng)

    def __len__(self) -> int:
        return len(self._by_kod)

    def get(self, kod) -> Punkt | None:
        return self._by_kod.get(str(kod or "").strip())
