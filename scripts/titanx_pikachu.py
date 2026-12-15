#!/usr/bin/env python3
"""Cron trade Titan testnet — akun executor1 saja.

Alur: gate `trade-lab/scan.py` (satu tempat, sudah punya MIN_VOTE/ATR/RR/NET) ->
nol kandidat = nol trade -> cek kill_switch + cap posisi + sesi (auto login ulang) ->
entry market order + TP/SL -> verify posisi benar-benar nempel -> jurnal.

Quiet by design: kalau tak ada kandidat / tak ada aksi, stdout kosong (cron suppressed).
Exit code selalu 0 kecuali crash — cron tak perlu alarm untuk "pasar sepi".

Pakai:
  titanx_executor1.py              # run normal
  titanx_executor1.py --dry-run    # scan + keputusan saja, nol order
  titanx_executor1.py --selfcheck  # assert tanpa jaringan
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJ = Path("./workspace/titanx")
PY = "python3"
PORT = 9311
ACC = "executor1"
CAP_POS = int(os.environ.get("CAP_POS", 2))   # maks posisi terbuka bersamaan (CAP_POS=3 utk uji entry saat cap penuh)
NOTIONAL = 2000.0           # USD per entry (margin ~$200 @10x isolated); naikkan kalau mau volume lebih
PREC = {"BTC": 5, "ETH": 4, "SOL": 2, "CC": 0}
LOG = PROJ / "logs" / "trades.jsonl"


def _sh(args, timeout=240, env_extra=None):
    env = dict(os.environ)
    env["DISPLAY"] = ":99"
    if env_extra:
        env.update(env_extra)
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as e:
        # Tab Chrome beku = pos_check.py menggantung. Dulu ini melempar keluar dari
        # main() → cron mati dengan traceback 5x/hari. Sekarang jadi hasil kosong
        # yang jujur: stdout/stderr sintetis + returncode 124 (kontrak subprocess).
        out = (e.stdout or b"") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = (e.stderr or b"") if isinstance(e.stderr, bytes) else (e.stderr or "")
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        return subprocess.CompletedProcess(
            args, 124, out, (err + f"\nTIMEOUT {timeout}s: {' '.join(map(str, args[:3]))}").strip()
        )


def port_up():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=3) as r:
            return b"Browser" in r.read()
    except Exception:
        return False


def ensure_chrome():
    """Chrome mati = launch ulang (profil utuh). --no-sandbox WAJIB sebagai root."""
    if port_up():
        return True
    chrome = sorted(Path("./.cache/ms-playwright").glob("chromium-*/chrome-linux64/chrome"))
    if not chrome:
        return False
    subprocess.Popen(
        [str(chrome[-1]), "--no-sandbox", f"--remote-debugging-port={PORT}",
         "--remote-allow-origins=*", f"--user-data-dir={PROJ}/profiles/{ACC}",
         "--no-first-run", "--no-default-browser-check", "--disable-gpu",
         "--window-size=1280,900", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "DISPLAY": ":99"}, start_new_session=True)
    for _ in range(40):
        time.sleep(1)
        if port_up():
            return True
    return False


def pos_state(market="btc-usdcx"):
    r = _sh([PY, str(PROJ / "pos_check.py"), str(PORT), market], timeout=180)
    try:
        o = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        o = None
    # BUG 2026-11-30: pos_check.py cetak `null` kalau SEMUA eval CDP gagal (tab beku /
    # app belum hydrate). json.loads('null') = None -> dulu return None lalu `st.get()`
    # meledak AttributeError tiap tick (5 run gagal). Normalisasi ke bentuk default.
    if not isinstance(o, dict):
        return {"sess": False, "acct": False, "pos": [],
                "err": ((r.stdout or "") + (r.stderr or ""))[-300:] or "pos_check: nol output"}
    o.setdefault("sess", False)
    o.setdefault("acct", False)
    o.setdefault("pos", [])
    return o


def login_once():
    r = _sh([PY, str(PROJ / "titanx.py"), "--testnet"], timeout=300, env_extra={"ACC": ACC})
    return (r.stdout or "") + (r.stderr or "")


def scan():
    r = _sh([PY, str(PROJ / "trade-lab" / "scan.py")], timeout=180)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"markets": [], "err": (r.stdout or r.stderr)[-300:]}


def best_candidate(markets):
    ok = [m for m in markets if m.get("verdict") == "LOLOS"]
    if not ok:
        return None
    # ponytail: pilih R:R tertinggi; tie -> net_pct. Bukan "paling sering menang".
    return max(ok, key=lambda m: (m.get("rr", 0), m.get("net_pct", 0)))


def size_for(cand):
    base = cand["market"].split("-")[0]
    n = NOTIONAL / float(cand["entry"])
    q = 10 ** PREC.get(base, 4)
    n = int(n * q) / q
    return f"{n:.{PREC.get(base, 4)}f}"


def journal(row):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main():
    dry = "--dry-run" in sys.argv
    cfg = json.loads((PROJ / "config.json").read_text())
    if cfg.get("kill_switch"):
        print("kill_switch aktif — nol aksi")
        return 0

    sc = scan()
    cand = best_candidate(sc.get("markets", []))
    if not cand:
        return 0  # pasar sepi = diam, bukan alarm
    if dry:
        print(f"[dry] kandidat {cand['market']} {cand['side']} entry={cand['entry']} "
              f"tp={cand['tp']} sl={cand['sl']} rr={cand['rr']} net={cand['net_pct']}%")
        return 0

    if not ensure_chrome():
        print(f"GAGAL: Chrome {PORT} tak mau hidup")
        return 0

    st = pos_state(cand["market"].lower())
    # login Titan butuh 2 run: run-1 berhenti di /u/passkey-enrollment, run-2 baru tempel sesi.
    for _ in range(3):
        if st.get("sess") and st.get("acct"):
            break
        login_once()
        st = pos_state(cand["market"].lower())
    if not (st.get("sess") and st.get("acct")):
        print(f"SKIP: sesi mati walau login ulang ({cand['market']})")
        return 0

    pos = st.get("pos") or []
    if len(pos) >= CAP_POS:
        return 0  # cap penuh, tunggu posisi ditutup TP/SL
    sym = cand["market"].split("-")[0]
    if any(sym in p for p in pos):
        return 0  # sudah ada posisi di market ini, jangan tumpuk

    size = size_for(cand)
    r = _sh([PY, str(PROJ / "titanx.py"), "--trade", size, cand["side"],
             cand["market"].lower(), str(cand["tp"]), str(cand["sl"])],
            timeout=300, env_extra={"ACC": ACC})
    out = (r.stdout or "") + (r.stderr or "")

    st2 = pos_state(cand["market"].lower())
    hit = [p for p in (st2.get("pos") or []) if sym in p]
    verified = bool(hit)
    # TP/SL wajib nempel. 2026-11-23 ada entry tanpa TP/SL yang tetap dilaporkan OK.
    tpsl_ok = tpsl_state(out)
    # Posisi tumpuk: baca posisi bisa telat render -> entry menambah ke posisi lama.
    stacked = bool(hit) and size_stacked(hit[0], size)
    # verified = satu-satunya bukti nyata; string output cuma sinyal tambahan.
    ok = verified and tpsl_ok and not stacked

    journal({"ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "market": cand["market"], "side": cand["side"], "size": size,
             "entry": cand["entry"], "tp": cand["tp"], "sl": cand["sl"],
             "rr": cand["rr"], "net_pct": cand["net_pct"],
             "trade_ok": ok, "verified": verified, "tpsl_ok": tpsl_ok, "stacked": stacked,
             "pos_row": hit[0] if hit else None, "raw": out[-400:]})

    head = "OK" if ok else "PERIKSA"
    print(f"{head} {cand['market']} {cand['side']} {size} @~{cand['entry']} "
          f"TP {cand['tp']} / SL {cand['sl']} (R:R {cand['rr']}, net {cand['net_pct']}%)")
    if ok:
        # tracker v2 auto-log — trade verified + TP/SL nempel = bukti nyata
        try:
            sys.path.insert(0, "./scripts")
            from hat_log_task import log_task
            n = log_task("titanx", "TP-SL")
            print(f"📋 tracker v2: {n} task titanx di-log (auto)") if n else None
        except Exception as e:
            print(f"⚠️ tracker log skipped: {e}", file=sys.stderr)
    if not verified:
        print("  ! posisi tak terbaca setelah entry — cek manual: pos_check.py 9311")
    if verified and not tpsl_ok:
        print("  ! TP/SL TIDAK terpasang — posisi terbuka tanpa proteksi, pasang manual sekarang")
    if stacked:
        print(f"  ! posisi TUMPUK di {cand['market']} — size tergabung dengan posisi lama")
    if not ok:
        print("  " + " ".join(out.split())[-250:])
    return 0


def tpsl_state(out):
    """True kalau baris `tpsl: {...}` di stdout titanx.py bilang verify=SET."""
    m = re.search(r"tpsl:\s*(\{.*\})", out)
    if not m:
        return False
    try:
        return json.loads(m.group(1)).get("verify") == "SET"
    except Exception:
        return False


def size_stacked(row, size):
    """True kalau ukuran posisi di baris DOM jauh melebihi size yang kita minta."""
    n = re.search(r"Isolated ([\d,]*\.?\d+)", row or "")
    if not n:
        return False
    try:
        return float(n.group(1).replace(",", "")) > float(size) * 1.5
    except Exception:
        return False


def _selfcheck():
    assert size_for({"market": "BTC-USDCX", "entry": 74500}) == "0.02684", size_for(
        {"market": "BTC-USDCX", "entry": 74500})
    assert size_for({"market": "CC-USDCX", "entry": 0.1133}) == "17652"
    m = [{"verdict": "TOLAK"}, {"verdict": "LOLOS", "rr": 1.2, "net_pct": 0.3, "market": "ETH-USDCX"},
         {"verdict": "LOLOS", "rr": 2.0, "net_pct": 0.1, "market": "SOL-USDCX"}]
    assert best_candidate(m)["market"] == "SOL-USDCX"
    assert best_candidate([{"verdict": "TOLAK"}]) is None
    # TP/SL terpasang vs gagal pasang
    assert tpsl_state('tpsl: {"tp": "1840", "sl": "1762.5", "verify": "SET"}') is True
    assert tpsl_state('tpsl: {"err": "editor-tpsl-tak-ketemu (baris ETH: NOBTN)"}') is False
    assert tpsl_state("tanpa baris tpsl") is False
    # deteksi posisi tumpuk (kasus 2026-11-23: minta 1.1602, baris jadi 2.3278)
    assert size_stacked("ETH Short 10× Isolated 2.3278 ETH ≈ $4,014.29", "1.1602") is True
    assert size_stacked("ETH Short 10× Isolated 1.1856 ETH ≈ $1,999.50", "1.1602") is False
    assert size_stacked("baris tanpa angka", "1.0") is False
    print("selfcheck ok")


if __name__ == "__main__":
    if "--selfcheck" in sys.argv:
        _selfcheck()
    else:
        sys.exit(main())
