#!/usr/bin/python3
"""Uji check_prestate (hat-validate.py) dengan stub — nol browser, nol jaringan.

Empat arah wajib:
  1. stub "verified"  → TOLAK (template claimed sebelum aksi — bug citizens 7 Des)
  2. stub "unverified"→ lolos
  3. stub "failed"    → lolos (blocked wajar, gate harus dilewati)
  4. stub exit 1      → lolos sebagai "tidak terperiksa" (infra gagal ≠ blokir)
"""
import importlib.util
import os
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VALIDATE = ROOT / "scripts" / "hat-validate.py"

STUB_SRC = '''#!/usr/bin/python3
import json, os, sys
mode = os.environ.get("STUB_MODE", "unverified")
if mode == "crash":
    sys.exit(1)
out = {"state": mode, "reason": "stub"}
if mode == "terminal":
    out = {"state": "failed", "reason": "js blocked", "terminal": ["whitelist is closed"]}
print(json.dumps(out))
'''


def load_module():
    spec = importlib.util.spec_from_file_location("hv", VALIDATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="prestate-test-"))
    stub = tmp / "stub.py"
    stub.write_text(STUB_SRC)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    tpl = tmp / "t.yaml"
    tpl.write_text("id: stub\nurl: https://example.com\nverify:\n  js: \"'unknown'\"\nsteps:\n  - click: x\n")

    os.environ["HAT_PRESTATE_BIN"] = str(stub)
    os.environ["HAT_AA_PY"] = sys.executable
    hv = load_module()

    cases = [
        ("verified sebelum aksi → TOLAK", "verified", False),
        ("unverified → lolos", "unverified", True),
        ("blocked/failed → lolos (wajar)", "failed", True),
        ("stub crash → tidak terperiksa = lolos", "crash", True),
        ("halaman terminal (whitelist closed) → TOLAK", "terminal", False),
    ]
    ok = True
    for name, mode, want in cases:
        os.environ["STUB_MODE"] = mode
        got, why = hv.check_prestate({"path": str(tpl)}, "https://example.com")
        good = got is want
        ok = ok and good
        print(f"{'PASS' if good else 'FAIL'} {name} → {got} ({why})")

    print("HASIL:", f"{'LOLOS' if ok else 'GAGAL'} ({len(cases)} kasus)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
