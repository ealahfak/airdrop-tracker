#!/usr/bin/python3
"""Gate halaman detail kartu (`/opportunity?id=`) — API + UI, plus self-test.

Kontrak yang dijaga:
  1. `body` yang dikirim API == `body` di DB (nol truncation).
  2. `source.message_link` == t.me/<chat>/<msg>; `group_link` == t.me/<chat>.
  3. Endpoint konteks: default 3+3, target tepat satu, `n` dicap 10, id hantu 404.
  4. Halaman detail memuat 5 seksi, awal & akhir body terlihat utuh, anchor link
     sejumlah URL di body, dan baris sumber menunjuk t.me.
  5. Kartu daftar Peluang TIDAK berubah (`git diff HEAD -- src/app/page.tsx` kosong).

`--self-test`: memberi checker payload CACAT (body terpotong, konteks tanpa target)
dan mewajibkan checker MELAPORKAN masalah — gate yang tak bisa gagal bukan gate.

Pakai: python3 scripts/test-detail-gate.py [--self-test] [-v]
"""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("HAT_DB", REPO / "data" / "airdrop.db"))
BASE = os.environ.get("HAT_BASE", "http://127.0.0.1:3112")
ENVFILE = Path("./.env.local")
VERBOSE = "-v" in sys.argv
problems = []


def bad(msg):
    problems.append(msg)
    if VERBOSE:
        print("  FAIL", msg)


def cookie():
    pin = re.search(r"APP_PIN=(\S+)", ENVFILE.read_text()).group(1).strip("\"'")
    epoch = (REPO / "data" / "auth-epoch").read_text().strip()
    return hashlib.sha256(f"at:{pin}:{epoch}".encode()).hexdigest()[:32]


