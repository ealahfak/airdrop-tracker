#!/usr/bin/env python3
"""Migrasi Garapan v1.1: kolom mode/phase + backfill bucket (idempoten)."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data/airdrop.db"


def main() -> int:
    db = sqlite3.connect(DB)
    cols = {r[1] for r in db.execute("pragma table_info(projects)")}
    if "mode" not in cols:
        db.execute("alter table projects add column mode text")
    if "phase" not in cols:
        db.execute("alter table projects add column phase text")

    # Harian = task cron/daily/weekly (definisi yang sama dengan close_project_if_one_shot)
    db.execute("""
        update projects set mode='daily'
        where status='active' and mode is null
          and exists(select 1 from tasks t where t.project_id=projects.id
                     and (t.kind='cron' or t.freq in ('daily','weekly')))""")
    # x1-quest: 0 task tapi quest harian (keputusan operator) → daily
    db.execute("update projects set mode='daily' where id=15 and mode is null")
    # tzer0: bertahap, fase 0 selesai menunggu fase 1
    db.execute("""update projects set mode='staged', phase='Fase 0 selesai · menunggu Fase 1'
                  where id=12""")
    # sisanya active tanpa task berulang = sekali
    db.execute("update projects set mode='once' where status='active' and mode is null")
    db.commit()

    for row in db.execute("select id,name,status,mode,phase from projects order by id"):
        print(row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
