#!/usr/bin/env python3
"""Uji resume_gate_parked (hat-exec): approver→kartu land kembali ke acc.

Kasus yang dijaga:
  1. needs_operator + event terakhir 'gate' + NOL gate pending  → acc
  2. needs_operator + event terakhir 'gate' + MASIH gate pending → tetap parkir
  3. needs_operator + event terakhir 'park' (captcha/OTP manual) → tetap parkir
  4. needs_operator tanpa link → tetap parkir (domain tak bisa dicocokkan)
  5. kartu acc/done tidak disentuh

DB dan state semuanya di tmpdir — produksi tidak disentuh.
Exit 0 = semua lolos.
"""
import importlib.util
import json
import sqlite3
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EXEC = REPO / "scripts" / "hat-exec.py"

spec = importlib.util.spec_from_file_location("hatexec", EXEC)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

tmp = Path(tempfile.mkdtemp(prefix="resume-gate-"))
tracker_db = tmp / "airdrop.db"
aa_db = tmp / "state.sqlite3"

t = sqlite3.connect(tracker_db)
t.executescript("""
CREATE TABLE opportunities (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, links_json TEXT,
                            status TEXT, updated_at TEXT);
CREATE TABLE exec_events (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, kind TEXT, card TEXT, detail TEXT);
""")
rows = [
    # (name, links, status, last_event)
    ("GATE-CLEAR", '["https://herd.quest/?ref=x"]', "needs_operator", "gate"),
    ("GATE-PENDING", '["https://pending.quest/"]', "needs_operator", "gate"),
    ("MANUAL-PARK", '["https://manual.quest/"]', "needs_operator", "park"),
    ("NOLINK", "[]", "needs_operator", "gate"),
    ("SUDAH-ACC", '["https://herd.quest/"]', "acc", "gate"),
]
for name, links, status, kind in rows:
    t.execute("INSERT INTO opportunities(name, links_json, status, updated_at) VALUES(?,?,?,datetime('now'))",
              (name, links, status))
    t.execute("INSERT INTO exec_events(at, kind, card, detail) VALUES(datetime('now'), ?, ?, 'x')", (kind, name))
t.commit()
t.close()

a = sqlite3.connect(aa_db)
a.executescript("""
CREATE TABLE gates (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, summary TEXT, payload TEXT,
                    payload_hash TEXT, code_hash TEXT, status TEXT, created_at TEXT, decided_at TEXT);
""")
a.execute("INSERT INTO gates(kind, status, payload) VALUES('connect','pending',?)",
          (json.dumps({"origin": "pending.quest"}),))
a.commit()
a.close()

conn = sqlite3.connect(tracker_db)
resumed = mod.resume_gate_parked(conn, str(aa_db))
conn.commit()
got = dict((r[0], r[1]) for r in conn.execute("SELECT name, status FROM opportunities"))
conn.close()

from datetime import datetime, timedelta, timezone

now = datetime.now(timezone.utc)
fresh = now.isoformat()
stale = (now - timedelta(hours=3)).isoformat()

checks = [
    ("streak segar → masih parkir", mod.streak_expired(fresh) is False),
    ("streak 3 jam → kedaluwarsa", mod.streak_expired(stale) is True),
    ("streak timestamp rusak → lanjut", mod.streak_expired("bukan-iso") is True),
    ("gate bersih → acc", got["GATE-CLEAR"] == "acc"),
    ("gate pending → tetap", got["GATE-PENDING"] == "needs_operator"),
    ("parkir manual → tetap", got["MANUAL-PARK"] == "needs_operator"),
    ("tanpa link → tetap", got["NOLINK"] == "needs_operator"),
    ("acc tak disentuh", got["SUDAH-ACC"] == "acc"),
    ("daftar resume = 1 kartu", resumed == ["GATE-CLEAR"]),
]
fails = [n for n, ok in checks if not ok]
for n, ok in checks:
    print(("PASS " if ok else "FAIL ") + n)
print(f"\n{len(checks) - len(fails)}/{len(checks)} lolos")
raise SystemExit(1 if fails else 0)