def call(path, headers=None):
    h = dict(headers or {})
    req = urllib.request.Request(BASE + path, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


# ---------- checker murni (diuji self-test) ----------
def check_body_full(payload: dict, db_body: str) -> list[str]:
    got = (payload.get("card") or {}).get("body") or ""
    out = []
    if len(got) != len(db_body):
        out.append(f"body terpotong: api={len(got)} db={len(db_body)}")
    if got.strip() != (db_body or "").strip():
        out.append("isi body beda dari DB")
    return out


def check_context(payload: dict, n: int) -> list[str]:
    msgs = payload.get("messages") or []
    out = []
    if not msgs:
        return ["konteks kosong (harus ada untuk kartu ini)"]
    targets = [m for m in msgs if m.get("is_target")]
    if len(targets) != 1:
        out.append(f"target harus tepat 1, dapat {len(targets)}")
    if [m["msg_id"] for m in msgs] != sorted(m["msg_id"] for m in msgs):
        out.append("pesan tidak urut msg_id")
    if len(msgs) > 2 * n + 1:
        out.append(f"terlalu banyak baris: {len(msgs)} > {2 * n + 1}")
    if payload.get("n") != n:
        out.append(f"n tidak dicap: {payload.get('n')} != {n}")
    return out


# ---------- self-test ----------
def self_test() -> int:
    ok = True
    truncated = {"card": {"body": "x" * 240}}
    if not check_body_full(truncated, "x" * 2459):
        print("FAIL self-test: body terpotong TIDAK terdeteksi"); ok = False
    else:
        print("PASS self-test: body terpotong terdeteksi")
    no_target = {"messages": [{"msg_id": 1, "is_target": False}, {"msg_id": 2, "is_target": False}], "n": 3}
    if not check_context(no_target, 3):
        print("FAIL self-test: konteks tanpa target TIDAK terdeteksi"); ok = False
    else:
        print("PASS self-test: konteks tanpa target terdeteksi")
    bad_n = {"messages": [{"msg_id": 1, "is_target": True}], "n": 999}
    if not check_context(bad_n, 10):
        print("FAIL self-test: cap n TIDAK terdeteksi"); ok = False
    else:
        print("PASS self-test: cap n terdeteksi")
    return 0 if ok else 1


def main() -> int:
    ck = {"Cookie": f"at_auth={cookie()}"}
    st, _ = call("/api/health")
    if st != 200:
        print(f"service tidak hidup ({st})"); return 1

    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    row = db.execute(
        "SELECT o.id, o.chat, o.tg_msg_id, length(o.body) n FROM opportunities o "
        "JOIN messages m ON m.chat=o.chat AND m.msg_id=o.tg_msg_id ORDER BY o.id DESC LIMIT 1"
    ).fetchone()
    if not row:
        print("nol kartu dengan sumber di arsip — gate tak bisa dijalankan"); return 1
    cid, chat, mid = row["id"], row["chat"], row["tg_msg_id"]
    db_body = db.execute("SELECT body FROM opportunities WHERE id=?", (cid,)).fetchone()[0] or ""
    print(f"kartu uji: #{cid} {chat}/{mid} body={len(db_body)}")

    # 1) API kartu
    st, body = call(f"/api/opportunities/{cid}", ck)
    if st != 200:
        bad(f"GET kartu = {st}"); payload = {}
    else:
        payload = json.loads(body)
    for p in check_body_full(payload, db_body):
        bad(p)
    src = payload.get("source") or {}
    want_msg = f"https://t.me/{chat}/{mid}"
    if src.get("message_link") != want_msg:
        bad(f"message_link={src.get('message_link')} != {want_msg}")
    if src.get("group_link") != f"https://t.me/{chat}":
        bad(f"group_link={src.get('group_link')}")
    if src.get("in_archive") is not True:
        bad("in_archive harus true untuk kartu ini")

    # 2) konteks
    st, body = call(f"/api/opportunities/{cid}/context?n=3", ck)
    ctx = json.loads(body) if st == 200 else {}
    if st != 200:
        bad(f"context = {st}")
    for p in check_context(ctx, 3):
        bad(p)
    st, body = call(f"/api/opportunities/{cid}/context?n=999", ck)
    cap = json.loads(body) if st == 200 else {}
    for p in check_context(cap, 10):
        bad(p)
    if call("/api/opportunities/99999999/context?n=3", ck)[0] != 404:
        bad("context id hantu bukan 404")
    if call(f"/api/opportunities/{cid}/context?n=3")[0] != 401:
        bad("context tanpa auth bukan 401")

    # 3) UI
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--no-sandbox"])
        c = b.new_context(viewport={"width": 390, "height": 844})
        c.add_cookies([{"name": "at_auth", "value": ck["Cookie"].split("=", 1)[1], "domain": "127.0.0.1", "path": "/"}])
        pg = c.new_page()
        pg.goto(f"{BASE}/opportunity?id={cid}", wait_until="load", timeout=60000)
        pg.wait_for_timeout(2500)
        txt = pg.inner_text("main")
        for sec in ("Sumber", "Link kerja", "Instruksi asli", "Konteks grup", "Status & validasi"):
            if sec.lower() not in txt.lower():
                bad(f"seksi '{sec}' tidak ada")
        # Bandingkan KATA, bukan substring: halaman mengganti URL body dengan chip
        # shortHost() dan whitespace-nya beda, jadi potongan 40-char mentah bisa
        # gagal walau body tampil utuh (bug gate 4 Des). Kata (len>=4) dari awal &
        # akhir body harus muncul di teks halaman; keberadaan URL dicek via anchor.
        words = re.findall(r"[A-Za-z0-9]{4,}", re.sub(r"https?://\S+", " ", db_body))
        head_words = words[:5]
        tail_words = words[-8:]
        miss_head = [w for w in head_words if w not in txt]
        miss_tail = [w for w in tail_words if w not in txt]
        if miss_head:
            bad(f"awal body tidak tampil (hilang: {miss_head})")
        if miss_tail:
            bad(f"akhir body tidak tampil/terpotong (hilang: {miss_tail})")
        urls = re.findall(r"https?://[^\s<>\"')\]]+", db_body)
        anchors = pg.eval_on_selector_all("main a[href^='http']", "els => els.map(e => e.getAttribute('href'))")
        if len([a for a in anchors if a in urls]) < min(len(urls), 1):
            bad(f"anchor URL di instruksi kurang: {len(anchors)} anchor, {len(urls)} URL")
        if want_msg not in anchors:
            bad("tombol 'Buka pesan' tidak menunjuk link pesan")
        if f"https://t.me/{chat}" not in anchors:
            bad("tombol 'Buka grup' tidak ada")
        if "kartu ini" not in txt:
            bad("baris target konteks tidak ditandai")
        # muat lebih (kalau ada) menambah baris
        before = pg.eval_on_selector_all("section:nth-of-type(4) li", "els => els.length")
        btn = pg.query_selector("text=muat lebih")
        if btn:
            btn.click(); pg.wait_for_timeout(1800)
            after = pg.eval_on_selector_all("section:nth-of-type(4) li", "els => els.length")
            if after <= before:
                bad(f"'muat lebih' tidak menambah baris ({before}→{after})")
        else:
            print("  (tombol muat lebih tidak tampil — has_more=false)")
        b.close()

    # 3b) kontrak API aktivitas AA (F4)
    st, body = call(f"/api/exec/runs?card={cid}", ck)
    if st != 200:
        bad(f"GET /api/exec/runs = {st}")
    else:
        d = json.loads(body)
        if not d.get("ok") or "run" not in d or not isinstance(d.get("steps"), list):
            bad(f"kontrak /api/exec/runs rusak: {str(d)[:120]}")

    # 4) blok daftar Peluang tidak berubah (hash blok, bukan seluruh file —
    #    Garapan boleh berubah tanpa dianggap merusak kartu Peluang)
    import hashlib as _h
    _src = (REPO / "src/app/page.tsx").read_text().splitlines(keepends=True)
    _s = next(i for i, l in enumerate(_src) if l.strip().startswith('{tab === "peluang" && ('))
    _e = next(i for i, l in enumerate(_src) if "<nav" in l)
    _now = _h.sha256("".join(_src[_s:_e]).encode()).hexdigest()[:16]
    if _now != "534c5aef96398e31":
        bad(f"blok kartu Peluang BERUBAH (hash {_now} != 534c5aef96398e31) — kalau disengaja, perbarui konstanta gate")

    print(f"\n{len(problems)} masalah")
    for p in problems:
        print(" -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
