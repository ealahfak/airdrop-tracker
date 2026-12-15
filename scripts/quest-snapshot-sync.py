#!/usr/bin/env python3
"""quest-snapshot-sync v2 — upsert snapshot quest rotasi ke tracker v2 DB.

GENERIK: project mana pun yang quest hariannya berubah (Asentum sekarang).
Baca JSON quest dari stdin (atau --file), upsert ke daily_quest_sets
(UNIQUE project_id+day — riwayat MENUMPUK, nol auto-delete).

Shape yang diterima (response /api/quests Asentum):
  {"day": "2026-11-26", "quests": [{"key": "daily:checkin", "done": true}, ...]}
Yang disimpan: day + quests_json (array VERBATIM — nol karang, nol map XP;
server nambah field = otomatis ikut).

Pakai (dipanggil asentum-quest-watch.sh):
  asentum_checkin.py quests --json | quest-snapshot-sync.py --project asentum

Write-back T1: kalau snapshot hari ini semua quest done=true → centang task
daily project itu di task_logs (auto=1, pola auto-done b9ce565).

Exit: 0 sukses (cetak 1 baris ringkas) · 1 gagal (alasan di stderr).
"""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

DB = "./data/airdrop.db"

c = sqlite3.connect(DB, timeout=10)
c.execute("PRAGMA busy_timeout = 10000")
c.row_factory = sqlite3.Row


def wib_day() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--file", dest="file_", help="baca JSON dari file, bukan stdin")
    ap.add_argument("--source", default="checkin", help="penanda sumber snapshot")
    a = ap.parse_args()

    raw = open(a.file_).read() if a.file_ else sys.stdin.read()
    if not raw.strip():
        print("nol input — skip", file=sys.stderr)
        return 1
    try:
        d = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"JSON rusak: {e}", file=sys.stderr)
        return 1
    quests = d.get("quests")
    if not isinstance(quests, list):
        print("shape nggak dikenal (nol array quests) — skip", file=sys.stderr)
        return 1

    # COLLATE NOCASE — wrapper nyebut "Asentum", DB simpan "asentum"
    proj = c.execute("SELECT id FROM projects WHERE name = ? COLLATE NOCASE OR name = ? COLLATE NOCASE",
                     (a.project, a.project.replace("-", " "))).fetchone()
    if not proj:
        print(f"project '{a.project}' nggak ada di tracker — skip", file=sys.stderr)
        return 1
    pid = proj["id"]
    day = d.get("day") or wib_day()

    # verbatim — nol transform
    c.execute(
        "INSERT INTO daily_quest_sets (project_id, day, quests_json, source) VALUES (?,?,?,?) "
        "ON CONFLICT(project_id, day) DO UPDATE SET quests_json=excluded.quests_json, source=excluded.source, fetched_at=datetime('now')",
        (pid, day, json.dumps(quests, ensure_ascii=False), f"{a.project}:{a.source}"),
    )

    # write-back T1: semua quest done → centang task daily (auto) — pola hat_log_task
    done_n = sum(1 for q in quests if q.get("done"))
    logged = 0
    if quests and done_n == len(quests):
        for (tid,) in c.execute(
            "SELECT id FROM tasks WHERE project_id = ? AND freq = 'daily'", (pid,)
        ).fetchall():
            r = c.execute("INSERT OR IGNORE INTO task_logs (task_id, day, auto) VALUES (?, ?, 1)", (tid, day))
            logged += r.rowcount if r.rowcount and r.rowcount > 0 else 0

    c.commit()
    total_hist = c.execute("SELECT COUNT(*) FROM daily_quest_sets WHERE project_id = ?", (pid,)).fetchone()[0]
    print(f"quest snapshot: {done_n}/{len(quests)} done · riwayat menumpuk ({total_hist}) · task di-log: {logged}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
