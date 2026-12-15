#!/usr/bin/python3
"""cron-project-sync — sinkron project berkron Hermes ↔ tracker v2 (menu Garapan).

Sumber kebenaran: `hermes cron list` (live). Aturan pencocokan KETAT —
cron masuk ke kartu Garapan HANYA kalau projectnya sudah ada di tracker
(by name slug / daftar alias). Cron yang nggak punya project = DILEWATI
(jangan bikin kartu ngasal — ACC operator tetap gerbang bikin project).

- Task dari cron: INSERT OR IGNORE (idempoten) — judul = nama cron yang
  readable (angka/duplikat di-strip), freq=daily.
- Cron paused = TIDAK ditambah (paused = bukan kerja aktif).
- Cron hat-*/tracker-*/engine-* = infrastruktur tracker/sistem — DILEWATI.
"""
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

DB = "./data/airdrop.db"
SKIP_PREFIX = ("hat-", "tracker-", "engine-")
# cron → project slug (alias eksplisit — nol tebakan fuzzy)
CRON_PROJECT = {
    "9chain-daily-executor1": "9chain",
    "asentum-faucet": "asentum",
    "asentum-quest-watch": "asentum",
    "polyester-daily-executor1": "polyester",
    "titanx-executor1-trade": "titanx",
    "x1-daily-quest-v2": "x1-ecochain",
    "x1-wheel-spin-daily": "x1-ecochain",
    "pxio-claim": "pxio-freemint",
    "spacerz-mission-auto": "spacerz",        # project belum ada → dilewati sampai dibikin (ACC)
    "dialectica-watch": "dialectica-trued",
    "beastfarmer-monitor-reminder": None,      # reminder doang, nol kartu
    "contract-watch-autoverify": None,
}


def cron_jobs() -> list[dict]:
    out = subprocess.run(["hermes", "cron", "list"], capture_output=True, text=True, timeout=60).stdout
    jobs, cur = [], {}
    for line in out.splitlines():
        m_id = re.match(r"\s*([0-9a-f]{12}) \[(\w+)\]", line)
        m_name = re.match(r"\s*Name:\s+(.+)", line)
        if m_id:
            cur = {"id": m_id.group(1), "state": m_id.group(2)}
            jobs.append(cur)
        elif m_name and cur:
            cur["name"] = m_name.group(1).strip()
    return jobs


def readable(cron_name: str) -> str:
    s = re.sub(r"-(executor1|v2|auto|daily)$", "", cron_name)
    return "Cron: " + s.replace("-", " ").capitalize()



def _utc_naive(ts: str) -> str:
    """ISO (boleh ber-offset) → 'YYYY-MM-DD HH:MM:SS' UTC naive.

    executions.db menulis started_at sebagai ISO+offset WIB; kolom created_at
    tracker historis berisi datetime('now') UTC. Tanpa normalisasi, ORDER BY
    datetime() mencampur dua zona (run 06:00 WIB = 23:00 UTC hari sebelumnya)
    sehingga badge bisa menunjuk run yang salah.
    """
    from datetime import datetime, timezone
    if not ts:
        return ""
    try:
        d = datetime.fromisoformat(ts)
    except ValueError:
        return ts[:19]
    if d.tzinfo is not None:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return d.strftime("%Y-%m-%d %H:%M:%S")


