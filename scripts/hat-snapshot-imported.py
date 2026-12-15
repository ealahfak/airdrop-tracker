#!/usr/bin/env python3
"""hat-snapshot-imported — backup skrip project yang diimpor dari disk.

Latar: 15 skrip project (asentum, x1, polyester, tracker-*, beastfarmer,
contract-watch, dialectica, pxio, spacerz, 9chain, aa-quest-reap) hanya hidup
di `~/.hermes/scripts`. Nol mirror repo, nol git, nol backup. Kalau satu
tertimpa, hilang permanen.

Skrip ini membuat tar.gz bertanggal berisi SALINAN (bukan pindah), menulis
MANIFEST.json berisi md5 tiap file, dan menyimpan 14 snapshot terakhir.

Mode:
    hat-snapshot-imported.py            # buat snapshot, sunyi kalau sukses
    hat-snapshot-imported.py --verbose  # cetak detail
    hat-snapshot-imported.py --verify   # banding live vs snapshot terakhir

Exit: 0 sukses/sama, 1 ada file hilang atau drift, 2 error.
"""
import hashlib
import json
import shutil
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

CRON = Path("./scripts")
DEST = Path("./backups/imported-scripts")
KEEP = 14

# Harus sama dengan IMPORTED_FROM_DISK di hat-sync.py. Kalau beda, backup bolong.
IMPORTED = [
    "9chain_daily.py", "aa-quest-reap.sh", "asentum-faucet.sh",
    "asentum-quest-watch.sh", "beastfarmer-check.py",
    "contract-watch-autoverify.sh", "dialectica_watch.py",
    "polyester_daily.sh",
    "tracker-login-autoscan.py", "tracker-login-reaper.py",
    "tracker-scan-reaper.py", "x1_daily_runner.py", "x1_wheel_runner.py",
    # 30 Nov: hat-probe/hat-sync/hat-digest/hat-enrich/hat-eval/hat-exec/
    # hat-missions/heartbeat-hat hidup di ~/.hermes/scripts TANPA mirror repo
    # sampai hari ini — snapshot ini satu-satunya salinan. Sudah dimirror ke
    # repo/, tapi tetap masuk daftar supaya kalau mirror putus lagi, backup
    # tidak ikut bolong.
    "hat-probe.py", "hat-sync.py", "hat-digest.py", "hat-enrich.py",
    "hat-eval.py", "hat-exec.py", "hat-missions.py", "heartbeat-hat.py",
    "hat_common.py", "provider_chain.py",
]


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def manifest_of(files: dict[str, Path]) -> dict:
    return {n: {"md5": md5(p), "bytes": p.stat().st_size} for n, p in sorted(files.items())}


def latest_snapshot() -> Path | None:
    snaps = sorted(DEST.glob("imported-scripts-*.tar.gz"))
    return snaps[-1] if snaps else None


def verify() -> int:
    snap = latest_snapshot()
    if not snap:
        print("!! nol snapshot — jalankan tanpa --verify dulu")
        return 2
    man_path = DEST / "MANIFEST.json"
    if not man_path.exists():
        print("!! MANIFEST.json tidak ada")
        return 2
    man = json.loads(man_path.read_text())
    bad, missing = [], []
    for name, meta in man.get("files", {}).items():
        p = CRON / name
        if not p.exists():
            missing.append(name)
        elif md5(p) != meta["md5"]:
            bad.append(name)
    if missing or bad:
        print(f"!! DRIFT vs snapshot {snap.name}")
        for n in missing:
            print(f"   HILANG  {n}")
        for n in bad:
            print(f"   BERUBAH {n}")
        return 1
    print(f"=== VERIFIKASI OK: {len(man.get('files', {}))} skrip identik dengan {snap.name} ===")
    return 0


def main() -> int:
    verbose = "--verbose" in sys.argv
    if "--verify" in sys.argv:
        return verify()

    if not CRON.is_dir():
        print(f"!! {CRON} tidak ada")
        return 2

    files, missing = {}, []
    for n in IMPORTED:
        p = CRON / n
        if p.exists():
            files[n] = p
        else:
            missing.append(n)

    if missing:
        # File hilang = sinyal nyata, bukan sunyi.
        print(f"!! {len(missing)} skrip impor-disk HILANG di {CRON}:")
        for n in missing:
            print(f"   {n}")
        if not files:
            return 1

    DEST.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    snap = DEST / f"imported-scripts-{stamp}.tar.gz"

    man = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": str(CRON),
        "count": len(files),
        "missing": missing,
        "files": manifest_of(files),
    }

    # Tar berisi salinan dari path asli — tarfile hanya membaca, tidak memindah.
    with tarfile.open(snap, "w:gz") as tf:
        for n, p in sorted(files.items()):
            tf.add(p, arcname=n)

    # Verifikasi isi tar benar-benar memuat semua file sebelum dipercaya.
    with tarfile.open(snap, "r:gz") as tf:
        got = {m.name for m in tf.getmembers() if m.isfile()}
    lost = set(files) - got
    if lost:
        print(f"!! snapshot TIDAK lengkap, hilang: {sorted(lost)}")
        return 2

    (DEST / "MANIFEST.json").write_text(json.dumps(man, indent=2))

    # Retensi: simpan KEEP terbaru.
    snaps = sorted(DEST.glob("imported-scripts-*.tar.gz"))
    for old in snaps[:-KEEP]:
        old.unlink()

    if verbose or missing:
        print(f"=== snapshot {snap.name}: {len(files)} skrip, {snap.stat().st_size} bytes ===")
    if missing:
        return 1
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
        _mark("snapshot-imported", _rc == 0, f"exit {_rc}")
    except Exception as _e:
        print(f"(mark snapshot-imported gagal: {type(_e).__name__})")
    sys.exit(_rc)
