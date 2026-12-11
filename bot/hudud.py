"""O'zbekiston hududlari: viloyat -> tuman/shahar -> mahalla (web/hudud.json, setup/hudud_qur.py yig'adi).

Ilova ro'yxatni o'zi yuklab tanlatadi; server esa yuborilgan tanlovni shu ro'yxat bo'yicha tekshiradi.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path


class Hududlar:
    def __init__(self, path: Path):
        raw = path.read_bytes()
        self.gz = gzip.compress(raw, 9)          # ilovaga siqilgan holda beriladi (~85 KB)
        data = json.loads(raw)
        self._map: dict[str, dict[str, set[str]]] = {}
        for v in data["v"]:
            self._map[v["n"]] = {t["n"]: {m[0] for m in t["m"]} for t in v["t"]}

    def tekshir(self, viloyat: str, tuman: str, mahalla: str) -> bool:
        return mahalla in self._map.get(viloyat, {}).get(tuman, set())

    @staticmethod
    def matn(viloyat: str, tuman: str, mahalla: str) -> str:
        return f"{viloyat}, {tuman}, {mahalla} MFY"
