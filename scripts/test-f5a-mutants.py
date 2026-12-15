#!/usr/bin/python3
"""Mutation test untuk gate F5a (`scripts/test-f5a-gates.py`).

Kenapa: gate yang hijau belum tentu berisi — pelajaran F0 (4 dari 8 gate hampa).
Skrip ini merusak kode dengan sengaja, lalu menuntut gate GAGAL. Kalau gate
tetap hijau pada mutan, berarti assert-nya kosong.

Cara kerja:
  1. salin sumber app ke tempdir (node_modules di-symlink, .next terisolasi)
  2. jalankan `next dev` di port bebas dengan HAT_DB = salinan DB
  3. baseline: gate harus lulus semua (jumlah cek ikut kontrak terbaru)
  4. per mutan: patch file → tunggu recompile → gate wajib melaporkan cek tertentu gagal
  5. restore sumber + matikan dev server (finally)

Pakai: /usr/bin/python3 scripts/test-f5a-mutants.py [-v]
Exit 0 = semua mutan tertangkap, 1 = ada mutan lolos / baseline rusak.
"""
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GATE = REPO / "scripts" / "test-f5a-gates.py"
VERBOSE = "-v" in sys.argv
COPY_ITEMS = ["src", "public", "package.json", "package-lock.json", "tsconfig.json",
              "next.config.ts", "next.config.js", "next.config.mjs", "postcss.config.mjs",
              "tailwind.config.ts", ".env.local"]

# (nama, file relatif, potongan asli, pengganti, substring cek yang WAJIB gagal)
MUTANTS = [
    ("proxy: semua /api/exec/* boleh tanpa auth",
     "src/proxy.ts",
     'if (cronToken && (pathname.startsWith("/api/cron/") || pathname.startsWith("/api/exec/") || pathname.startsWith("/api/aa/"))) {',
     'if (false) {',
     "queue tanpa auth = 401"),
    # V1: acc sekarang menulis `valid`; guard status='new' tetap wajib.
    ("acc: buang guard status='new'",
     "src/app/api/opportunities/route.ts",
     '"UPDATE opportunities SET status=\'valid\', updated_at=? WHERE id=? AND status=\'new\'"',
     '"UPDATE opportunities SET status=\'valid\', updated_at=? WHERE id=?"',
     "acc kartu yang sudah valid = 404"),
    ("cancel gerbang: buang guard status valid",
     "src/app/api/exec/validate/route.ts",
     '  if (action === "cancel") {\n'
     '    if (card.status !== "valid") return NextResponse.json({ error: "kartu bukan status valid" }, { status: 400 });',
     '  if (action === "cancel") {\n'
     '    if (false) return NextResponse.json({ error: "kartu bukan status valid" }, { status: 400 });',
     "cancel kartu non-valid = 400"),
    ("promote: verdict ready tidak dicek",
     "src/app/api/exec/validate/route.ts",
     'if (v?.verdict !== "ready") return NextResponse.json({ error: "belum ready — jalankan validasi dulu" }, { status: 409 });',
     'if (false) return NextResponse.json({ error: "belum ready — jalankan validasi dulu" }, { status: 409 });',
     "promote tanpa verdict ready = 409"),
    # Kartu `valid` tidak boleh bocor ke antrean executor.
    ("queue: kartu valid ikut masuk antrean",
     "src/app/api/exec/queue/route.ts",
     "FROM opportunities WHERE status='acc' ORDER BY updated_at LIMIT 10",
     "FROM opportunities WHERE status IN ('acc','valid') ORDER BY updated_at LIMIT 10",
     "kartu TIDAK masuk antrean exec"),
]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http_ok(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def wait_health(base, limit=180):
    t0 = time.time()
    while time.time() - t0 < limit:
        if http_ok(base + "/api/health"):
            return True
        time.sleep(1)
    return False


def run_gate(base, dbpath):
    env = dict(os.environ, HAT_BASE=base, HAT_DB=str(dbpath))
    r = subprocess.run(["/usr/bin/python3", str(GATE), "-v"], capture_output=True,
                       text=True, env=env, timeout=300)
    return r.returncode, r.stdout + r.stderr


def main():
    work = Path(tempfile.mkdtemp(prefix="f5a-mut-"))
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    db_copy = work / "airdrop.db"
    shutil.copy2(REPO / "data" / "airdrop.db", db_copy)
    (work / "data").mkdir(exist_ok=True)
    shutil.copy2(REPO / "data" / "auth-epoch", work / "data" / "auth-epoch")
    shutil.copy2(db_copy, work / "data" / "airdrop.db")

    for item in COPY_ITEMS:
        src = REPO / item
        if src.is_file():
            shutil.copy2(src, work / item)
        elif src.is_dir():
            shutil.copytree(src, work / item)
    os.symlink(REPO / "node_modules", work / "node_modules")
    for keep in ("next-env.d.ts",):
        if (REPO / keep).exists():
            shutil.copy2(REPO / keep, work / keep)

    log = open(work / "dev.log", "w")
    env = dict(os.environ, PORT=str(port), HAT_DB=str(work / "data" / "airdrop.db"), NODE_ENV="development")
    for k in ("HAT_AIRDROP_ROOT", "HAT_TEMPLATE_DIR"):
        env.pop(k, None)
    dev = subprocess.Popen(["npx", "next", "dev", "--webpack", "-p", str(port)], cwd=work,
                           stdout=log, stderr=subprocess.STDOUT, env=env)
    results = []
    try:
        if not wait_health(base):
            print("dev server gagal hidup; lihat " + str(work / "dev.log"))
            print((work / "dev.log").read_text()[-1500:])
            return 1

        rc, out = run_gate(base, work / "data" / "airdrop.db")
        if rc != 0:
            print("BASELINE GAGAL di mesin salinan — mutan tak bermakna")
            print(out[-1500:])
            return 1
        print("baseline lulus di " + base + " — " + out.strip().splitlines()[-1])

        for name, rel, old, new, must_fail in MUTANTS:
            path = work / rel
            orig = path.read_text()
            if orig.count(old) != 1:
                results.append((name, False, f"anchor tidak unik ({orig.count(old)})"))
                print(f"  SKIP {name} — anchor {orig.count(old)}x")
                continue
            path.write_text(orig.replace(old, new))
            time.sleep(2)
            wait_health(base, 120)
            # prime kompilasi route yang berubah sebelum menilai gate
            for probe in ("/api/health", "/api/exec/queue", "/api/opportunities?status=acc"):
                try:
                    urllib.request.urlopen(base + probe, timeout=10)
                except Exception:
                    pass
            time.sleep(5)
            rc, out = run_gate(base, work / "data" / "airdrop.db")
            caught = rc != 0 and must_fail in out
            results.append((name, caught, "tertangkap" if caught else f"LOLOS (rc={rc}, cek '{must_fail}' tak gagal)"))
            print(("  ok   " if caught else "  LOLOS ") + name)
            if VERBOSE and not caught:
                print(out[-1200:])
            path.write_text(orig)
            time.sleep(2)
    finally:
        dev.terminate()
        try:
            dev.wait(timeout=15)
        except subprocess.TimeoutExpired:
            dev.kill()
        log.close()

    bad = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} mutan tertangkap")
    if bad:
        print("lolos: " + ", ".join(bad))
        print("artefak: " + str(work))
        return 1
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
