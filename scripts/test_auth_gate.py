#!/usr/bin/env python3
"""Gate auth (2 Des 2026): buktikan tiga fail-open TIDAK bisa kembali.

Kenapa ada: audit F4 menemukan (a) `!pin → next()` membuka SELURUH app kalau
satu baris env hilang, (b) `!allowed` membuat jalur initData menerima akun
Telegram MANA PUN, (c) initData tanpa batas umur = replay selamanya. Ketiganya
tidak kelihatan dari UI — hanya dari kode + matriks HTTP.

Uji dua lapis:
  SUMBER — pola berbahaya tidak ada, pola pengganti ada (gagal tanpa server).
  HIDUP  — matriks HTTP ke service: owner 200, orang lain 401, initData basi
           401, tanpa kredensial 401, health 200.

Exit 0 = LULUS, 1 = GAGAL. Butuh TELEGRAM_BOT_TOKEN + TELEGRAM_ALLOWED_ID
dibaca dari env vault (tidak dicetak).
"""
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get("HAT_BASE", "http://127.0.0.1:3112")
ENVF = os.environ.get("HAT_ENV", "./.env.local")

fails = []


def cek(nama, ok, detail=""):
    print(f"{'✓' if ok else '✗'} {nama}" + (f" — {detail}" if detail else ""))
    if not ok:
        fails.append(nama)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def env():
    d = {}
    for line in open(ENVF, encoding="utf-8"):
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip().strip('"')
    return d


# ---------- lapis 1: sumber ----------
proxy = read("src/proxy.ts")
login = read("src/app/api/login/route.ts")
auth = read("src/lib/telegramAuth.ts")

cek(
    "S1 proxy: APP_PIN kosong = 503, bukan lolos",
    re.search(r"if \(!pin\) \{[\s\S]{0,400}?503", proxy) is not None
    and "if (!pin) return NextResponse.next()" not in proxy,
)
cek(
    "S2 proxy: whitelist wajib (nol `!allowed`)",
    "(!allowed ||" not in proxy and re.search(r"allowed && v\.userId === allowed", proxy) is not None,
)
cek(
    "S3 login: whitelist kosong = 401",
    re.search(r"if \(!allowed \|\| !v\.ok", login) is not None,
)
cek(
    "S4 login: cookie ditolak tanpa APP_PIN",
    re.search(r"if \(!process\.env\.APP_PIN\) \{[\s\S]{0,200}?503", login) is not None,
)
cek(
    "S5 verify: auth_date diperiksa (anti-replay)",
    "auth_date" in auth and re.search(r"age > maxAgeSeconds", auth) is not None,
)
# S6/S7 (2 Des): fitur "Keluar semua sesi" — token WAJIB terikat epoch, dan
# route revoke TIDAK boleh masuk daftar publik. Dua-duanya diam kalau rusak:
# tanpa epoch, revoke tidak mencabut apa pun; kalau publik, siapa pun bisa
# me-logout-kan operator (DoS).
epoch_src = read("src/lib/authEpoch.ts")
revoke_src = read("src/app/api/auth/revoke/route.ts")
cek(
    "S6 token terikat epoch (revoke bisa mencabut cookie)",
    "at:${pin}:${epoch}" in epoch_src and "rotateEpoch" in epoch_src,
)
cek(
    "S7 route revoke tidak publik + proxy pakai authToken bersama",
    '"/api/auth/revoke"' not in proxy and "authToken(" in proxy and "rotateEpoch()" in revoke_src,
)

# ---------- lapis 2: hidup ----------
e = env()
tok = e.get("TELEGRAM_BOT_TOKEN", "")
uid = e.get("TELEGRAM_ALLOWED_ID", "")
if not tok or not uid:
    cek("L0 env vault (token + whitelist) terbaca", False, "token/whitelist kosong")
else:

    def mk(user, age=0, bad=False):
        f = {
            "auth_date": str(int(time.time()) - age),
            "query_id": "AAgate",
            "user": json.dumps({"id": user}, separators=(",", ":")),
        }
        dcs = "\n".join(f"{k}={v}" for k, v in sorted(f.items()))
        secret = hmac.new(b"WebAppData", tok.encode(), hashlib.sha256).digest()
        h = "deadbeef" if bad else hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
        return urllib.parse.urlencode({**f, "hash": h})

    def get(path, init=None):
        r = urllib.request.Request(BASE + path)
        if init:
            r.add_header("X-Telegram-Init-Data", init)
        try:
            with urllib.request.urlopen(r, timeout=10) as x:
                return x.status
        except urllib.error.HTTPError as ex:
            return ex.code

    cek("L1 owner initData segar → 200", get("/api/opportunities", mk(int(uid))) == 200)
    cek("L2 akun Telegram lain → 401", get("/api/opportunities", mk(999999)) == 401)
    cek("L3 owner initData 2 hari → 401", get("/api/opportunities", mk(int(uid), age=172800)) == 401)
    cek("L4 hash palsu → 401", get("/api/opportunities", mk(int(uid), bad=True)) == 401)
    cek("L5 tanpa kredensial → 401", get("/api/opportunities") == 401)
    cek("L6 health publik → 200", get("/api/health") == 200)
    # L7: revoke tanpa kredensial harus 401. Kalau route ini pernah masuk
    # daftar publik, siapa pun di internet bisa mencabut sesi operator.
    req = urllib.request.Request(f"{BASE}/api/auth/revoke", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as x:
            l7 = x.status
    except urllib.error.HTTPError as ex:
        l7 = ex.code
    cek("L7 revoke tanpa kredensial → 401", l7 == 401, f"http={l7}")

print()
if fails:
    print(f"VERDICT: GAGAL ({len(fails)}): {fails}")
    sys.exit(1)
print("VERDICT: LULUS — fail-open terkunci, replay ditolak, akun lain ditolak.")
