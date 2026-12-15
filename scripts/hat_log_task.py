#!/usr/bin/python3
"""Hook auto-done tracker v2 — panggil dari runner kampanye SETELAH sukses.

Pakai:
    from hat_log_task import log_task
    log_task("asentum", "faucet")        # 1 task ke-centang (auto)
    log_task("x1-ecochain", "x1 daily")  # keyword = potongan judul task

Aturan (sama dgn v1):
- JUJUR: panggil HANYA kalau kerja beneran sukses. Partial/dry-run = jangan panggil.
- Idempoten: UNIQUE(task_id, day) — panggil ulang = 0 row.
- try/except di pemanggil: log gagal TIDAK boleh bunuh run yang sukses.
- Hari = WIB (server tracker).
"""
import sqlite3
from datetime import datetime, timedelta, timezone

DB = "./data/airdrop.db"


def log_task(project: str, keyword: str, day: str | None = None) -> int:
    day_ = day or (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")
    conn = sqlite3.connect(DB, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout = 10000")
        proj = conn.execute(
            "SELECT id FROM projects WHERE name = ? OR name = ?",
            (project, project.replace("-", " ")),
        ).fetchone()
        if not proj:
            return 0
        # kind='manual' saja: task cron punya sumber kebenaran sendiri (cron_events
        # dari executions.db). Dulu keyword 'checkin'/'x1 daily' ikut mencocok task
        # "Cron: ..." → tab Checklist menampilkan ⚡ yang bukan urusan runner.
        tasks = conn.execute(
            "SELECT id, title FROM tasks WHERE project_id = ? AND freq = 'daily' AND kind = 'manual'",
            (proj[0],),
        ).fetchall()
        logged = 0
        for tid, title in tasks:
            if keyword.lower() not in title.lower():
                continue
            r = conn.execute(
                "INSERT OR IGNORE INTO task_logs (task_id, day, auto) VALUES (?, ?, 1)",
                (tid, day_),
            )
            logged += r.rowcount if r.rowcount and r.rowcount > 0 else 0
        conn.commit()
        return logged
    finally:
        conn.close()
