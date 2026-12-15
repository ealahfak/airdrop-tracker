#!/usr/bin/env python3
"""Gate B1: toggle manual harus sinkron task_logs (auto=0), dan TIDAK menghapus log auto=1."""
from __future__ import annotations
import hashlib, json, re, sqlite3, sys, urllib.request
from pathlib import Path

ROOT = Path(".")
BASE = "http://127.0.0.1:3112"
DB = ROOT / "data/airdrop.db"

def cookie() -> str:
    env = Path("./.env.local")
    pin = [re.match(r"\s*APP_PIN\s*=\s*(.+)", l).group(1).strip().strip("\"'") for l in env.open() if re.match(r"\s*APP_PIN\s*=", l)][0]
    epoch = (ROOT / "data/auth-epoch").read_text().strip()
    return hashlib.sha256(f"at:{pin}:{epoch}".encode()).hexdigest()[:32]

TOK = cookie()

def api(path: str, method="GET", body=None) -> dict:
    req = urllib.request.Request(BASE + path, method=method)
    req.add_header("Cookie", f"at_auth={TOK}")
    if body is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(body).encode()
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read().decode()[:200]}
    except Exception as e:
        return {"error": str(e)}

db = sqlite3.connect(DB)
import datetime
# hari yang dipakai toggle = todayWIB() (UTC+7), bukan UTC server
today = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=7)).strftime("%Y-%m-%d")
# cari task manual pertama yang tidak punya log auto hari ini
row = db.execute("""
  SELECT t.id, t.title, t.freq, t.last_done_date
  FROM tasks t WHERE (t.kind IS NULL OR t.kind='manual')
  AND NOT EXISTS (SELECT 1 FROM task_logs tl WHERE tl.task_id=t.id AND tl.day=? AND tl.auto=1)
  LIMIT 1
""", (today,)).fetchone()
if not row:
    row = db.execute("""
      SELECT t.id, t.title, t.freq, t.last_done_date FROM tasks t
      WHERE (t.kind IS NULL OR t.kind='manual') ORDER BY t.id LIMIT 1
    """).fetchone()
if not row:
    print("SKIP — nol task manual"); sys.exit(0)
tid, title, freq, last = row
print(f"task {tid}: {title} freq={freq} last_done={last}")
before = db.execute("SELECT COUNT(*) FROM task_logs WHERE task_id=? AND day=?", (tid, today)).fetchone()[0]

# centang
r1 = api("/api/tasks/toggle", "POST", {"id": tid})
mid = db.execute("SELECT COUNT(*), COALESCE(SUM(auto=0),0) FROM task_logs WHERE task_id=? AND day=?", (tid, today)).fetchone()
# batal
r2 = api("/api/tasks/toggle", "POST", {"id": tid})
after = db.execute("SELECT COUNT(*) FROM task_logs WHERE task_id=? AND day=?", (tid, today)).fetchone()[0]

db.close()
ok, bad = [], []
ok_c = r1.get("done_today") is True or (r1.get("error") is None)
chk = lambda n, c, d: (ok if c else bad).append(f"{n} {d}")
chk("centang.ok", r1.get("error") is None, str(r1)[:120])
chk("centang.insert", mid[0] == before + 1 and mid[1] == 1, f"log={mid} before={before}")
chk("batal.delete", after == before, f"after={after} before={before}")
print("== TOGGLE-GATE ==")
for b in bad: print(" ✗", b)
print(f"{len(ok)} lulus / {len(bad)} gagal")
sys.exit(1 if bad else 0)
