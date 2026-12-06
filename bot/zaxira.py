"""Agent ma'lumotlari zaxirasi: katalog va suhbatlar bazasi (agent.db) + katalog rasmlari.

  python -m bot.zaxira            # har 24 soatda zaxira (docker compose'dagi backup xizmati)
  python -m bot.zaxira bir         # bitta zaxira hozir
  python -m bot.zaxira tiklash agent-20261202-1200.tar.gz   # zaxiradan tiklash (bot to'xtatilgan bo'lsin!)
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

DATA = Path(os.environ.get("DB_PATH", "/data/agent.db")).parent
BACKUPS = Path(os.environ.get("BACKUP_DIR", "/backups"))
KEEP_DAYS = 14


def make_backup() -> Path:
    BACKUPS.mkdir(parents=True, exist_ok=True)
    name = f"agent-{datetime.now():%Y%m%d-%H%M}.tar.gz"
    out, tmp = BACKUPS / name, BACKUPS / (name + ".tmp")
    with tempfile.TemporaryDirectory() as td:
        db_copy = Path(td) / "agent.db"
        src = sqlite3.connect(DATA / "agent.db")
        dst = sqlite3.connect(db_copy)
        src.backup(dst)          # bot ishlab turganda ham xavfsiz nusxa
        dst.close()
        src.close()
        with tarfile.open(tmp, "w:gz") as tar:
            tar.add(db_copy, arcname="agent.db")
            if (DATA / "katalog").is_dir():
                tar.add(DATA / "katalog", arcname="katalog")
    tmp.replace(out)
    cutoff = time.time() - KEEP_DAYS * 86400
    for old in BACKUPS.glob("agent-*.tar.gz"):
        if old.stat().st_mtime < cutoff:
            old.unlink()
    return out


def restore(name: str) -> None:
    src = BACKUPS / Path(name).name
    with tarfile.open(src, "r:gz") as tar:
        tar.extractall(DATA, filter="data")
    print(f"Tiklandi: {src.name} -> {DATA}")


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["tiklash"] and len(args) == 2:
        restore(args[1])
        return
    while True:
        try:
            print(f"zaxira OK: {make_backup()}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"zaxira XATO: {e}", flush=True)
        if args[:1] == ["bir"]:
            return
        time.sleep(86400)


if __name__ == "__main__":
    main()
