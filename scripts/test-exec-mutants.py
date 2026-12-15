#!/usr/bin/env python3
"""Uji mutasi untuk scripts/test-exec-suite.py — buktikan suite-nya BERISI.

Suite yang hijau belum tentu menguji apa pun (pelajaran F0: 4 dari 8 gate hampa).
Skrip ini menyuntik satu bug nyata ke SALINAN `hat-exec.py`, menjalankan suite,
dan mewajibkan kasus yang tepat GAGAL. Mutan yang lolos = lubang cakupan.

Pakai:
    python3 scripts/test-exec-mutants.py            # semua mutan
    python3 scripts/test-exec-mutants.py -v         # tampilkan stdout suite

Exit 0 = semua mutan tertangkap, 1 = ada mutan hidup (suite harus ditambah).
Tidak menyentuh file repo: kerja di direktori sementara, DB produksi dibaca
read-only (suite menyalinnya sendiri lewat API backup SQLite).
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
VERBOSE = "-v" in sys.argv

# (nama mutan, potongan asli, pengganti, NAMA kasus suite yang WAJIB gagal)
# Target = NAMA, bukan nomor: nomor bergeser tiap kasus baru (F5b 26→31), dan
# target nomor yang basi membuat mutan tampak LOLOS padahal kasusnya merah.
MUTANTS = [
    ("verdict_bad dibuang dari gerbang sukses",
     "if rc == 0 and not parked and not verdict_bad:",
     "if rc == 0 and not parked:", {"run UNVERIFIED (aa asli: verified:false, exit 0)",
                              "run FAILED data (aa asli: ok:false, exit 0)"}),
    ("cek env match_template dibuang",
     "            if env_of(ch) != tpl_env:\n"
     "                continue  # mainnet vs testnet tidak boleh saling cocok\n",
     "            pass\n", {"env mismatch: kartu testnet vs template mainnet"}),
    ("reset counter stale dibuang",
     '    if stale_count(db, tpl["id"]):', "    if False:", {"preflight OK me-reset counter stale"}),
    ("close_project_if_one_shot dibuang",
     "        closed, why_close = close_project_if_one_shot(db, project_id)",
     "        closed, why_close = (False, 'skip')", {"SUKSES rc0"}),
    ("klaim lock tidak atomik (WHERE dibuang)",
     '"UPDATE settings SET value=? WHERE key=\'exec_lock\' AND (value IS NULL OR '
     'value=? OR CAST(? AS REAL)-CAST(value AS REAL) >= ?)",\n        (now_ts, "0", now_ts, LOCK_TTL))',
     '"UPDATE settings SET value=? WHERE key=\'exec_lock\'",\n        (now_ts,))', {"lock atomik: 2 proses bersamaan → 1 run"}),
    ("finish() melepas lock tanpa cek held",
     '        if held["lock"]:\n            set_setting("exec_lock", "0")',
     '        set_setting("exec_lock", "0")', {"gate4 lock segar"}),
    ("gate kuota harian dibuang",
     "    if done >= daily_max:\n        return finish(0)",
     "    if False:\n        return finish(0)", {"gate5 kuota harian penuh"}),
    ("dedup notice dimatikan",
     "def notice_due(conn, key: str, hours: int = 6) -> bool:",
     "def notice_due(conn, key: str, hours: int = 6) -> bool:\n    return True", {"notice dedup 2 tick"}),
    ("parkir template tanpa recheck",
     "            if last and (datetime.now(timezone.utc) - last).total_seconds() < PARK_RECHECK:\n"
     "                continue",
     "            continue", {"template diparkir at lama → recheck"}),
    # G2: parkir di step manual harus mengembalikan kartu ke `new`. Dibuang =
    # kartu tetap `acc` → cron mengulang run yang sama tiap 15 m.
    ("park tapi kartu tetap acc",
     '        db.execute("UPDATE opportunities SET status=\'new\', updated_at=? "\n'
     '                   "WHERE id=? AND status=\'acc\'", (now_iso(), card_id))',
     "        pass  # mutan: kartu dibiarkan acc", {"run parked"}),
    # P1-1: sweep tanpa filter umur akan menutup run yang masih dikerjakan.
    ("sweep tanpa filter umur",
     " WHERE status='running' AND datetime(started_at) < datetime('now', ?)",
     " WHERE status='running'",
     {"sweep menutup run basi, bukan yang segar"}),
    # P2: prune tanpa filter umur akan menghapus riwayat yang masih muda.
    ("prune tanpa filter umur",
     "DELETE FROM exec_steps WHERE datetime(at) < datetime('now', ?)",
     "DELETE FROM exec_steps WHERE ? IS NOT NULL",
     {"prune exec_steps 14 hari"}),

]


def main() -> int:
    exec_src = SCRIPTS / "hat-exec.py"
    suite_src = SCRIPTS / "test-exec-suite.py"
    for f in (exec_src, suite_src):
        if not f.exists():
            print(f"🚨 tidak ada: {f}")
            return 1
    orig = exec_src.read_text()

    tmp = Path(tempfile.mkdtemp(prefix="hatmut-"))
    try:
        (tmp / "scripts").mkdir()
        (tmp / "data").mkdir()
        for name in ("hat-exec.py", "test-exec-suite.py", "hat_common.py", "provider_chain.py"):
            src = SCRIPTS / name
            if src.exists():
                shutil.copy2(src, tmp / "scripts" / name)
        # DB produksi dibaca read-only lewat symlink; suite menyalinnya sendiri.
        (tmp / "data" / "airdrop.db").symlink_to(REPO / "data" / "airdrop.db")
        exec_copy = tmp / "scripts" / "hat-exec.py"
        suite_copy = tmp / "scripts" / "test-exec-suite.py"

        base = subprocess.run([sys.executable, str(suite_copy)], capture_output=True,
                              text=True, timeout=1800)
        if base.returncode != 0:
            print("🚨 baseline suite GAGAL di salinan — perbaiki itu dulu, mutasi tidak bermakna.")
            print(base.stdout[-1500:])
            return 1
        print(f"baseline: {base.stdout.strip().splitlines()[-1]}\n")

        hidup = 0
        for name, old, new, target in MUTANTS:
            if old not in orig:
                print(f"⚠️  anchor tidak ketemu (kode berubah): {name}")
                hidup += 1
                continue
            exec_copy.write_text(orig.replace(old, new, 1))
            r = subprocess.run([sys.executable, str(suite_copy)], capture_output=True,
                               text=True, timeout=1800)
            exec_copy.write_text(orig)
            failed = [m.strip() for m in re.findall(r"❌\s+\d+\.\s+(.+)", r.stdout)]
            present = [m.strip() for m in re.findall(r"[✅❌]\s+\d+\.\s+(.+)", r.stdout)]
            missing = sorted(set(target) - set(present))
            kena = sorted(set(failed) & set(target))
            if kena and not missing:
                print(f"✅ tertangkap  {name}  (kasus: {'; '.join(kena)})")
            else:
                hidup += 1
                why = f"kasus gagal={failed}" if not missing else f"target basi/tidak ada di suite: {missing}"
                print(f"❌ LOLOS       {name}  — {why}")
                if VERBOSE:
                    print(r.stdout[-1200:])
        print(f"\n{len(MUTANTS) - hidup}/{len(MUTANTS)} mutan tertangkap")
        return 0 if hidup == 0 else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
