#!/usr/bin/env python3
"""Gate: template diparkir harus bisa PULIH, dan digest harus menghitung beban
kerja nyata — bukan sisa baris di tabel settings.

Dua bug yang dijaga gate ini (keduanya terbukti di produksi 1 Des 2026):

  1. `hat-exec` mem-parkir template setelah 3x stale, lalu `continue` SEBELUM
     preflight. Akibatnya jalur reset ("preflight OK → counter dihapus")
     mustahil tercapai: satu-satunya cara pulih adalah operator menghapus baris
     DB manual. Gate ini menuntut: diparkir + `at` lama → dicek ulang dan
     pulih; diparkir + `at` baru → TIDAK dieksekusi.

  2. `hat-digest` menghitung `COUNT(*) WHERE key LIKE 'probe_escalate:%'` dan
     `template_stale:%` tanpa melihat kartunya. Kartu #90 sudah `dup`
     berhari-hari tapi digest tetap bilang "1 kartu nunggu review"; template
     dengan count=1 (gagal sesaat) dilaporkan "perlu rewrite". Gate ini
     menuntut hitungan hanya untuk kartu hidup dan hanya saat count>=3.

Jalankan: /usr/bin/python3 scripts/test_stale_recovery.py
Exit 0 = LULUS, 1 = GAGAL.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRON = Path.home() / ".hermes" / "scripts"
SRC_DB = ROOT / "data" / "airdrop.db"
TPL_ID = "stub-quest"
TPL_URL = "https://testnet.stub.example/task"

# Stub AA (HAT_AA_BIN): deterministik — probe selalu sehat, import/run selalu sukses.
# Tanpa stub, kasus A memakai template LIVE polyester-trade yang butuh wallet
# (Privy/sesi nyata) → `aa quest probe` exit 2 → kartu GAGAL streak, bukan pulih.
AA_STUB = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
cmd = " ".join(args[:2])
if cmd == "quest probe":
    print(json.dumps({"ok": True, "data": {"text": "stub page", "cf": None}})); sys.exit(0)
if cmd == "quest import":
    print(json.dumps({"ok": True, "data": {}})); sys.exit(0)
if cmd == "quest run":
    print(json.dumps({"ok": True, "data": {"ok": True, "verified": True,
          "state": "done", "parked": False}})); sys.exit(0)
print(json.dumps({"ok": False, "error": f"unhandled: {cmd}"})); sys.exit(3)
"""

QUEST_YAML = """id: stub-quest
url: https://testnet.stub.example/task
steps:
  - goto: https://testnet.stub.example/task
  - screenshot: stub
"""

HASIL = []


def cek(nama, ok, detail=""):
    HASIL.append((nama, ok, detail))
    print(f"{'✓' if ok else '✗'} {nama} — {detail}")


def _copy_db_wal_safe(src_path, dst_path):
    """Salin DB lewat API backup SQLite — BUKAN shutil.copy.

    DB produksi mode WAL: shutil hanya menyalin file utama, jadi seluruh isi
    `-wal` (4 MB, termasuk job_ok:* terbaru) hilang dan salinan jadi ~3 jam
    basi. Fixture "sehat" memicu alarm palsu; fixture "buruk" bisa lulus
    karena datanya absen.
    """
    s = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    d = sqlite3.connect(str(dst_path))
    with d:
        s.backup(d)
    d.close(); s.close()
    return dst_path


def sandbox(tmp: Path) -> tuple[Path, int]:
    db = tmp / "sb.db"
    _copy_db_wal_safe(SRC_DB, db)
    # quest netral (bukan polyester-trade live) + stub AA → kasus A deterministik
    quests = tmp / "quests"
    quests.mkdir()
    (quests / "stub-quest.yaml").write_text(QUEST_YAML)
    stub = tmp / "aa"
    stub.write_text(AA_STUB)
    stub.chmod(0o755)
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('exec_enabled','1')")
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('exec_fail_streak','0')")
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('exec_lock','0')")
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('exec_daily_max','5')")
    c.execute("DELETE FROM settings WHERE key='template_stale:%s'" % TPL_ID)
    c.execute("DELETE FROM settings WHERE key LIKE 'probe_escalate:%%'")
    c.execute("INSERT INTO opportunities(tg_msg_id,chat,name,tier,links_json,body,status,"
              "quest_type,created_at,updated_at) VALUES(999001,'sandbox','Gate Stale Card',"
              "'A',?,'gate','acc','testnet',datetime('now'),datetime('now'))", (json.dumps([TPL_URL]),))
    c.commit()
    cid = c.execute("SELECT id FROM opportunities WHERE tg_msg_id=999001").fetchone()[0]
    c.close()
    return db, cid


def set_stale(db: Path, count: int, at: datetime):
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
              (f"template_stale:{TPL_ID}",
               json.dumps({"url": TPL_URL, "cf": None, "reason": "gate", "count": count,
                           "at": at.isoformat(timespec="seconds")})))
    c.commit()
    c.close()


