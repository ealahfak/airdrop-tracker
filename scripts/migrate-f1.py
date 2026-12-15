#!/usr/bin/python3
"""F1 — skema bukti & status jujur (idempotent).

- Tabel `exec_runs` + `exec_steps` (riwayat run + langkah, sumber UI live).
- `opportunities.status` CHECK ditambah `needs_operator` (rebuild tabel; nol kolom berubah).

Pakai: /usr/bin/python3 scripts/migrate-f1.py [--apply]
Default dry-run; `--apply` menulis + backup dulu. Jalankan saat service berhenti.
"""
import argparse
import os
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("HAT_DB", REPO / "data" / "airdrop.db"))
BACKUPS = REPO / "data" / "backups"

SCHEMA_RUNS = """
CREATE TABLE IF NOT EXISTS exec_runs (
  id TEXT PRIMARY KEY,
  card_id INTEGER,
  template TEXT,
  identity TEXT,
  status TEXT,
  started_at TEXT,
  ended_at TEXT,
  verdict TEXT,
  reason TEXT,
  evidence_json TEXT,
  steps INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS exec_steps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  at TEXT,
  verb TEXT,
  label TEXT,
  ok INTEGER,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_steps_run ON exec_steps(run_id, seq);
"""

OPPS_COLS = """  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tg_msg_id INTEGER, chat TEXT NOT NULL, name TEXT NOT NULL,
  tier TEXT CHECK (tier IN ('S','A','B','C')),
  links_json TEXT, body TEXT,
  status TEXT DEFAULT 'new' CHECK (status IN ('new','garap','done','skip','acc','dup','valid','needs_operator')),
  outcome TEXT, reward TEXT, created_at TEXT, updated_at TEXT,
  quest_type TEXT, proof_json TEXT, enrichment TEXT, llm_evaluated TEXT"""


def status_check(conn) -> str:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='opportunities'").fetchone()
    return row[0] if row else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    conn = sqlite3.connect(DB, timeout=15)
    conn.execute("PRAGMA busy_timeout=10000")
    sql = status_check(conn)
    has_op = "needs_operator" in sql
    has_runs = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exec_runs'").fetchone())
    print(f"opportunities punya needs_operator: {has_op} · exec_runs ada: {has_runs}")
    if has_op and has_runs:
        print("sudah termigrasi")
        conn.close()
        return 0
    if not a.apply:
        print("dry-run — tambah --apply (service harus berhenti)")
        conn.close()
        return 0

    BACKUPS.mkdir(parents=True, exist_ok=True)
    bak = BACKUPS / f"pre-f1-{time.strftime('%Y%m%d-%H%M%S')}.db"
    ro = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    d = sqlite3.connect(bak)
    with d:
        ro.backup(d)
    d.close(); ro.close()
    print("backup:", bak)

    before = conn.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
    dist = dict(conn.execute("SELECT status, COUNT(*) FROM opportunities GROUP BY status").fetchall())

    conn.executescript(SCHEMA_RUNS)
    if not has_op:
        # executescript meng-commit transaksi implisit lebih dulu; DDL + copy + rename
        # dijalankan sebagai satu skrip supaya tidak "transaction within transaction".
        conn.executescript(
            f"BEGIN;\n"
            f"CREATE TABLE opportunities_new ({OPPS_COLS});\n"
            "INSERT INTO opportunities_new SELECT * FROM opportunities;\n"
            "DROP TABLE opportunities;\n"
            "ALTER TABLE opportunities_new RENAME TO opportunities;\n"
            "COMMIT;"
        )

    after = conn.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
    dist2 = dict(conn.execute("SELECT status, COUNT(*) FROM opportunities GROUP BY status").fetchall())
    integ = conn.execute("PRAGMA integrity_check").fetchone()[0]
    cols = [r[1] for r in conn.execute("PRAGMA table_info(opportunities)")]
    print(f"kartu before={before} after={after} | integritas={integ} | kolom={len(cols)}")
    print("status before:", dist)
    print("status after :", dist2)
    # Jumlah kartu berubah karena screener jalan; yang penting tidak ada baris hilang/berubah.
    ok = before == after and integ == "ok" and dist == dist2 and "needs_operator" in status_check(conn)
    conn.close()
    print("VERDICT:", "LULUS" if ok else "GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
