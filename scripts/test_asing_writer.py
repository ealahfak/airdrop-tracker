"""Uji deterministik: penulis lain masuk TEPAT di jendela tulis check_build.

Tidak menebak detik — subprocess.run dipatch supaya menyuntik baris asing saat
heartbeat dipanggil, yaitu persis di antara target.write_text(probe) dan
finally-restore. Itu jendela yang sebenarnya.
"""
import importlib.util, sys, pathlib, hashlib, subprocess

ROOT = pathlib.Path(".")
TARGET = ROOT / "src/lib/tgUser.ts"
md5 = lambda p: hashlib.md5(p.read_bytes()).hexdigest()

spec = importlib.util.spec_from_file_location("g", ROOT / "scripts/test_f0_gate.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

# Simpan fungsi ASLI sebelum menambal: g.subprocess dan subprocess adalah objek
# modul yang SAMA, jadi menambal g.subprocess.run ikut menambal "real_sub.run"
# dan memanggilnya = rekursi tanpa henti.
_orig_run = subprocess.run

asli = TARGET.read_text()
sum0 = md5(TARGET)
disuntik = {"ok": False}

def run_patch(cmd, *a, **kw):
    # hanya saat heartbeat dipanggil = kita berada DI DALAM jendela
    if any("heartbeat-hat.py" in str(c) for c in cmd) and not disuntik["ok"]:
        with TARGET.open("a") as f:
            f.write("// EDIT SIMULASI PENULIS LAIN\n")
        disuntik["ok"] = True
    return _orig_run(cmd, *a, **kw)

g.subprocess.run = run_patch
try:
    g.i_build_stale()
finally:
    TARGET.write_text(asli)

print("\n--- VERDICT UJI ---")
print("penulis lain masuk jendela :", disuntik["ok"])
print("target pulih ke md5 awal   :", md5(TARGET) == sum0)
asing = sorted(pathlib.Path("./cache/scratch").glob("tgUser-asing-*"))
print("salinan asing tersimpan    :", len(asing))
if asing:
    print("  isi mengandung edit      :", "EDIT SIMULASI PENULIS LAIN" in asing[-1].read_text())
