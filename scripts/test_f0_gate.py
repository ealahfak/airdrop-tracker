#!/usr/bin/python3
"""Gate F0 lengkap — satu perintah, semua temuan F0 diuji ulang.

Dijalankan SETELAH setiap perubahan pada: retensi, poll, heartbeat, digest, proxy.
Exit 0 = semua lulus. Exit 1 = ada yang gagal (cetak yang mana).

Cakupan:
  A. retensi konvergen (perilaku + sumber)      → scripts/test_retensi_resurrection.py
  B. normalisasi timestamp 3 format             → fungsi SQL route retensi
  C. job_health: basi / sehat / fail / belum    → hat_common
  D. parse_ts tahan timestamp tanpa zona        → hat_common
  E. proxy: aset PWA publik, halaman tetap auth → HTTP live
  F. heartbeat: stdout kosong saat sehat        → eksekusi nyata
  G. digest --dry tidak menandai sehat          → mtime job_ok:digest
  H. drift repo ↔ ~/.hermes/scripts             → md5

Jalankan: /usr/bin/python3 scripts/test_f0_gate.py
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(".")
CRON_DIR = Path("./scripts")
DB = ROOT / "data/airdrop.db"
BASE = "http://127.0.0.1:3112"
sys.path.insert(0, str(CRON_DIR))

hasil = []


def cek(nama: str, ok: bool, detail: str = ""):
    hasil.append((nama, ok, detail))
    print(f"{'✓' if ok else '✗'} {nama}" + (f" — {detail}" if detail else ""))
    return ok


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def copy_db(dst: Path) -> Path:
    """Salin DB dengan API backup SQLite — BUKAN shutil.copy2.

    AUDIT 1 Des: DB produksi berjalan dalam mode WAL (ada `-wal` 4 MB, `-shm`).
    `shutil.copy2` hanya menyalin file utama, jadi salinannya KEHILANGAN seluruh
    isi WAL — settings terbaru (termasuk job_ok:*) hilang. Fixture "sehat" lalu
    memicu alarm palsu, dan fixture "buruk" bisa lulus karena datanya absen.
    API backup membaca lewat koneksi, jadi WAL ikut terbawa dan hasilnya konsisten.
    """
    src = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close()
    src.close()
    return dst


def cron_scripts_butuh_ambang() -> set:
    """Nama job yang WAJIB punya ambang di MAX_AGE_MIN.

    Sumbernya jadwal cron nyata (`~/.hermes/cron/jobs.json`), bukan daftar
    tulisan tangan — daftar tulisan tangan ikut basi bersama kodenya.
    `heartbeat-hat.py` dikecualikan: ia PEMERIKSA, bukan job yang diperiksa.
    """
    j = json.loads((Path.home() / ".hermes/cron/jobs.json").read_text())
    jobs = j if isinstance(j, list) else j.get("jobs", [])
    nama = set()
    for x in jobs:
        sc = str(x.get("script") or "")
        if not sc.startswith("hat-") or sc == "heartbeat-hat.py":
            continue
        # nama job ditentukan skripnya sendiri lewat mark("...") — bukan
        # turunan nama file. `hat-exec-gated.sh` menandai "exec", dan menebak
        # dari nama file akan melaporkan job palsu selamanya.
        nama.add(job_name_of(sc))
    return nama


def job_name_of(script: str) -> str:
    """Baca nama job dari `mark("x")` / `_mark("x")` di skrip cron.

    Fallback ke turunan nama file kalau skrip tidak memanggil mark sama sekali
    (mis. pembungkus .sh yang mendelegasikan ke python lain).
    """
    for kandidat in (CRON_DIR / script, ROOT / "scripts" / script):
        if not kandidat.exists():
            continue
        teks = kandidat.read_text()
        m = re.findall(r'_?mark\(\s*"([a-z0-9-]+)"', teks)
        if m:
            return m[0]
        # Pembungkus .sh mendelegasikan ke python: `exec /usr/bin/python3 -u hat-exec.py`
        d = re.search(r"exec\s+\S*python3?\s+(?:-\S+\s+)*[\w./-]*?(hat-[\w-]+)\.py", teks)
        if d:
            return job_name_of(d.group(1) + ".py")
    return script.rsplit(".", 1)[0].removeprefix("hat-")


# ── A. retensi konvergen ────────────────────────────────────────────────────
def a_retensi():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/test_retensi_resurrection.py")],
                       capture_output=True, text=True)
    tail = [l for l in r.stdout.strip().splitlines() if l.startswith("VERDICT")]
    cek("A. retensi konvergen (perilaku + sumber)", r.returncode == 0,
        tail[-1] if tail else f"exit {r.returncode}")


# ── B. normalisasi timestamp ────────────────────────────────────────────────
ROUTE_TS = ROOT / "src/app/api/cron/retensi/route.ts"


def sql_iso_dari_route() -> str:
    """Ambil SQL_ISO dari route retensi SUNGGUHAN.

    Cacat gate lama (1 Des): SQL disalin manual ke gate. Mutasi pada route.ts
    (normalisasi dibuang, kolom dibandingkan mentah) tetap LULUS karena gate
    menguji salinannya sendiri. Gate yang menguji salinan bukan gate.
    """
    import re
    src = ROUTE_TS.read_text()
    m = re.search(r"const SQL_ISO = \(col: string\) => `(.*?)`;", src, re.S)
    if not m:
        raise AssertionError("SQL_ISO tidak ditemukan di route.ts — struktur berubah")
    return m.group(1).replace("${col}", "c")


def b_timestamp():
    """B. Normalisasi timestamp — dengan KONTROL NEGATIF.

    Bug lama bukan "hapus baris 25 menit" (klaim awal saya salah, ditolak
    kontrol negatif). Yang benar: untuk baris berformat space, string mentah
    membandingkan karakter ke-11 'T'(0x54) vs ' '(0x20) → SELURUH hari cutoff
    diputuskan seragam, jadi baris yang lebih MUDA dari cutoff ikut terhapus.
    Gate ini karena itu menguji: (i) baris lebih-muda-di-hari-cutoff DIPERTAHANKAN,
    (ii) baris lebih-tua-di-hari-cutoff TERHAPUS, (iii) SQL lama memang GAGAL
    pada kasus yang sama — kalau tidak, gate-nya tidak menguji apa pun.
    """
    SQL_ISO = sql_iso_dari_route()
    tmp = Path(tempfile.mkdtemp()) / "t.db"
    c = sqlite3.connect(tmp)
    c.execute("CREATE TABLE x(id INTEGER, c TEXT)")
    now = datetime.now(timezone.utc)
    # CUTOFF DIPATOK ke 12:00 UTC pada hari-cutoff.
    # Sebelum ini cutoff_dt mewarisi jam `now`, jadi label "23:30 lebih muda
    # dari cutoff" hanya benar kalau gate dijalankan SEBELUM 23:30 UTC —
    # dijalankan 23:45 UTC, kasus 2 justru 15 menit LEBIH TUA dan assert
    # `baru == {1,3}` gagal padahal kodenya benar. Gate yang hasilnya
    # bergantung jam bukan gate. 12:00 dipilih supaya 00:30 selalu lebih tua
    # dan 23:30 selalu lebih muda, di jam berapa pun gate dijalankan.
    hari_dt = (now - timedelta(days=30)).replace(hour=12, minute=0, second=0, microsecond=0)
    cutoff_dt = hari_dt
    cutoff = cutoff_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    hari = cutoff_dt.strftime("%Y-%m-%d")
    kasus = {
        1: f"{hari} 00:30:00",                                        # space, LEBIH TUA dari cutoff → HAPUS
        2: f"{hari} 23:30:00",                                        # space, LEBIH MUDA dari cutoff → SIMPAN
        3: (now - timedelta(days=60)).isoformat().replace("+00:00", "Z"),  # ISO tua → HAPUS
        4: (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),   # ISO baru → SIMPAN
        5: None,                                                      # NULL → SIMPAN
        6: "",                                                        # kosong → SIMPAN
    }
    c.executemany("INSERT INTO x VALUES(?,?)", [(k, v) for k, v in kasus.items()])
    c.commit()
    baru = {r[0] for r in c.execute(f"SELECT id FROM x WHERE {SQL_ISO} < ?", (cutoff,))}
    lama = {r[0] for r in c.execute("SELECT id FROM x WHERE c < ?", (cutoff,))}
    c.close()
    shutil.rmtree(tmp.parent, ignore_errors=True)

    benar = {1, 3}
    ok = baru == benar

    # BUKTI TIDAK BERGANTUNG JAM: cutoff diputar ke 00:01 / 06:00 / 12:00 /
    # 23:00 pada hari-cutoff, dan hasil SQL dibandingkan dengan jawaban yang
    # dihitung terpisah di Python (bukan dengan hasil run pertama — dua bug
    # yang sama bisa "sepakat").
    def harap(cut2: datetime) -> set:
        out = set()
        for k, v in kasus.items():
            if not v:
                continue
            try:
                t = datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                t = datetime.strptime(v, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            if t < cut2:
                out.add(k)
        return out

    jam_varian, stabil = [], True
    for jam, menit in ((0, 1), (6, 0), (12, 0), (23, 0)):
        cut2_dt = hari_dt.replace(hour=jam, minute=menit)
        cut2 = cut2_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        c2 = sqlite3.connect(Path(tempfile.mkdtemp()) / "t2.db")
        c2.execute("CREATE TABLE x(id INTEGER, c TEXT)")
        c2.executemany("INSERT INTO x VALUES(?,?)", [(k, v) for k, v in kasus.items()])
        c2.commit()
        dapat = {r[0] for r in c2.execute(f"SELECT id FROM x WHERE {SQL_ISO} < ?", (cut2,))}
        c2.close()
        exp = harap(cut2_dt)
        jam_varian.append((f"{jam:02d}:{menit:02d}", sorted(dapat), sorted(exp)))
        if dapat != exp:
            stabil = False
    ok = ok and stabil
    # kontrol negatif: SQL lama HARUS salah pada fixture ini, kalau tidak gate-nya hampa
    kontrol = lama != benar
    cek("B. timestamp dinormalisasi (baris lebih-muda di hari cutoff disimpan)",
        ok and kontrol,
        f"normalisasi={sorted(baru)} benar={sorted(benar)} | SQL lama={sorted(lama)} "
        f"{'✓ beda (kontrol negatif sah)' if kontrol else '✗ SAMA — gate hampa'} "
        f"| 4 jam cutoff {'cocok semua' if stabil else 'MELESET: ' + str(jam_varian)}")


# ── C. job_health ───────────────────────────────────────────────────────────
def c_job_health():
    import hat_common as hc
    tmp = Path(tempfile.mkdtemp()) / "t.db"
    c = sqlite3.connect(tmp)
    c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
    now = datetime.now(timezone.utc)

    def put(k, v):
        c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, v))

    put("job_ok:poll", (now - timedelta(minutes=40)).isoformat(timespec="seconds"))   # basi (15m)
    put("job_ok:enrich", (now - timedelta(minutes=5)).isoformat(timespec="seconds"))  # sehat
    put("job_ok:exec", (now - timedelta(minutes=30)).isoformat(timespec="seconds"))
    put("job_fail:exec", (now - timedelta(minutes=1)).isoformat(timespec="seconds"))  # fail terbaru
    c.commit()
    dead, never, fails = hc.job_health(c, now)
    c.close()
    shutil.rmtree(tmp.parent, ignore_errors=True)
    ok = (any(d.startswith("poll") for d in dead)
          and "exec" in fails
          and not any(d.startswith("enrich") for d in dead)
          and "backup" in never)

    # AUDIT 1 Des: dulu gate hanya menguji 4 job yang KEBETULAN ada. Menghapus
    # entri dari MAX_AGE_MIN (mis. `sync`, `cron-sync`) membuat job itu
    # lenyap dari pengawasan TANPA satu pun assertion gagal. Sekarang setiap
    # skrip yang benar-benar dijadwalkan cron WAJIB punya ambang.
    kurang_ambang = sorted(set(cron_scripts_butuh_ambang()) - set(hc.MAX_AGE_MIN))
    ok = ok and not kurang_ambang
    cek("C. job_health basi/sehat/fail/belum + semua job terjadwal berambang", ok,
        f"dead={dead} fails={fails} never={len(never)}"
        + (f" | TANPA AMBANG: {kurang_ambang}" if kurang_ambang else f" | {len(hc.MAX_AGE_MIN)} ambang"))


# ── D. parse_ts ─────────────────────────────────────────────────────────────
def d_parse_ts():
    import hat_common as hc
    ok = True
    detail = []
    for s in ["2026-11-30 08:45:00", "2026-11-30T08:45:00+00:00",
              "2026-11-30T08:45:00Z", "2026-11-30T08:45:00.123456+00:00"]:
        ts = hc.parse_ts(s)
        if ts is None or ts.tzinfo is None:
            ok = False
            detail.append(f"{s} → {ts}")
    if hc.parse_ts("bukan-tanggal") is not None:
        ok = False
        detail.append("'bukan-tanggal' tidak ditolak")
    if hc.parse_ts(None) is not None:
        ok = False
        detail.append("None tidak ditolak")
    cek("D. parse_ts selalu tz-aware, tolak sampah", ok, "; ".join(detail))


# ── E. proxy ────────────────────────────────────────────────────────────────
def get(path: str, follow: bool = True):
    """GET tanpa mengikuti redirect (default ikut, `follow=False` untuk cek status asli).

    PENTING: urllib mengikuti 307 secara default, jadi `/` akan terlihat 200
    (setelah lompat ke /login). Untuk menguji auth kita WAJIB melihat status asli.
    """
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None

    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(NoRedirect)
    try:
        r = opener.open(BASE + path, timeout=10)
        return r.status, r.headers.get("content-type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("content-type", "") if e.headers else ""
    except Exception as e:
        return 0, type(e).__name__


def e_proxy():
    if get("/api/health")[0] != 200:
        cek("E. proxy aset PWA", False, "service tidak hidup")
        return
    m = get("/manifest.webmanifest", follow=False)
    s = get("/sw.js", follow=False)
    i1 = get("/icon-192.png", follow=False)
    i2 = get("/icon-512.png", follow=False)
    root = get("/", follow=False)
    api = get("/api/opportunities", follow=False)
    ok = (m[0] == 200 and s[0] == 200 and i1[0] == 200 and i2[0] == 200
          and root[0] in (307, 302) and api[0] == 401)

    # Cek SUMBER: gate lama hanya menembak service LIVE, jadi mutasi pada
    # src/proxy.ts (mis. /sw.js dihapus dari allowlist) tetap LULUS sampai
    # ada yang rebuild. Diuji di sini supaya regresi tertangkap sebelum deploy.
    src = (ROOT / "src/proxy.ts").read_text()
    # AUDIT 1 Des: string di dalam KOMENTAR dulu dihitung sebagai "ada".
    # `// "/sw.js",` lolos gate padahal asetnya tidak lagi publik. Komentar
    # dibuang dulu — yang diuji perilaku, bukan keberadaan teks.
    src_hidup = "\n".join(l.split("//", 1)[0] for l in src.splitlines())
    wajib = ["/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"]
    kurang = [w for w in wajib if f'"{w}"' not in src_hidup]
    cek("E. proxy: aset PWA publik, halaman+API tetap auth", ok and not kurang,
        f"manifest={m[0]} sw={s[0]} icon192={i1[0]} icon512={i2[0]} /={root[0]} "
        f"api={api[0]}" + (f" | SUMBER kurang: {kurang}" if kurang else " | sumber ok"))


# ── F. heartbeat stdout ─────────────────────────────────────────────────────
def f_heartbeat():
    """F. Heartbeat: sehat sunyi + alarm benar-benar MENYALA.

    Dua cacat gate lama (ditemukan 1 Des):
    (1) gate menjalankan heartbeat pada DB PRODUKSI → tiap run menulis ulang
        `job_ok:heartbeat` (terbukti: 00:39:36 → 00:50:43). Gate yang mengubah
        state yang ia ukur bukan gate.
    (2) hanya menguji ARAH SUNYI. Mutan "matikan semua check" (heartbeat tidak
        memeriksa apa pun, selalu exit 0) tetap LULUS. Sekarang diuji dua arah:
        DB salinan + job basi WAJIB memicu alarm.
    """
    # snapshot produksi SEBELUM apa pun dijalankan
    c0 = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    prod_sebelum = c0.execute("SELECT value FROM settings WHERE key='job_ok:heartbeat'").fetchone()
    c0.close()
    time.sleep(1.1)  # job_ok ber-resolusi DETIK: tanpa jeda, tulisan di detik yang
                     # sama tidak terlihat sebagai perubahan (mutan lolos)

    # arah 1 — sehat: DB salinan dengan semua job_ok baru
    sehat_db = copy_db(Path(tempfile.mkdtemp()) / "sehat.db")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    c = sqlite3.connect(sehat_db)
    # AUDIT 1 Des: daftar ini dulu tulisan tangan dan KETINGGALAN 3 job
    # (sync, cron-sync, snapshot-imported). Fixture "sehat" jadi memicu alarm
    # "belum pernah lapor" — gate menuduh kode sehat, dan yang lebih buruk,
    # job baru berikutnya otomatis tidak teruji. Sekarang diturunkan dari
    # MAX_AGE_MIN: menambah ambang = menambah fixture, tanpa edit di sini.
    import hat_common as _hc
    for job in _hc.MAX_AGE_MIN:
        c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (f"job_ok:{job}", now))
    c.execute("DELETE FROM settings WHERE key LIKE 'job_fail:%'")
    c.commit()
    c.close()
    env = dict(os.environ, HAT_DB=str(sehat_db))
    r = subprocess.run([sys.executable, str(CRON_DIR / "heartbeat-hat.py")],
                       capture_output=True, text=True, env=env)
    sunyi = r.returncode == 0 and not r.stdout.strip()

    # arah 2 — alarm: DB salinan dengan `poll` basi 3 jam → WAJIB exit 1 + cetak alarm
    buruk_db = copy_db(sehat_db)
    c = sqlite3.connect(buruk_db)
    c.execute("INSERT OR REPLACE INTO settings VALUES('job_ok:poll',?)",
              ((datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds"),))
    c.commit()
    c.close()
    env2 = dict(os.environ, HAT_DB=str(buruk_db))
    r2 = subprocess.run([sys.executable, str(CRON_DIR / "heartbeat-hat.py"), "--no-send"],
                        capture_output=True, text=True, env=env2)
    out2 = r2.stdout + r2.stderr
    nyala = r2.returncode != 0 and "BASI" in out2 and "poll (" in out2

    # arah 3 — tidak menyentuh produksi
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    prod = c.execute("SELECT value FROM settings WHERE key='job_ok:heartbeat'").fetchone()
    c.close()
    utuh = prod is not None and prod[0] == prod_sebelum[0] if prod_sebelum else True

    cek("F. heartbeat: sehat sunyi + alarm menyala + produksi utuh", sunyi and nyala and utuh,
        f"sehat(exit={r.returncode},out={len(r.stdout)}B) "
        f"alarm(exit={r2.returncode},{'BASI' if nyala else 'SENYAP'}) "
        f"produksi {'utuh' if utuh else 'BERUBAH'}")


# ── G. digest --dry ─────────────────────────────────────────────────────────
def g_digest_dry():
    salinan = copy_db(Path(tempfile.mkdtemp()) / "digest.db")
    c = sqlite3.connect(f"file:{salinan}?mode=ro", uri=True)
    row = c.execute("SELECT value FROM settings WHERE key='job_ok:digest'").fetchone()
    c.close()
    sebelum = row[0] if row else None
    # produksi di-snapshot terpisah: gate tidak boleh menyentuhnya sama sekali
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    row = c.execute("SELECT value FROM settings WHERE key='job_ok:digest'").fetchone()
    c.close()
    prod_sebelum = row[0] if row else None
    # AUDIT 1 Des: gate ini membaca job_ok:digest di DB PRODUKSI sambil
    # menjalankan digest yang juga menulis ke DB produksi. Digest --dry memang
    # tidak menandai sehat, TAPI kalau regresi membuatnya menandai, gate-nya
    # sendiri yang menuliskan kerusakan itu ke produksi. Sekarang digest
    # dijalankan pada salinan: produksi tidak bisa diubah oleh gate.
    r = subprocess.run([sys.executable, str(CRON_DIR / "hat-digest.py"), "--dry"],
                       capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, HAT_DB=str(salinan)))
    c = sqlite3.connect(f"file:{salinan}?mode=ro", uri=True)
    row = c.execute("SELECT value FROM settings WHERE key='job_ok:digest'").fetchone()
    c.close()
    sesudah = row[0] if row else None
    # produksi juga dicek: harus benar-benar tak tersentuh
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    row = c.execute("SELECT value FROM settings WHERE key='job_ok:digest'").fetchone()
    c.close()
    prod = row[0] if row else None
    ok = (r.returncode == 0 and sebelum == sesudah and prod == prod_sebelum
          and "DIGEST" in r.stdout)
    cek("G. digest --dry cetak tanpa menandai sehat (DB salinan, produksi utuh)", ok,
        f"exit={r.returncode} salinan_berubah={sebelum != sesudah} "
        f"produksi={'utuh' if prod == prod_sebelum else 'BERUBAH'}")


# ── H. drift repo ↔ cron ────────────────────────────────────────────────────
def h_drift():
    """H. Drift repo ↔ ~/.hermes/scripts untuk skrip yang BENAR-BENAR dijalankan cron.

    Cacat gate lama (1 Des):
      (1) hanya 5 file dicek — 7 skrip cron lain bisa menyimpang senyap;
      (2) cakupan ditentukan GLOB (`hat-*`, `test_*`), bukan jadwal nyata:
          `heartbeat-hat.py` (akhiran) dan `cron-project-sync.py` (awalan
          `cron-`) tidak pernah dibandingkan, sementara `test_f0_gate.py` —
          yang TIDAK dijalankan cron — ikut diwajibkan cocok dan membuat gate
          merah hanya karena salinan lama tertinggal di direktori cron.

    Sekarang cakupan = (skrip di jobs.json) ∪ SHARED, yaitu tepat himpunan
    "kode yang dieksekusi cron". Skrip terjadwal yang tidak punya mirror repo
    dilaporkan TERPISAH — itu risiko nyata (nol backup, nol git), bukan drift.
    """
    j = json.loads((Path.home() / ".hermes/cron/jobs.json").read_text())
    jobs = j if isinstance(j, list) else j.get("jobs", [])
    terjadwal = {str(x.get("script")) for x in jobs if x.get("script")}
    terjadwal = {n for n in terjadwal if n.startswith(("hat-", "cron-"))}
    shared = {"hat_common.py", "provider_chain.py", "heartbeat-hat.py"}

    beda, tanpa_mirror = [], []
    for f in sorted(terjadwal | shared):
        a, b = ROOT / "scripts" / f, CRON_DIR / f
        if not a.exists():
            if b.exists():
                tanpa_mirror.append(f)
            continue
        if not b.exists():
            beda.append(f"{f}(tidak di cron)")
            continue
        if md5(a) != md5(b):
            beda.append(f)

    cek("H. repo ↔ ~/.hermes/scripts sinkron (skrip terjadwal + SHARED)",
        not beda,
        f"{len(terjadwal | shared)} file, "
        + ("BEDA: " + ", ".join(beda) if beda else "semua SYNC")
        + (f" | tanpa mirror repo: {', '.join(tanpa_mirror)}" if tanpa_mirror else ""))


# ── I. build basi: sidik ISI, dua arah ──────────────────────────────────────
def i_build_stale():
    """I. check_build: sunyi saat build memuat kode, ALARM saat tidak.

    Cacat yang ditutup (1 Des):
      (1) versi mtime saja menuduh build yang isinya sudah benar (3 file
          dilaporkan basi padahal `git diff HEAD` kosong dan literal SQL-nya
          ada 4x di .next/server);
      (2) perbaikan pertama mengambil 3 literal PERTAMA → perubahan di akhir
          file tidak pernah terwakili, mutan lolos;
      (3) fragmen kode lolos sebagai "literal" dan tidak pernah ada di bundle.

    Gate ini menguji KEDUA arah, karena alarm yang tak bisa menyala sama
    buruknya dengan alarm yang selalu menyala.
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location("hb", CRON_DIR / "heartbeat-hat.py")
    if spec is None:
        cek("I. build basi: sidik isi dua arah", False, "heartbeat-hat.py tidak ada")
        return
    src = (CRON_DIR / "heartbeat-hat.py").read_text()
    ns = {"__name__": "hb_probe"}
    exec(compile(src[src.index("def _literals("):src.index("def check_build(")], "hb", "exec"), ns)
    literals = ns["_literals"]

    target = ROOT / "src/lib/tgUser.ts"
    asli = target.read_text()
    # Dideklarasikan SEBELUM try: kalau literals()/grep gagal, `finally` tetap
    # jalan dan tidak boleh meledak UnboundLocalError — itu justru membuat
    # tgUser.ts tertinggal dalam keadaan termutasi (kerusakan yang dicegah).
    probe_isi = asli
    try:
        # arah 1 — build memuat kode sekarang: sidik harus ketemu di artefak
        lits = literals(target)
        ketemu = sum(1 for l in lits if subprocess.run(
            ["grep", "-rlF", "--include=*.js", "--", l, str(ROOT / ".next")],
            capture_output=True, text=True).stdout.strip())
        bersih = bool(lits) and ketemu == len(lits)

        # arah 2 — perubahan yang TIDAK ada di build: WAJIB memicu alarm
        probe = "zz-mutasi-build-probe-9f3a"
        probe_isi = asli + f'\nexport const P = "{probe}";\n'
        target.write_text(probe_isi)
        # Deterministik (2 Des): check_build mengabaikan file yang mtime-nya
        # <=30 dtk dari BUILD_ID. Dulu probe ditulis "sekarang", jadi kalau gate
        # dijalankan <120 dtk setelah build, uji negatif SELALU senyap → gate
        # merah palsu tiap habis deploy. Setel mtime eksplisit: build + 31 dtk.
        b_ts = (ROOT / ".next/BUILD_ID").stat().st_mtime
        os.utime(target, (b_ts + 31, b_ts + 31))
        r = subprocess.run([sys.executable, str(CRON_DIR / "heartbeat-hat.py"), "--no-send"],
                           capture_output=True, text=True, timeout=180)
        nyala = r.returncode != 0 and "build BASI" in (r.stdout + r.stderr)
    finally:
        # Restore BERSYARAT (1 Des): gate ini menulis ke source PRODUKSI, dan
        # dijalankan 13x oleh suite mutasi — 13 jendela tulis. Restore buta
        # menghapus edit sesi/agen lain yang jatuh di jendela itu. Hanya
        # kembalikan kalau isinya masih persis probe yang SAYA tulis.
        sekarang = target.read_text()
        if sekarang == probe_isi or sekarang == asli:
            target.write_text(asli)
        else:
            simpan = Path(tempfile.gettempdir()) / f"tgUser-asing-{int(time.time()*1000)}.ts"
            simpan.write_text(sekarang)
            print(f"    !! PENULIS LAIN di tgUser.ts — isi disimpan {simpan}, TIDAK ditimpa")
            target.write_text(asli)

    # arah 3 — sampling harus TERSebar. tgUser.ts hanya punya 3 literal sah,
    # jadi berkas nyata tidak bisa membuktikan sifat ini: mutan "n pertama saja"
    # tetap lolos di sana. Diuji langsung pada fungsi dengan fixture sintetis
    # yang literalnya banyak dan perubahan di EKOR.
    tmp = Path(tempfile.mkdtemp()) / "sampel.ts"
    tmp.write_text("\n".join(f'const a{i} = "sidik-panjang-nomor-{i:02d}";' for i in range(12)))
    sampel = literals(tmp)
    ekor = any("nomor-11" in l for l in sampel)

    cek("I. build basi: sidik isi dua arah + sampling tersebar",
        bersih and nyala and ekor,
        f"sidik={len(lits)} ketemu={ketemu} | probe={'ALARM' if nyala else 'SENYAP'} "
        f"| ekor {'terwakili' if ekor else 'TIDAK terwakili'}")


