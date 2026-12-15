#!/usr/bin/env python3
"""hat-sync — detektor drift repo <-> salinan cron.

Latar: cron Hermes menjalankan skrip dari `./scripts`, BUKAN dari
repo. Dulu `hat-probe.py` tertinggal 3 hari dan `hat-enrich.py` kehilangan blok
enrichment project — perbaikan di repo tidak pernah aktif, cron terus menjalankan
kode lama.

ATURAN ARAH SALIN (pelajaran 30 Nov 2026): repo TIDAK otomatis lebih baru.
`hat-digest.py` di repo justru basi saat live sudah lebih baru; `--apply` buta
akan menimpa fix yang hidup dengan versi lama dan tetap exit 0. Karena itu
`--apply` menolak menyalin bila salinan cron lebih baru dari repo, kecuali
dipaksa `--force`.

Cara pakai:
    hat-sync.py                 # lapor drift (exit 1 kalau ada) — mode cron
    hat-sync.py --apply         # salin repo -> cron HANYA bila repo lebih baru
    hat-sync.py --apply --force # salin paksa (abaikan mtime) — sadar risikonya
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO = Path("./scripts")
CRON = Path("./scripts")
JOBS = Path("./data/cron/jobs.json")

# Dependency bersama: di-import skrip cron tapi namanya tidak diawali `hat-`.
# Kalau ini drift, SEMUA skrip yang meng-import-nya jalan dengan kode berbeda.
SHARED = ["hat_common.py", "provider_chain.py", "llm-probe.py", "heartbeat-hat.py"]

# Project yang diimpor operator LANGSUNG DARI DISK (bukan dari tracker) — script-nya
# hanya hidup di ~/.hermes/scripts, nol mirror repo, nol git, nol backup. Bukan drift;
# tapi juga nol proteksi: kalau tertimpa, hilang permanen. Daftar ini dokumentasi
# sadar, bukan daftar yang perlu dibereskan.
IMPORTED_FROM_DISK = {
    "9chain_daily.py", "aa-quest-reap.sh", "aa-autopilot.sh", "aa-sync-runs.py",
    "asentum-faucet.sh", "asentum-quest-watch.sh", "beastfarmer-check.py",
    "contract-watch-autoverify.sh", "dialectica_watch.py",
    "polyester_daily.sh",
    "tracker-login-autoscan.py", "tracker-login-reaper.py",
    "tracker-scan-reaper.py", "x1_daily_runner.py", "x1_wheel_runner.py",
}

# Skrip yang memang tidak pernah dipakai cron (arsip/shim/test) — jangan dilaporkan.
IGNORE = {
    "hat-sync.py",          # tool ini sendiri
    "digest.py",            # shim -> hat-digest.py
    "enrich.py",            # shim -> hat-enrich.py
    "exec.py",              # superseded oleh hat-exec.py
    "heartbeat.py",         # superseded oleh heartbeat-hat.py
    "quest-snapshot-sync.py",  # ad-hoc manual, nol job cron
    "daily-backup.sh",      # digantikan hat-backup.sh
}


# Skrip yang SENGAJA hanya hidup di repo: dipanggil route (/api/exec/validate),
# bukan cron. Menyalinnya ke ~/.hermes/scripts hanya membuat salinan mati.
REPO_ONLY = {"hat-validate.py", "hat-build-template.py"}


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def cron_scripts() -> set[str]:
    """Nama skrip yang BENAR-BENAR dijalankan cron, dibaca dari jobs.json."""
    try:
        jobs = json.loads(JOBS.read_text())["jobs"]
    except (OSError, KeyError, json.JSONDecodeError) as e:
        print(f"!! tidak bisa baca {JOBS}: {type(e).__name__}")
        return set()
    out = set()
    for j in jobs:
        sc = (j.get("script") or "").strip()
        if sc:
            out.add(sc)
    return out


def main() -> int:
    apply = "--apply" in sys.argv
    force = "--force" in sys.argv

    if not REPO.is_dir():
        print(f"!! repo tidak ada: {REPO}")
        return 2

    # Cakupan = (skrip yang dijalankan cron) ∪ (file repo berawalan hat-) ∪ SHARED
    targets = cron_scripts()
    targets |= {p.name for p in REPO.glob("hat-*") if p.is_file()}
    targets |= set(SHARED)
    targets -= IGNORE

    rows, drift, refused = [], 0, 0
    for name in sorted(targets):
        src, dst = REPO / name, CRON / name
        if not src.exists() and not dst.exists():
            continue  # nol di dua sisi — bukan urusan drift
        if not src.exists():
            # Script project impor-disk: nol mirror repo. Bukan drift, tapi juga
            # nol proteksi — ditandai supaya kelihatan, bukan disembunyikan.
            label = "impor-disk (nol mirror)" if name in IMPORTED_FROM_DISK else "cron-only (info)"
            rows.append((name, label, "-", md5(dst)[:8]))
            continue
        if not dst.exists():
            if name in REPO_ONLY:
                rows.append((name, "repo-only (dipanggil route)", md5(src)[:8], "-"))
                continue
            rows.append((name, "HILANG di cron", md5(src)[:8], "-"))
            drift += 1
            if apply:
                shutil.copy2(src, dst)
                rows[-1] = (name, "disalin", md5(src)[:8], md5(dst)[:8])
            continue
        a, b = md5(src), md5(dst)
        if a == b:
            rows.append((name, "sama", a[:8], b[:8]))
            continue

        # BEDA — putuskan arah. Repo lebih baru = aman disalin.
        drift += 1
        repo_newer = src.stat().st_mtime > dst.stat().st_mtime
        if apply and (repo_newer or force):
            shutil.copy2(src, dst)
            rows.append((name, "disalin" if repo_newer else "disalin(paksa)", a[:8], md5(dst)[:8]))
        elif apply:
            # cron lebih baru: menyalin repo akan MENGHAPUS fix yang hidup.
            refused += 1
            rows.append((name, "BEDA (cron lebih baru)", a[:8], b[:8]))
        else:
            rows.append((name, "BEDA", a[:8], b[:8]))

    # MODE CRON (default): sunyi total kalau sinkron — watchdog pattern, stdout
    # kosong = nol notif. Tabel penuh hanya dicetak kalau ADA drift, atau kalau
    # dipanggil manual dengan --verbose.
    verbose = "--verbose" in sys.argv
    if drift == 0 and not verbose:
        return 0

    print(f"{'skrip':<26} {'status':<22} {'repo':<10} {'cron':<10}")
    for name, st, r, c in rows:
        if st.startswith(("cron-only", "impor-disk")):
            mark = " ·"          # info: bukan milik repo ini
        elif st in ("sama", "disalin", "disalin(paksa)"):
            mark = "  "
        else:
            mark = "!!"
        print(f"{mark}{name:<24} {st:<22} {r:<10} {c:<10}")

    print()
    n_imported = sum(1 for r in rows if r[1].startswith("impor-disk"))
    if drift == 0:
        tail = f" · {n_imported} impor-disk tanpa mirror" if n_imported else ""
        print(f"=== SINKRON: {len(rows) - n_imported} skrip cocok{tail} ===")
        return 0
    if apply and refused:
        print(f"=== {refused} skrip DITOLAK: salinan cron lebih baru dari repo ===")
        print("    Periksa dulu — mungkin live sudah dipatch dan repo yang basi.")
        print("    Salin paksa hanya kalau yakin: --apply --force")
        return 1
    if apply:
        print(f"=== {drift} skrip disalin ke {CRON} ===")
        return 0
    print(f"=== {drift} SKRIP BEDA — cron menjalankan kode berbeda dari repo ===")
    return 1


if __name__ == "__main__":
    # Lapor kesehatan ke heartbeat (1 Des). Ketiga job ini dijadwalkan cron
    # tapi TIDAK menulis job_ok:* → tidak ada di MAX_AGE_MIN → bisa mati total
    # tanpa satu baris alarm. Sekarang setiap run melapor; kegagalan ikut
    # dilaporkan sebagai job_fail supaya heartbeat melihatnya.
    _rc = main()
    try:
        sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
        from hat_common import mark as _mark
        _mark("sync", _rc == 0, f"exit {_rc}")
    except Exception as _e:
        print(f"(mark sync gagal: {type(_e).__name__})")
    sys.exit(_rc)
