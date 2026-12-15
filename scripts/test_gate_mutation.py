#!/usr/bin/python3
"""Uji MUTASI untuk gate F0 — buktikan setiap gate BISA GAGAL.

Kenapa ada: `test_f0_gate.py` yang lulus 8/8 tidak membuktikan apa pun kalau
tidak ada yang tahu gate itu bisa menangkap regresi. Gate yang selalu hijau
dan gate yang tidak menguji apa pun terlihat identik dari luar. Skrip ini
menyuntik bug nyata satu per satu, menjalankan gate yang bersangkutan, dan
MENGHARAPKANNYA GAGAL. Kalau ada mutan yang lolos → gate itu hampa.

Ditemukan lewat skrip ini (1 Des 2026):
  B  gate memakai SALINAN SQL, bukan route.ts asli → mutasi route lolos
  E  gate hanya menembak service live → mutasi src/proxy.ts lolos
  F  gate hanya menguji arah SUNYI → "matikan semua check" lolos
  H  gate hanya mengecek 5 file → 7 skrip cron lain bisa menyimpang senyap

Pakai:
  /usr/bin/python3 scripts/test_gate_mutation.py          # jalankan semua
  /usr/bin/python3 scripts/test_gate_mutation.py --restore # pulihkan backup

Setiap mutasi: backup → suntik → jalankan gate → assert GAGAL → restore → md5.
Restore dijamin lewat try/finally; `--restore` untuk kasus proses terbunuh.
"""
import hashlib
import time
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(".")
CRON = Path("./scripts")
BACKUP = Path(tempfile.gettempdir()) / "gate-mutation-backup"

TARGETS = {
    "route": ROOT / "src/app/api/cron/retensi/route.ts",
    "proxy": ROOT / "src/proxy.ts",
    "tguser": ROOT / "src/lib/tgUser.ts",
    "hat_common": CRON / "hat_common.py",
    "heartbeat": CRON / "heartbeat-hat.py",
    "digest": CRON / "hat-digest.py",
    "enrich": CRON / "hat-enrich.py",
    "cronsync": CRON / "cron-project-sync.py",
    "tguser_src": ROOT / "src/lib/tgUser.ts",
    "auth": ROOT / "src/lib/telegramAuth.ts",
    "epoch": ROOT / "src/lib/authEpoch.ts",
    "validate": ROOT / "scripts/hat-validate.py",
}


LOCK = ROOT / ".mutation-f0.lock"


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def backup_all() -> dict:
    BACKUP.mkdir(parents=True, exist_ok=True)
    sums = {}
    for k, p in TARGETS.items():
        if p.exists():
            shutil.copy2(p, BACKUP / f"{k}__{p.name}")
            sums[k] = md5(p)
    (BACKUP / "md5.txt").write_text("\n".join(f"{k} {v}" for k, v in sums.items()))
    return sums


def restore_all(sums: dict | None = None, mutated: dict | None = None) -> list:
    """Pulihkan target dari backup — TAPI jangan timpa tulisan orang lain.

    Skrip ini menulis ke 9 file PRODUKSI (route, proxy, 8 skrip cron). Restore
    buta menghapus pekerjaan sesi/agen lain yang mengedit file itu saat run
    aktif — tanpa jejak. Aturan: sebuah target hanya boleh ditimpa kalau isinya
    masih (a) persis versi backup, atau (b) persis mutan yang SAYA suntikkan.
    Selain itu = penulis lain: isinya disimpan ke `.asing-<ts>-<nama>`, target
    TIDAK ditimpa, dan dilaporkan.

    Return daftar masalah: "gagal:<k>" untuk restore yang tidak kembali ke md5
    awal, "asing:<k>" untuk tulisan orang lain yang dilewati.
    """
    if sums is None:
        sums = {}
        f = BACKUP / "md5.txt"
        if f.exists():
            for line in f.read_text().splitlines():
                k, v = line.split()
                sums[k] = v
    mutated = mutated or {}
    masalah = []
    for k, p in TARGETS.items():
        src = BACKUP / f"{k}__{p.name}"
        if not src.exists() or not p.exists():
            continue
        cur = p.read_text()
        if k in mutated and cur == mutated[k]:
            pass  # isi = mutan saya → aman ditimpa
        elif k in sums and md5(p) == sums[k]:
            continue  # sudah versi asli, tidak perlu apa-apa
        else:
            simpan = BACKUP / f"asing-{int(time.time()*1000)}-{p.name}"
            simpan.write_text(cur)
            masalah.append(f"asing:{k}")
            print(f"    !! PENULIS LAIN di {p.name} — isi disimpan {simpan}, TIDAK ditimpa")
            continue
        shutil.copy2(src, p)
        if k in sums and md5(p) != sums[k]:
            masalah.append(f"gagal:{k}")
    return masalah


