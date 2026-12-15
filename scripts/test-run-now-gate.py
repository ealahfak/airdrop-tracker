#!/usr/bin/python3
"""Gate G1 — `POST /api/exec/run-now` WAJIB lewat hat-exec-gated.sh.

Kenapa: route ini dulu memanggil `./scripts/hat-exec.py` langsung dengan
timeout 480 s, jadi gate drift repo↔live + suite 31 kasus terlewati di jalur manual
dan run yang panjang dipotong di tengah (exec_lock 900 s tertinggal).

Cek kontrak:
  1. memanggil hat-exec-gated.sh
  2. TIDAK memanggil hat-exec.py langsung
  3. spawn detached (request selesai ≠ proses mati), TANPA binary setsid

--self-test menyuntik route LAMA ke pemeriksa; wajib MERAH (gate yang tak bisa gagal
bukan gate).
"""
import re
import sys
from pathlib import Path

P = Path(".")
ROUTE = P / "src/app/api/exec/run-now/route.ts"


def check(text: str) -> list[str]:
    fails = []
    if "hat-exec-gated.sh" not in text:
        fails.append("tidak memanggil hat-exec-gated.sh")
    if re.search(r"""["'][^"']*hat-exec\.py["']""", text):
        fails.append("masih memanggil hat-exec.py langsung")
    if "detached: true" not in text:
        fails.append("spawn tidak detached (request selesai = proses mati)")
    if '"/usr/bin/setsid"' in text:
        fails.append("pakai binary setsid (fork → exit 0 dalam 10 ms, hasil gate hilang)")
    return fails


def main() -> int:
    if "--self-test" in sys.argv:
        mutant = (
            'const exec = promisify(execFile);\n'
            'exec("/usr/bin/python3", ["./scripts/hat-exec.py"], { timeout: 480_000 });\n'
        )
        fails = check(mutant)
        print(("PASS" if fails else "FAIL") + f" self-test mutan (harus merah): {fails}")
        return 0 if fails else 1
    fails = check(ROUTE.read_text())
    for f in fails:
        print("❌", f)
    print(("PASS" if not fails else f"FAIL ({len(fails)})") + f" {ROUTE}")
    return 0 if not fails else 1


sys.exit(main())