def run_exec(db: Path, tmp: Path) -> str:
    env = dict(os.environ,
               HAT_DB=str(db), HAT_KILL=str(tmp / "NOKILL"), HAT_PROOF_DIR=str(tmp / "proofs"),
               HAT_AIRDROP_ROOT=str(tmp / "airdrop"), HAT_TEMPLATE_DIR=str(Path.home() / ".airdrop-agent" / "quests"),
               HAT_AA_BIN=str(tmp / "aa"), HAT_QUEST_DIR=str(tmp / "quests"))
    c = sqlite3.connect(db)
    c.execute("UPDATE settings SET value='0' WHERE key='exec_lock'")
    c.execute("UPDATE settings SET value='0' WHERE key='exec_fail_streak'")
    c.execute("UPDATE opportunities SET status='acc', proof_json=NULL WHERE tg_msg_id=999001")
    c.commit()
    c.close()
    r = subprocess.run([sys.executable, str(CRON / "hat-exec.py")], env=env,
                       capture_output=True, text=True, timeout=400)
    return (r.stdout or "") + (r.stderr or "")


def stale_row(db: Path):
    c = sqlite3.connect(db)
    row = c.execute("SELECT value FROM settings WHERE key=?", (f"template_stale:{TPL_ID}",)).fetchone()
    c.close()
    return json.loads(row[0]) if row else None


def digest_need(db: Path) -> str:
    env = dict(os.environ, HAT_DB=str(db))
    r = subprocess.run([sys.executable, str(CRON / "hat-digest.py"), "--dry"], env=env,
                       capture_output=True, text=True, timeout=300)
    out = r.stdout or ""
    i = out.find("BUTUH LO")
    if i < 0:
        return ""
    seg = out[i:]
    j = seg.find("\n\n")
    return seg[:j] if j > 0 else seg


def main() -> int:
    if not SRC_DB.exists():
        print(f"✗ DB tidak ada: {SRC_DB}")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="gate-stale-"))
    try:
        db, cid = sandbox(tmp)

        # ── A. diparkir + at LAMA (>6 jam) → harus dicek ulang & pulih ────────
        set_stale(db, 3, datetime.now(timezone.utc) - timedelta(hours=8))
        out = run_exec(db, tmp)
        row = stale_row(db)
        c = sqlite3.connect(db)
        status = c.execute("SELECT status FROM opportunities WHERE id=?", (cid,)).fetchone()[0]
        c.close()
        pulih = row is None and status == "done"
        cek("A. diparkir + at lama → recheck, halaman sehat → pulih", pulih,
            f"stale={row} status={status} · {out.strip().splitlines()[-1][:70] if out.strip() else 'nol output'}")

        # ── B. diparkir + at BARU (<6 jam) → TIDAK boleh dieksekusi ──────────
        set_stale(db, 3, datetime.now(timezone.utc) - timedelta(minutes=5))
        out = run_exec(db, tmp)
        row = stale_row(db)
        c = sqlite3.connect(db)
        status = c.execute("SELECT status FROM opportunities WHERE id=?", (cid,)).fetchone()[0]
        c.close()
        skip = row is not None and int(row.get("count", 0)) == 3 and status == "acc"
        cek("B. diparkir + at baru → skip, nol eksekusi", skip,
            f"stale.count={row.get('count') if row else None} status={status}")

        # ── C. digest: kartu mati tidak dihitung ────────────────────────────
        c = sqlite3.connect(db)
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('probe_escalate:90','{\"verdict\":\"ambiguous\"}')")
        c.execute("UPDATE opportunities SET status='dup' WHERE id=90")
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                  (f"probe_escalate:{cid}", '{"verdict":"ambiguous"}'))
        c.execute("UPDATE opportunities SET status='acc' WHERE id=?", (cid,))
        c.commit()
        c.close()
        seg = digest_need(db)
        satu = seg.count("kartu eskalasi probe")
        benar = satu == 1 and f"#{cid}" in seg and "#90" not in seg
        cek("C. digest: eskalasi kartu mati (#90 dup) tidak dihitung", benar,
            seg.replace("\n", " · ")[:110] or "nol baris")

        # ── D. digest: stale count<3 tidak dilaporkan "perlu rewrite" ───────
        set_stale(db, 1, datetime.now(timezone.utc))
        seg = digest_need(db)
        cek("D. digest: stale count=1 (gagal sesaat) tidak dilaporkan", "diparkir" not in seg,
            seg.replace("\n", " · ")[:110] or "nol baris")

        # ── E. digest: stale count>=3 dilaporkan ────────────────────────────
        set_stale(db, 3, datetime.now(timezone.utc))
        seg = digest_need(db)
        cek("E. digest: stale count=3 dilaporkan parkir", TPL_ID in seg and "diparkir" in seg,
            seg.replace("\n", " · ")[:110] or "nol baris")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    gagal = [n for n, ok, _ in HASIL if not ok]
    print()
    print(f"VERDICT: {'LULUS' if not gagal else 'GAGAL'} {len(HASIL) - len(gagal)}/{len(HASIL)}")
    for n in gagal:
        print(f"  - {n}")
    return 0 if not gagal else 1


if __name__ == "__main__":
    sys.exit(main())
