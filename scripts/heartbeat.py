#!/usr/bin/python3
"""Heartbeat hermes-airdrop-tracker — alarm-first (K3).
Sehat  -> exit 0, output kosong (cron silent, tidak dikirim).
Anomali-> exit 1, baris ALARM dicetak -> cron deliver telegram.
--test -> paksa alarm uji (bukti jalur delivery).
"""
import subprocess, sqlite3, sys, shutil, urllib.request
from datetime import datetime, timezone, timedelta

PROJECT = "."
DB = f"{PROJECT}/data/airdrop.db"
UNIT = "hermes-airdrop-tracker"
alarms = []

def now_utc(): return datetime.now(timezone.utc)

def check_service():
    r = subprocess.run(["systemctl", "--user", "is-active", UNIT], capture_output=True, text=True)
    if r.stdout.strip() != "active":
        alarms.append(f"🚨 service {UNIT} = {r.stdout.strip() or '??'} (harus active)")

def check_health():
    try:
        code = urllib.request.urlopen("http://127.0.0.1:3112/api/health", timeout=10).status
        if code != 200:
            alarms.append(f"🚨 /api/health = {code} (harus 200)")
    except Exception as e:
        alarms.append(f"🚨 /api/health tak terjangkau: {type(e).__name__}")

def check_db():
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            alarms.append("🚨 DB integrity_check != ok")
        c.close()
    except Exception as e:
        alarms.append(f"🚨 DB tak bisa dibaca: {type(e).__name__}")

def check_jobs():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    for key, max_h in (("job_ok:retensi", 26), ("job_ok:poll", 1)):
        v = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if v is None:
            alarms.append(f"🚨 job {key} BELUM PERNAH jalan")
            continue
        last = datetime.fromisoformat(v[0].replace("Z", "+00:00"))
        age_h = (now_utc() - last).total_seconds() / 3600
        if age_h > max_h:
            alarms.append(f"🚨 job {key} beku {age_h:.0f} jam (harus <{max_h}h)")
    c.close()

def check_disk():
    du = shutil.disk_usage("/")
    pct = round(du.used / du.total * 100, 1)
    if pct > 85:
        alarms.append(f"🚨 disk root {pct}% terpakai")

if "--test" in sys.argv:
    alarms.append("🔔 ALARM UJI — jalur heartbeat→Telegram TERBUKTI. Abaikan.")
else:
    for f in (check_service, check_health, check_db, check_jobs, check_disk):
        f()

if alarms:
    print("\n".join(alarms))
    print(f"— heartbeat {now_utc().strftime('%Y-%m-%d %H:%MZ')}")
    sys.exit(1)
# sehat: sunyi