def run_gate(fn: str) -> bool:
    """Jalankan satu fungsi gate. True = gate LULUS (mutan lolos)."""
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "from test_f0_gate import %s as f\n"
        "f()\n"
        "import test_f0_gate as g\n"
        "sys.exit(0 if all(ok for _, ok, _ in g.hasil) else 1)\n" % (str(ROOT / "scripts"), fn)
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    return r.returncode == 0


def suntik(path: Path, old: str, new: str) -> bool:
    """Ganti `old` → `new`. False kalau anchor tidak ketemu (mutan tak terpasang).

    old == "" → APPEND `new` ke akhir file. Dipakai untuk uji drift, di mana
    yang penting adalah file BERUBAH, bukan baris mana yang berubah.
    """
    if old == "":
        path.write_text(path.read_text() + "\n" + new + "\n")
        return True
    s = path.read_text()
    if s.count(old) != 1:
        print(f"    !! anchor tidak unik/tidak ada di {path.name} (count={s.count(old)})")
        return False
    path.write_text(s.replace(old, new))
    return True


# ── definisi mutan ─────────────────────────────────────────────────────────
MUTAN = []


def mutan(nama, gate, target, old, new, catatan):
    MUTAN.append(dict(nama=nama, gate=gate, target=target, old=old, new=new, catatan=catatan))


mutan(
    "K3: blok verify selalu dianggap ada (kembali ke substring)",
    "k_validate_gate", "validate",
    """    if "verify" not in d:
        return False
    return d["verify"] is not False""",
    "    return True  # mutan: semua template dianggap punya verify",
    "template tanpa verify lolos validasi → gate wajib gagal",
)

mutan(
    "K4: loader validator memuat .bak kembali",
    "k_validate_gate", "validate",
    '        if p.name.startswith(".") or ".bak" in p.name:',
    '        if False:',
    "template karantina (.bak) bisa dipakai sebagai template hidup → gate wajib gagal",
)

mutan(
    "K: epoch dibuang dari token (revoke jadi hiasan)",
    "j_auth_gate", "epoch",
    "const msg = epoch ? `at:${pin}:${epoch}` : `at:${pin}`;",
    "const msg = `at:${pin}`;",
    "tanpa epoch, tombol Keluar semua sesi tidak mencabut apa pun → gate wajib gagal",
)

mutan(
    "K2: route revoke dijadikan publik",
    "j_auth_gate", "proxy",
    'const PUBLIC = ["/login", "/api/login", "/api/health"];',
    'const PUBLIC = ["/login", "/api/login", "/api/health", "/api/auth/revoke"];',
    "siapa pun bisa logout-kan operator (DoS) → gate wajib gagal",
)

mutan(
    "J: whitelist initData dilonggarkan (!allowed)",
    "j_auth_gate", "proxy",
    "if (v.ok && v.userId && allowed && v.userId === allowed)",
    "if (v.ok && v.userId && (!allowed || v.userId === allowed))",
    "fail-open whitelist = semua akun Telegram masuk → gate auth wajib menangkap",
)

