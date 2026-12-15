#!/usr/bin/python3
"""Gate build-vs-sumber (semantik ISI, bukan mtime).

AUDIT 1 Des: heartbeat tidak lagi memutuskan dari mtime — mtime hanya MEMICU
pemeriksaan, keputusan dari apakah literal sumber ada di artefak `.next`. Uji lama
(30 Nov) masih mengharapkan alarm saat mtime dimundurkan, jadi ia gagal pada kode
yang benar. Uji ini memakai proyek SEMENTARA (nol sentuh BUILD_ID produksi).

Kasus:
  1. BUILD_ID lebih baru dari src            → nol alarm (tak diperiksa)
  2. BUILD_ID tua, literal ADA di .next      → nol alarm (mtime cuma memicu)
  3. BUILD_ID tua, literal TIDAK ada         → alarm "build BASI"
  4. BUILD_ID hilang                         → alarm

Jalankan: python3 scripts/test-build-gate.py   (exit 0 = semua lolos)
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

P = Path(".")
HB = P / "scripts" / "heartbeat-hat.py"
src = HB.read_text().split('if "--test" in sys.argv:')[0]
ns = {"__file__": str(HB), "__name__": "hb"}
exec(compile(src, "hb", "exec"), ns)
alarms = ns["alarms"]
check_build = ns["check_build"]

MARKS = ['ZZGATE_MARKER_0123456789ABCDEF', 'ZZGATE_SECOND_LITERAL_0987654321']


def make_project(with_content: bool, fresh: bool):
    tmp = Path(tempfile.mkdtemp(prefix="buildgate-"))
    (tmp / "src").mkdir()
    (tmp / ".next" / "server").mkdir(parents=True)
    (tmp / "src" / "a.ts").write_text(
        "export const A = \"" + MARKS[0] + "\";\nexport const B = \"" + MARKS[1] + "\";\n")
    chunk = tmp / ".next" / "server" / "chunk.js"
    chunk.write_text("\n".join(MARKS) if with_content else "minified.js")
    bid = tmp / ".next" / "BUILD_ID"
    bid.write_text("test-build-id")
    src_ts = time.time()
    os.utime(tmp / "src" / "a.ts", (src_ts, src_ts))
    # src 60 s LEBIH BARU dari build → mtime memicu pemeriksaan
    os.utime(bid, (src_ts - 60, src_ts - 60))
    if fresh:  # BUILD_ID lebih baru dari src → tak diperiksa
        os.utime(bid, (src_ts + 60, src_ts + 60))
    return tmp


def run(label, with_content, fresh, expect_alarm, missing=False, mark=""):
    tmp = make_project(with_content, fresh)
    try:
        if missing:
            (tmp / ".next" / "BUILD_ID").unlink()
        alarms.clear()
        check_build(project=str(tmp))
        got = list(alarms)
        ok = bool(got) == expect_alarm and (not expect_alarm or mark in got[0])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{'PASS' if ok else 'FAIL'} {label}: {len(got)} alarm -> {got[:1]}")
    return ok


if "--self-test" in sys.argv:
    # Mutan: heartbeat berhenti memutuskan dari ISI (selalu "aman"). Kasus 3 wajib jadi SENYAP.
    mut = src.replace("            if v is False:", "            if False:", 1)
    if mut == src:
        print("FAIL self-test: anchor 'if v is False' tidak ada")
        sys.exit(1)
    ns_m = {"__file__": str(HB), "__name__": "hbm"}
    exec(compile(mut, "hbm", "exec"), ns_m)
    alarms = ns_m["alarms"]
    check_build = ns_m["check_build"]
    ok = run("self-test: mutan tanpa cek ISI harus SENYAP", with_content=False,
             fresh=False, expect_alarm=False)
    print("PASS self-test (mutan senyap = gate asli bergigi)" if ok else "FAIL self-test")
    sys.exit(0 if ok else 1)

r = []
r.append(run("BUILD_ID lebih baru dari src", with_content=False, fresh=True, expect_alarm=False))
r.append(run("BUILD_ID tua + literal ada di build", with_content=True, fresh=False, expect_alarm=False))
r.append(run("BUILD_ID tua + literal TIDAK ada", with_content=False, fresh=False, expect_alarm=True, mark="BASI"))
r.append(run("BUILD_ID hilang", with_content=True, fresh=False, expect_alarm=True, missing=True, mark="BUILD_ID"))
print(f"\n{sum(r)}/{len(r)} PASS")
sys.exit(0 if all(r) else 1)