def log_cron_events_from_executions(conn: sqlite3.Connection) -> int:
    """Baca executions.db (run hari ini per job) → tulis cron_events ke tracker.

    SATU BARIS PER RUN (bukan per status per hari). Dulu dedup-nya
    `project+cron+day+status`, jadi run ke-2 yang sukses di hari yang sama
    hilang di bawah baris `fail` pagi — UI nyangkut 🚨 padahal cron sudah
    pulih. Kunci dedup sekarang = (project, cron, started_at) yang unik
    per eksekusi; status run terakhir yang menentukan warna kartu.
    """
    import sqlite3, os
    EX = "./data/cron/executions.db"
    if not os.path.exists(EX):
        return 0
    jobs = {j["name"]: j for j in cron_jobs()}
    ex = sqlite3.connect(f"file:{EX}?mode=ro", uri=True)
    ex.row_factory = sqlite3.Row
    today_wib = datetime.now(timezone.utc).isoformat()[:10]
    n = 0
    for name, j in jobs.items():
        slug = CRON_PROJECT.get(name)
        if not slug or name.startswith(SKIP_PREFIX):
            continue
        proj = conn.execute("SELECT id FROM projects WHERE name=? OR name=?", (slug, slug.replace("-", " "))).fetchone()
        if not proj:
            continue
        rows = ex.execute(
            # ORDER BY started_at, BUKAN id: kolom id di executions.db = UUID acak,
            # jadi `ORDER BY id DESC` mengambil 3 run ACAK (run 12:44 sukses bisa
            # terlewat dan badge nyangkut fail).
            "SELECT status, error, started_at FROM executions WHERE job_id=? AND datetime(started_at) >= datetime('now','-1 day') ORDER BY started_at DESC LIMIT 3",
            (j["id"],),
        ).fetchall()
        for r in rows:
            status = "ok" if r["status"] == "completed" else "fail"
            detail = None if status == "ok" else (r["error"] or "")[:200]
            day = (r["started_at"] or "")[:10]
            # Normalisasi ke UTC naive 'YYYY-MM-DD HH:MM:SS' — executions.db menyimpan
            # ISO+offset (WIB), sync lama menyimpan datetime('now') (UTC). Satu format
            # di DB = ORDER BY datetime() konsisten dan badge tidak bisa salah urut.
            stamp = _utc_naive(r["started_at"])
            dup = conn.execute(
                "SELECT 1 FROM cron_events WHERE project_id=? AND cron_name=? AND day=? AND status=? AND substr(created_at,1,19)=?",
                (proj[0], name, day, status, stamp),
            ).fetchone()
            if dup:
                continue
            conn.execute(
                "INSERT INTO cron_events (project_id, cron_name, day, status, detail, created_at) VALUES (?,?,?,?,?,?)",
                (proj[0], name, day, status, detail, stamp),
            )
            n += 1
    ex.close()
    return n

def main() -> int:
    jobs = [j for j in cron_jobs() if j.get("state") == "active"]
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("PRAGMA busy_timeout = 10000")
    added = skipped = 0
    now = "2026-11-26T00:00:00Z"
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()

    for j in jobs:
        name = j.get("name", "")
        if name.startswith(SKIP_PREFIX) or name not in CRON_PROJECT:
            skipped += 1
            continue
        slug = CRON_PROJECT[name]
        if slug is None:
            skipped += 1
            continue
        proj = conn.execute("SELECT id FROM projects WHERE name=? OR name=?", (slug, slug.replace("-", " "))).fetchone()
        if not proj:
            skipped += 1  # project belum ada — jangan bikin kartu ngasal (ACC = gerbang)
            continue
        title = readable(name)
        exists = conn.execute(
            "SELECT 1 FROM tasks WHERE project_id=? AND title=?", (proj[0], title)
        ).fetchone()
        if exists:
            continue
        conn.execute(
            "INSERT INTO tasks (project_id, title, freq, created_at) VALUES (?,?,'daily',?)",
            (proj[0], title, now),
        )
        added += 1
        print(f"  + {slug}: {title}")
    n_ev = log_cron_events_from_executions(conn)
    if n_ev:
        print(f"  cron_events: +{n_ev}")
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    conn.close()
    print(f"cron-project-sync: +{added} task · {skipped} dilewati · total {total} task")
    return 0


if __name__ == "__main__":
    # Lapor kesehatan ke heartbeat (1 Des). Ketiga job ini dijadwalkan cron
    # tapi TIDAK menulis job_ok:* → tidak ada di MAX_AGE_MIN → bisa mati total
    # tanpa satu baris alarm. Sekarang setiap run melapor; kegagalan ikut
    # dilaporkan sebagai job_fail supaya heartbeat melihatnya.
    _rc = main()
    try:
        sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
        from hat_common import mark as _mark
        _mark("cron-sync", _rc == 0, f"exit {_rc}")
    except Exception as _e:
        print(f"(mark cron-sync gagal: {type(_e).__name__})")
    sys.exit(_rc)
