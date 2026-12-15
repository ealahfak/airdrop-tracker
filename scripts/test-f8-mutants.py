#!/usr/bin/env python3
"""F8 mutation gate: each mutant must make tests/test_step_overlays.py FAIL.

Mutan menyuntik bug nyata ke salinan repo (bukan repo hidup), menjalankan tes,
lalu memastikan tes benar-benar gagal. Kalau tes tetap hijau, tes itu kosong.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path("./vendor/airdrop-agent")
PY = REPO / ".venv/bin/python"
TESTS = ["tests/test_step_overlays.py", "tests/test_overlay_dom.py", "tests/test_chain_pick.py", "tests/test_tx_receipt.py"]


def run_tests(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(PY), "-m", "pytest", *TESTS, "-q"],
                          cwd=root, capture_output=True, text=True, timeout=300)


MUTANTS = {
    # (file, old, new)
    "M1 dsl tanpa accept_terms": ("aa/quest/dsl.py",
        '"accept_terms": (bool, str, dict), "dismiss_overlays": bool, "click_topmost": str,',
        '"dismiss_overlays": bool, "click_topmost": str,'),
    "M2 terms tidak pernah sukses": ("aa/quest/runner.py",
        "        if out.get(\"ok\"):\n            return out",
        "        if out.get(\"ok\"):\n            out[\"ok\"] = False\n            return out"),
    "M3 click_topmost tanpa Denied": ("aa/quest/runner.py",
        "    raise Denied(f\"tidak bisa klik '{text}': {state}\")",
        "    return {\"clicked\": None, \"state\": state}"),
    "M4 dismiss_overlays selalu 0": ("aa/quest/runner.py",
        '    out = await b.page.evaluate(_OVERLAY_JS) or {"closed": 0}\n    return {"closed": int(out.get("closed") or 0)}',
        '    return {"closed": 0}'),
    "M5 terms centang checkbox pertama": ("aa/quest/runner.py",
        "  const termRe = /terms|syarat|privacy|kebijakan|policy|agree|accept|read and/i;",
        "  const termRe = /.*/;"),
    "M6 overlay ikut klik skip": ("aa/quest/runner.py",
        "^(close|dismiss|tutup|got it|mengerti)$",
        "^(close|dismiss|tutup|got it|mengerti|skip)$"),
    "M7 topmost klik mode non-exact": ("aa/quest/runner.py",
        "? 'ok:' + mode : 'blocked';",
        "? 'ok' : 'blocked';"),
    "M8 chain auto menebak": ("aa/quest/runner.py",
        '    return "sepolia", {"chain_auto": None, "host": host, "note": "unresolved"}',
        '    return "auto", {"chain_auto": None, "host": host, "note": "unresolved"}'),
    "M9 pick wallet tanpa jalur situs": ("aa/quest/runner.py",
        '_WALLET_PICK_ORDER = ("use a wallet", "continue with wallet", "connect wallet")',
        '_WALLET_PICK_ORDER = ()'),
    "M10 receipt abaikan status": ("aa/quest/runner.py",
        'return {"ok": str(res.get("status")) == "0x1", "status": res.get("status"),',
        'return {"ok": True, "status": res.get("status"),'),
}


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="f8-mut-"))
    shutil.copytree(REPO, tmp / "aa", ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", "*.pyc", "data"))
    root = tmp / "aa"
    base = run_tests(root)
    if base.returncode != 0:
        print("✗ baseline gagal di salinan:", base.stdout[-400:])
        return 1
    print("✓ baseline hijau")
    caught = 0
    for name, (rel, old, new) in MUTANTS.items():
        mut = root / rel
        orig = mut.read_text()
        if old not in orig:
            print(f"✗ {name}: anchor tidak ketemu")
            continue
        mut.write_text(orig.replace(old, new, 1))
        try:
            r = run_tests(root)
        finally:
            mut.write_text(orig)
        if r.returncode != 0:
            caught += 1
            print(f"✓ {name}: tertangkap")
        else:
            print(f"✗ {name}: LOLOS (tes kosong)")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{caught}/{len(MUTANTS)} mutan tertangkap")
    return 0 if caught == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
