"""Uji _is_fact + siklus retry: unknown TIDAK boleh reset tries."""
import ast
import sys

src = open("./scripts/hat-enrich.py").read()
tree = ast.parse(src)
want = {"_is_fact", "clean"}
mod = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want],
                 type_ignores=[])
ns = {}
exec(compile(mod, "<x>", "exec"), ns)
_is_fact, clean = ns["_is_fact"], ns["clean"]

fails = []


def ck(label, cond):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        fails.append(label)


print("=== _is_fact() ===")
ck("'unknown' BUKAN fakta", not _is_fact("unknown"))
ck("'Unknown' BUKAN fakta", not _is_fact("Unknown"))
ck("'' BUKAN fakta", not _is_fact(""))
ck("None BUKAN fakta", not _is_fact(None))
ck("'null' BUKAN fakta", not _is_fact("null"))
ck("'$2M seed' ADALAH fakta", _is_fact("$2M seed"))
ck("'Cosmos' ADALAH fakta", _is_fact("Cosmos"))

print("\n=== siklus retry (simulasi) ===")
# Tiru logika: got kosong -> bump, got ada -> reset
tries = 0
for run in range(5):
    enr = {"funding": clean("unknown"), "tokenomics": clean("unknown")}
    got = ", ".join(f"{k}={v}" for k, v in enr.items() if _is_fact(v))
    if got:
        tries = 0
    else:
        tries += 1
print(f"  setelah 5 run 'unknown' berturut: tries={tries}")
ck("tries NAIK (tidak reset) saat semua unknown", tries == 5)
ck("tries mencapai batas 3 -> berhenti dicoba", tries >= 3)

print("\n=== regresi: patch clean() tidak membalikkan retry ===")
ck("BUG (unknown truthy -> reset tiap run) tidak kambuh", tries > 0)

print()
if fails:
    print(f"!! {len(fails)} GAGAL: {fails}")
    sys.exit(1)
print("=== SEMUA PASS ===")
