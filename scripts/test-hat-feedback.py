#!/usr/bin/python3
"""Uji feedback runtime (`tpl_feedback:<id>`) di hat-exec — DB sementara, nol browser.

Feedback ditulis saat run gagal (preflight/verify/exit 2-3) dan dibersihkan saat
sukses. Builder memakainya sebagai konteks rewrite (item 4, 7 Des).
"""
import importlib.util
import json
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXEC = ROOT / "scripts" / "hat-exec.py"


def load_module():
    spec = importlib.util.spec_from_file_location("hx", EXEC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    hx = load_module()
    tmp = tempfile.mkdtemp(prefix="hat-feedback-")
    db = sqlite3.connect(Path(tmp) / "t.db")
    db.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
    db.commit()

    ok = True

    hx.feedback_write(db, "tpl-x", {"kind": "verify", "state": "unverified", "reason": "js unknown"})
    row = db.execute("SELECT value FROM settings WHERE key='tpl_feedback:tpl-x'").fetchone()
    payload = json.loads(row[0]) if row else {}
    good = payload.get("kind") == "verify" and "at" in payload
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} feedback_write menyimpan alasan + timestamp → {payload.get('kind')}")

    hx.feedback_write(db, "tpl-x", {"kind": "preflight"})
    payload = json.loads(db.execute("SELECT value FROM settings WHERE key='tpl_feedback:tpl-x'").fetchone()[0])
    good = payload.get("kind") == "preflight"
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} feedback_write menimpa (INSERT OR REPLACE) → {payload.get('kind')}")

    hx.feedback_clear(db, "tpl-x")
    row = db.execute("SELECT value FROM settings WHERE key='tpl_feedback:tpl-x'").fetchone()
    good = row is None
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} feedback_clear menghapus baris → {row is None}")

    # Retensi: >14 hari dibuang, segar dipertahankan, JSON rusak dibuang, gate 24 jam.
    now = datetime.now(timezone.utc)
    db.execute("INSERT OR REPLACE INTO settings VALUES('tpl_feedback:old',?)",
               (json.dumps({"at": (now - timedelta(days=20)).isoformat()}),))
    db.execute("INSERT OR REPLACE INTO settings VALUES('tpl_feedback:fresh',?)",
               (json.dumps({"at": (now - timedelta(days=1)).isoformat()}),))
    db.execute("INSERT OR REPLACE INTO settings VALUES('tpl_feedback:bad','{oops')")
    db.commit()
    n = hx.feedback_prune(db)

    def get(k):
        r = db.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
        return r[0] if r else None

    old_gone = get("tpl_feedback:old") is None
    fresh_kept = get("tpl_feedback:fresh") is not None
    bad_gone = get("tpl_feedback:bad") is None
    again = hx.feedback_prune(db)  # gate 24 jam → 0
    good = n == 2 and old_gone and fresh_kept and bad_gone and again == 0
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} retensi 14 hari → hapus={n} old={old_gone} fresh={fresh_kept} bad={bad_gone} gate24h={again}")

    print("HASIL:", "LOLOS (4 kasus)" if ok else "GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
