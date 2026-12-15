#!/usr/bin/python3
"""Uji load_templates() hat-exec: URL/id berkutip + `wallet:` berindentasi.

Bug nyata 8 Des: builder vision menulis `url: "https://..."` → regex lama menangkap
kutipnya sehingga template dianggap tidak ada ("nol template cocok", kartu 217).
Deteksi `^- wallet:` juga gagal untuk langkah berindentasi.
"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXEC = ROOT / "scripts" / "hat-exec.py"

TPL_QUOTED = '''id: "quoted-tpl"
name: "Quoted"
url: "https://join.looplabs.meme/en/i/ABC"
steps:
  - goto: "{{url}}"
  - click: "Join"
verify:
  js: "'unknown'"
'''

TPL_WALLET = '''id: wallet-tpl
name: Wallet
url: https://app.example.xyz/quest
steps:
  - goto: "{{url}}"
  - wallet: {connect: true}
  - goto: "{{url}}"
'''

TPL_PLAIN = '''id: plain-tpl
name: Plain
url: https://plain.example.org/
steps:
  - goto: "{{url}}"
  - click: x
'''


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="hat-tpl-"))
    (tmp / "quoted.yaml").write_text(TPL_QUOTED)
    (tmp / "wallet.yaml").write_text(TPL_WALLET)
    (tmp / "plain.yaml").write_text(TPL_PLAIN)
    os.environ["HAT_QUEST_DIR"] = str(tmp)

    spec = importlib.util.spec_from_file_location("hx", EXEC)
    hx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hx)
    got = {t["id"]: t for t in hx.load_templates()}

    ok = True

    q = got.get("quoted-tpl")
    good = bool(q) and q["url"].startswith("http") and q["host"] == "join.looplabs.meme" and q["wallet"] is False
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} url berkutip tetap kebaca → {q}")

    w = got.get("wallet-tpl")
    good = bool(w) and w["wallet"] is True
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} wallet berindentasi terdeteksi → {w and w['wallet']}")

    p = got.get("plain-tpl")
    good = bool(p) and p["wallet"] is False
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} template polos tetap kebaca → {bool(p)}")

    # restore_moves: SIGTERM/CRASH memulihkan template lama (pelajaran LoopLabs 8 Des)
    stub = tmp / "aa_stub"
    stub.write_text("#!/usr/bin/python3\nimport sys\nsys.exit(0)\n")
    stub.chmod(0o755)
    os.environ["HAT_AA_BIN"] = str(stub)
    os.environ.setdefault("HAT_REPO_DIR", str(ROOT))
    spec2 = importlib.util.spec_from_file_location("hb", ROOT / "scripts" / "hat-build-template.py")
    hb = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(hb)
    bak = tmp / "restore.yaml.bak-1"
    orig = tmp / "restore.yaml"
    bak.write_text("id: restore\nurl: https://x.example/\n")
    hb.restore_moves([(bak, orig)])
    good = orig.is_file() and not bak.exists()
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'} restore_moves mengembalikan file → {orig.is_file()}")

    print("HASIL:", "LOLOS (4 kasus)" if ok else "GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