mutan(
    "J: cek umur initData dibuang",
    "j_auth_gate", "auth",
    "if (maxAgeSeconds > 0 && (age > maxAgeSeconds || age < -300)) return { ok: false, userId: null };",
    "/* mutan: cek umur dibuang */",
    "initData lama bisa di-replay → gate auth wajib menangkap",
)

mutan(
    "B: normalisasi SQL dibuang dari route.ts",
    "b_timestamp", "route",
    """    WHEN INSTR(${col}, 'T') > 0 THEN
      strftime('%Y-%m-%dT%H:%M:%fZ', replace(substr(${col}, 1, 19), ' ', 'T'))
    ELSE
      strftime('%Y-%m-%dT%H:%M:%fZ', substr(${col}, 1, 19))
  END`;""",
    """    ELSE ${col}
  END`;""",
    "gate harus membaca route.ts, bukan salinan SQL di dalam gate",
)

mutan(
    "C: MAX_AGE_MIN poll 15 → 9999",
    "c_job_health", "hat_common",
    '"poll": 15,        # cron 5m',
    '"poll": 9999,      # MUTASI',
    "ambang basi dinaikkan → job mati tak terdeteksi",
)

mutan(
    "D: parse_ts mengembalikan naive",
    "d_parse_ts", "hat_common",
    "    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)",
    "    return ts  # MUTASI",
    "timestamp tanpa zona → perbandingan umur meleset",
)

mutan(
    "E: /sw.js dihapus dari allowlist proxy",
    "e_proxy", "proxy",
    '  "/sw.js",\n',
    "",
    "gate harus memeriksa SUMBER, bukan hanya service live",
)

mutan(
    "F: semua check heartbeat dimatikan",
    "f_heartbeat", "heartbeat",
    "    for f in (check_service, check_health, check_db, check_jobs, check_exec, check_botpoll, check_llm, check_disk, check_build):",
    "    for f in ():  # MUTASI",
    "heartbeat selalu sunyi → gate harus menguji arah ALARM juga",
)

mutan(
    "F: heartbeat mengabaikan HAT_DB (menulis ke produksi)",
    "f_heartbeat", "heartbeat",
    'DB = os.environ.get("HAT_DB") or f"{PROJECT}/data/airdrop.db"',
    'DB = f"{PROJECT}/data/airdrop.db"  # MUTASI',
    "gate harus membuktikan state produksi tidak berubah",
)

mutan(
    "G: digest --dry menandai sehat",
    "g_digest_dry", "digest",
    """    if dry or os.environ.get("HAT_DIGEST_DRY") == "1":
        print(TEXT)
        return 0""",
    """    if dry or os.environ.get("HAT_DIGEST_DRY") == "1":
        print(TEXT)
        try:
            w = sqlite3.connect(DB, timeout=10)
            w.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('job_ok:digest',?)",
                      (datetime.now(timezone.utc).isoformat(),))
            w.commit(); w.close()
        except Exception: pass
        return 0""",
    "dry-run yang menandai sehat membuat job mati terlihat hidup",
)

mutan(
    "E2: /sw.js hanya DIKOMENTARI (teks masih ada)",
    "e_proxy", "proxy",
    '  "/sw.js",\n',
    '  // "/sw.js",  MUTASI\n',
    "gate lama mencocokkan string mentah → komentar dihitung sebagai 'ada'",
)

mutan(
    "C2: ambang job `sync` dihapus dari MAX_AGE_MIN",
    "c_job_health", "hat_common",
    '    "sync": 400,              # hat-sync: cron 0 */6 * * * (6 jam) → 2-3x interval\n',
    "",
    "job yang hilang dari tabel ambang berhenti diawasi tanpa satu assertion gagal",
)

mutan(
    "H2: drift pada cron-project-sync.py (job hat-cron-sync)",
    "h_drift", "cronsync",
    "",
    "# MUTASI-DRIFT-CRONSYNC",
    "cakupan gate harus dari jadwal cron nyata, bukan glob nama file",
)

