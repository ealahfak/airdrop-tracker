"""Uji logika lock/skip di hat-missions.py — versi 2 (datetime nyata, bukan LIKE)."""
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

SKIP_TTL_HARI = 7
fails = []


def ck(label, cond):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        fails.append(label)


def locked_set(db):
    """SALINAN PERSIS logika di hat-missions.py — kalau skrip berubah, uji ini harus ikut."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=SKIP_TTL_HARI)
    locked = set()
    for k, v in db.execute("SELECT key, value FROM settings WHERE key LIKE 'missions_done:%'").fetchall():
        try:
            pid_l = int(k.replace("missions_done:", ""))
        except ValueError:
            continue
        try:
            info = json.loads(v or "{}")
        except Exception:
            info = {}
        if info.get("skipped") != "chatter kurang":
            locked.add(pid_l)
            continue
        at = info.get("at")
        try:
            at_dt = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        except Exception:
            continue
        if at_dt.tzinfo is None:
            at_dt = at_dt.replace(tzinfo=timezone.utc)
        if at_dt > cutoff:
            locked.add(pid_l)
    return locked


now = datetime.now(timezone.utc)
db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
cases = {
    1: {"skipped": "chatter kurang", "n": 0, "at": (now - timedelta(days=30)).isoformat()},  # lama
    2: {"skipped": "chatter kurang", "n": 0, "at": (now - timedelta(days=1)).isoformat()},   # baru
    3: {"n": 2, "at": "2026-11-27T05:20:20Z"},                                               # sukses
    4: {"skipped": "chatter kurang", "n": 0},                                                # tanpa at
    5: {"skipped": "chatter kurang", "n": 0, "at": (now - timedelta(days=6)).isoformat()},   # 6 hari
    6: {"skipped": "chatter kurang", "n": 0, "at": (now - timedelta(days=8)).isoformat()},   # 8 hari
    7: {"skipped": "chatter kurang", "n": 0, "at": "2026-11-23T00:00:00"},                   # naive, lama
}
for pid, info in cases.items():
    db.execute("INSERT INTO settings VALUES(?,?)", (f"missions_done:{pid}", json.dumps(info)))

locked = locked_set(db)
print(f"locked = {sorted(locked)}")

print("\n=== hasil ===")
ck("id=1 skip 30 hari -> LEPAS (dicoba lagi)", 1 not in locked)
ck("id=2 skip 1 hari -> TERKUNCI", 2 in locked)
ck("id=3 sukses -> TERKUNCI permanen", 3 in locked)
ck("id=4 skip tanpa `at` -> LEPAS (warisan)", 4 not in locked)
ck("id=5 skip 6 hari -> TERKUNCI (masih dalam TTL)", 5 in locked)
ck("id=6 skip 8 hari -> LEPAS (lewat TTL)", 6 not in locked)
ck("id=7 naive datetime lama -> LEPAS", 7 not in locked)

print("\n=== regresi bug lama ===")
ck("BUG LAMA (skip tanpa at terkunci selamanya) tidak kambuh", 4 not in locked)
ck("BUG PATCH-1 (LIKE string, skip 1 hari lolos) tidak kambuh", 2 in locked)

print()
if fails:
    print(f"!! {len(fails)} GAGAL: {fails}")
    sys.exit(1)
print("=== SEMUA PASS ===")
