#!/usr/bin/env python3
"""Unit test hat-lesson.py — 11/11 wajib lulus (docs/RANCANGAN-lesson-memory-20261208.md §8).

Jalankan: python3 scripts/test-hat-lesson.py
Nol jaringan: extract tidak pernah dipanggil tanpa HAT_LESSON=0 di sini.
"""
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "hat-lesson.py")

spec = importlib.util.spec_from_file_location("hat_lesson", SCRIPT)
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {name}")
    else:
        FAIL += 1
        print(f"FAIL {name} {detail}")


def fresh():
    d = tempfile.mkdtemp(prefix="lesson-test-")
    return os.path.join(d, "lessons.jsonl")


PROOF = [
    {"i": 0, "step": "goto", "ok": True, "out": {"url": "https://join.looplabs.meme/en/i/x", "cf": "clear"}},
    {"i": 1, "step": "click", "ok": True, "out": {"clicked": "Sign up"}},
    {"screenshot": "./data/aa-home/proofs/x.png"},
    {"i": 2, "step": "captcha", "ok": True, "out": {"state": "solved"}},
]


def rec(**kw):
    base = {"site": "join.looplabs.meme", "outcome": "done", "tags": ["turnstile", "modal"],
            "pattern": "Turnstile managed", "steps": "goto -> js click sign up -> captcha -> email",
            "pitfalls": ["locator teks gagal"], "confidence": 0.9,
            "evidence": [{"step": 1, "field": "out.clicked", "snippet": "Sign up"}]}
    base.update(kw)
    return base


# 1. write + read round-trip
p = fresh()
st = L.ingest(rec(), PROOF, path=p)
got = L.load_store(p)
check("1-roundtrip", st == "added" and len(got) == 1 and got[0]["site"] == "join.looplabs.meme"
      and len(got[0]["id"]) == 12 and got[0]["steps"].startswith("goto"), f"{st} {len(got)}")

# 2. identik -> dup (tetap 1); outcome berubah pada id sama -> upsert ganti (tetap 1);
#    steps beda -> record baru
st2 = L.ingest(rec(), PROOF, path=p)
st3 = L.ingest(rec(outcome="failed"), PROOF, path=p)
L.ingest(rec(outcome="failed", steps="goto -> click sign up -> captcha stuck"), PROOF, path=p)
got = L.load_store(p)
upserted = next(r for r in got if r["steps"].startswith("goto -> js click"))
check("2-dedupe-upsert", st2 == "dup" and st3 == "updated" and len(got) == 2
      and upserted["outcome"] == "failed", f"{st2} {st3} {len(got)} {upserted['outcome']}")

# 3. scrub email / addr / token / karakter kontrol
s = L.scrub("mail a@b.co addr 0x" + "ab" * 20 + " key sk-abcdefghijklmnop123456 "
            "jwt eyJhbGciOiJIUzI1NiJ9abcdefghijklm\x00\x07")
check("3-scrub", "<email>" in s and "<addr>" in s and "<token>" in s
      and "a@b.co" not in s and "\x00" not in s and "0xabab" not in s, s)

# 4. JSON rusak -> reader tahan, parser LLM menolak
with open(p, "a", encoding="utf-8") as f:
    f.write("{bukan json}\n")
check("4-broken-json", len(L.load_store(p)) == 2
      and L.parse_llm_json("```json\nhalo\n```") is None
      and L.parse_llm_json('{"site":"x"}') == {"site": "x"}, "")

# 5. grounding valid
ev, g = L.grounding([{"step": 1, "field": "out.clicked", "snippet": "sign up"}], PROOF)
check("5-grounding-valid", g and ev and ev[0]["step"] == 1, str(ev))

# 6. evidence palsu -> grounded=false + conf<=0.4 + evidence kosong
p2 = fresh()
L.ingest(rec(evidence=[{"step": 1, "snippet": "shadow root"}], confidence=0.95), PROOF, path=p2)
r6 = L.load_store(p2)[0]
check("6-grounding-fake", r6["grounded"] is False and r6["confidence"] <= 0.4
      and r6["evidence"] == [], json.dumps(r6))

# 7. topk: site exact menang; tie-break at terbaru; maks 3
p3 = fresh()
now = L.now_utc()
for i in range(3):
    L.ingest(rec(steps=f"langkah v{i}", evidence=[{"step": 1, "snippet": "Sign up"}]),
             PROOF, path=p3, now=now - dt.timedelta(hours=i))
L.ingest(rec(site="other.example", steps="langkah lain"), PROOF, path=p3)
picked = L.retrieve(L.load_store(p3), "join.looplabs.meme", ["turnstile", "modal"])
check("7-topk-site", len(picked) == 3 and all(r["site"] == "join.looplabs.meme" for _, r in picked)
      and picked[0][1]["steps"] == "langkah v0", str([(s, r["steps"]) for s, r in picked]))

# 8. miss -> kosong, blok tidak ditulis
picked8 = L.retrieve(L.load_store(p3), "nope.example", [])
check("8-topk-miss", picked8 == [] and L.render_block(picked8) == "", str(picked8))

# 9. TTL: record 100 hari dibuang saat tulis berikutnya
p4 = fresh()
L.ingest(rec(steps="lama", evidence=[{"step": 1, "snippet": "Sign up"}]),
         PROOF, path=p4, now=now - dt.timedelta(days=100))
L.ingest(rec(steps="baru", evidence=[{"step": 1, "snippet": "Sign up"}]), PROOF, path=p4, now=now)
steps_now = [r["steps"] for r in L.load_store(p4)]
check("9-ttl", steps_now == ["baru"], str(steps_now))

# 10. HAT_LESSON=0 -> exit 0, store tidak berubah, nol jaringan
p5 = fresh()
with open(p5, "w", encoding="utf-8") as f:
    f.write(json.dumps({"v": 1, "id": "x", "site": "a.b", "at": L.iso(now)}) + "\n")
before = open(p5, "rb").read()
env = {**os.environ, "HAT_LESSON": "0", "HAT_LESSON_FILE": p5}
ex = subprocess.run([sys.executable, SCRIPT, "extract", "--run", "999999"],
                    env=env, capture_output=True, text=True, timeout=30)
rt = subprocess.run([sys.executable, SCRIPT, "retrieve", "--host", "a.b"],
                    env=env, capture_output=True, text=True, timeout=30)
check("10-off", ex.returncode == 0 and rt.returncode == 0 and rt.stdout == ""
      and open(p5, "rb").read() == before, f"{ex.returncode} {rt.stdout!r}")

# 11. cap 500: store 505 baris -> tulis berikut memangkas ke 500 (tertua hilang)
p6 = fresh()
with open(p6, "w", encoding="utf-8") as f:
    for i in range(505):
        f.write(json.dumps({**rec(steps=f"cap-{i}", evidence=[]), "v": 1, "id": f"c{i}",
                            "at": L.iso(now - dt.timedelta(days=10) + dt.timedelta(minutes=i))}) + "\n")
L.ingest(rec(steps="cap-new", evidence=[]), [], path=p6, now=now)
cap = L.load_store(p6)
check("11-cap-500", len(cap) == 500 and L.MAX_RECORDS == 500
      and "cap-0" not in {r["steps"] for r in cap} and "cap-new" in {r["steps"] for r in cap},
      f"{len(cap)}")

print(f"\n{PASS}/{PASS + FAIL} lulus")
sys.exit(0 if FAIL == 0 else 1)
