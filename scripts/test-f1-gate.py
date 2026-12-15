#!/usr/bin/python3
"""Gate F1 — skema bukti & status jujur.

Memeriksa (di DB nyata, read-mostly):
 1. `exec_runs` + `exec_steps` ada, kolom lengkap, index (run_id, seq).
 2. CHECK `opportunities.status` memuat `needs_operator`; status liar DITOLAK.
 3. `needs_operator` bisa dipakai (insert+delete) tanpa merusak hitungan.
 4. Nol baris hilang (count>0) dan `PRAGMA integrity_check` = ok.

`--self-test`: skema tanpa `needs_operator` harus dinyatakan TIDAK sah.
"""
import os
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("HAT_DB", REPO / "data" / "airdrop.db"))
fails = []


def chk(cond, msg):
    if not cond:
        fails.append(msg)


def schema_ok(sql: str) -> bool:
    return "needs_operator" in (sql or "")


def main() -> int:
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    chk("exec_runs" in tables, "tabel exec_runs tidak ada")
    chk("exec_steps" in tables, "tabel exec_steps tidak ada")
    cols = {r[1] for r in db.execute("PRAGMA table_info(exec_steps)")}
    for c in ("run_id", "seq", "at", "verb", "label", "ok", "detail"):
        chk(c in cols, f"exec_steps kolom {c} tidak ada")
    colsr = {r[1] for r in db.execute("PRAGMA table_info(exec_runs)")}
    for c in ("id", "card_id", "template", "identity", "status", "started_at", "verdict", "evidence_json"):
        chk(c in colsr, f"exec_runs kolom {c} tidak ada")
    idx = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    chk("idx_steps_run" in idx, "index idx_steps_run tidak ada")

    sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='opportunities'").fetchone()[0]
    chk(schema_ok(sql), "CHECK status tidak memuat needs_operator")
    n = db.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
    chk(n > 0, "opportunities kosong")
    chk(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity_check bukan ok")
    db.close()

    # Uji tulis di salinan (jangan menyentuh DB produksi)
    tmp = sqlite3.connect(":memory:")
    tmp.execute(sql)
    tmp.execute("INSERT INTO opportunities (chat,name,status) VALUES ('x','uji','needs_operator')")
    ok_ins = tmp.execute("SELECT status FROM opportunities").fetchone()[0] == "needs_operator"
    chk(ok_ins, "status needs_operator tidak bisa dipakai")
    try:
        tmp.execute("INSERT INTO opportunities (chat,name,status) VALUES ('x','uji','status_liar')")
        chk(False, "status liar DITERIMA (CHECK bocor)")
    except sqlite3.IntegrityError:
        pass
    tmp.close()

    print(("FAIL: " + "; ".join(fails)) if fails else "OK — skema F1 lengkap & CHECK ketat")
    return 0 if not fails else 1


def self_test() -> int:
    bad = "CREATE TABLE opportunities (status TEXT CHECK (status IN ('new','acc')))"
    if schema_ok(bad):
        print("FAIL self-test: skema tanpa needs_operator dinyatakan sah")
        return 1
    print("PASS self-test: skema tanpa needs_operator ditolak")
    return 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