mutan(
    "I: check_build kembali ke mtime saja (tanpa sidik isi)",
    "i_build_stale", "heartbeat",
    "            v = _in_build(project, _literals(f))",
    "            v = True  # MUTASI: percaya mtime",
    "gate I harus menangkap regresi ke perbandingan mtime",
)

mutan(
    "I2: sidik hanya 3 literal PERTAMA (perubahan di ekor tak terlihat)",
    "i_build_stale", "heartbeat",
    "    idx = sorted({int(i * (len(uniq) - 1) / (n - 1)) for i in range(n)})",
    "    idx = list(range(n))  # MUTASI: n pertama saja",
    "sampling harus tersebar, bukan n pertama",
)

mutan(
    "H: satu baris drift di hat-enrich",
    "h_drift", "enrich",
    "",
    "# MUTASI-DRIFT",
    "gate harus mencakup SEMUA skrip cron, bukan 5 file pilihan",
)


def main() -> int:
    if "--restore" in sys.argv:
        gagal = restore_all()
        if LOCK.exists():
            LOCK.unlink()
        print("RESTORE:", "OK" if not gagal else f"MASALAH {gagal}")
        return 1 if gagal else 0

    if LOCK.exists():
        print(f"DITOLAK — lock ada ({LOCK}).")
        print("Run lain sedang memutasi file produksi. Tunggu selesai, atau hapus lock kalau prosesnya mati.")
        return 5
    LOCK.write_text(str(__import__("os").getpid()))
    try:
        return badan()
    finally:
        if LOCK.exists():
            LOCK.unlink()


def badan() -> int:
    print("=== UJI MUTASI GATE F0 ===")
    sums = backup_all()
    print(f"backup {len(sums)} target → {BACKUP}\n")

    hasil = []
    mutated_now: dict = {}
    try:
        for m in MUTAN:
            path = TARGETS[m["target"]]
            print(f"▸ {m['nama']}")
            if not suntik(path, m["old"], m["new"]):
                hasil.append((m["nama"], None, "anchor gagal"))
                continue
            # catat isi persis yang SAYA tulis — dasar restore bersyarat
            mutated_now[m["target"]] = path.read_text()
            lulus = run_gate(m["gate"])
            # pulihkan segera supaya mutan berikutnya tidak menumpuk
            masalah = restore_all(sums, mutated_now)
            mutated_now.pop(m["target"], None)
            if any(x.startswith("asing:") for x in masalah):
                # Berhenti TOTAL. Melanjutkan berarti mutan berikutnya menimpa
                # lagi file yang sedang diedit orang lain — tiap kali kita
                # menyimpan salinan, tapi pekerjaan dia tetap tidak pernah masuk.
                print("\nBERHENTI — ada penulis lain pada file produksi. "
                      "Sisa mutan TIDAK dijalankan; hasil di atas tidak lengkap.")
                return 4
            verdict = "LOLOS (gate hampa)" if lulus else "TERTANGKAP"
            hasil.append((m["nama"], not lulus, verdict))
            print(f"    → {verdict}")
    finally:
        masalah = restore_all(sums, mutated_now)
        print(f"\nrestore: {'OK — semua target kembali ke md5 awal' if not masalah else f'MASALAH {masalah}'}")

    print()
    tertangkap = sum(1 for _, ok, _ in hasil if ok is True)
    hampa = [n for n, ok, _ in hasil if ok is False]
    rusak = [n for n, ok, _ in hasil if ok is None]
    for n, ok, v in hasil:
        print(f"  {'✓' if ok else '✗'} {n} — {v}")
    print()
    if hampa or rusak:
        print(f"VERDICT: GAGAL ({tertangkap}/{len(hasil)} tertangkap)")
        for n in hampa:
            print(f"  - HAMPA: {n}")
        for n in rusak:
            print(f"  - TAK TERUJI: {n}")
        return 1
    print(f"VERDICT: LULUS — {tertangkap}/{len(hasil)} mutan tertangkap")
    return 0


if __name__ == "__main__":
    sys.exit(main())