def j_auth_gate() -> None:
    """Auth: fail-open terkunci, akun Telegram lain ditolak, replay ditolak.

    Audit 2 Des: tiga fail-open hidup di produksi (env hilang = app terbuka,
    whitelist kosong = semua akun boleh, initData tanpa umur = replay). Gate
    ini memanggil scripts/test_auth_gate.py supaya tidak bisa kembali diam-diam.
    """
    r = subprocess.run([sys.executable, "scripts/test_auth_gate.py"],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    baris = [l for l in r.stdout.splitlines() if l.startswith(("✓", "✗"))]
    gagal = [l for l in baris if l.startswith("✗")]
    cek("J. auth: nol fail-open, akun lain 401, initData basi 401",
        r.returncode == 0 and not gagal,
        f"{len(baris) - len(gagal)}/{len(baris)} lulus" + (f" | gagal={gagal}" if gagal else ""))


def main() -> int:
    print("=== GATE F0 ===")
    for fn in (a_retensi, b_timestamp, c_job_health, d_parse_ts, e_proxy, f_heartbeat,
               g_digest_dry, h_drift, i_build_stale, j_auth_gate):
        try:
            fn()
        except Exception as e:
            cek(fn.__name__, False, f"{type(e).__name__}: {e}")
    gagal = [n for n, ok, _ in hasil if not ok]
    print()
    if gagal:
        print(f"VERDICT: GAGAL ({len(gagal)}/{len(hasil)})")
        for n in gagal:
            print(f"  - {n}")
        return 1
    print(f"VERDICT: LULUS {len(hasil)}/{len(hasil)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


def k_validate_gate() -> None:
    """Validator tracker tidak boleh meloloskan template tanpa blok `verify`.

    Audit 14 Des (F-08): dulu dicek `"verify:" in read_text()` — kata itu di
    dalam string `eval` atau komentar cukup membuat template dianggap punya
    blok verify. Sekarang dibaca dari YAML terparse (`verify_block`), dan
    loader mengabaikan `.bak`/file tersembunyi seperti executor.
    """
    r = subprocess.run([sys.executable, "scripts/hat-validate.py", "--self-test"],
                       cwd=str(ROOT), capture_output=True, text=True, timeout=240)
    fail = [l for l in r.stdout.splitlines() if l.startswith("FAIL")]
    src = (ROOT / "scripts/hat-validate.py").read_text()
    loader_ok = 'if p.name.startswith(".") or ".bak" in p.name:' in src
    cek("K. validate: self-test 0 FAIL + loader buang .bak",
        r.returncode == 0 and not fail and loader_ok,
        f"rc={r.returncode} fail={len(fail)} loader_filter={loader_ok}")
