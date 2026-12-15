#!/usr/bin/python3
"""Gate F5a — jalur ACC/antrean/batal executor lewat HTTP (bukan UI).

Kenapa ada: suite `test-exec-suite.py` menguji LOGIKA executor, bukan jalur
HTTP yang dipakai UI. Bug nyata 3 Des 2026: kartu yang di-ACC HILANG dari UI
(tidak ada view, tidak ada chip) dan tombol Auto tidak punya permukaan batal.
Skrip ini menjaga kontrak HTTP-nya: auth 3 jalur, transisi acc/queue/cancel,
negatif 404, dan pemulihan state.

Pakai: /usr/bin/python3 scripts/test-f5a-gates.py [-v]
Exit 0 semua lulus, 1 ada yang gagal. State DB dipulihkan di finally.
"""
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("HAT_DB", REPO / "data" / "airdrop.db"))
BASE = os.environ.get("HAT_BASE", "http://127.0.0.1:3112")
ENVFILE = Path(os.environ.get("HAT_ENV", "./.env.local"))
EPOCHFILE = REPO / "data" / "auth-epoch"
VERBOSE = "-v" in sys.argv

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    if VERBOSE or not ok:
        print(("  ok   " if ok else "  FAIL ") + name + (f" — {detail}" if detail else ""))


def call(path, method="GET", body=None, headers=None):
    h = {"Content-Type": "application/json"} if body else {}
    h.update(headers or {})
    req = urllib.request.Request(
        BASE + path, method=method,
        data=json.dumps(body).encode() if body else None, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def cookie_token():
    env = ENVFILE.read_text()
    pin = re.search(r"APP_PIN=(\S+)", env).group(1).strip("\"'")
    epoch = EPOCHFILE.read_text().strip()
    return hashlib.sha256(f"at:{pin}:{epoch}".encode()).hexdigest()[:32]


def bearer():
    env = ENVFILE.read_text()
    return re.search(r"CRON_TOKEN=(\S+)", env).group(1)


def main():
    st, _ = call("/api/health")
    if st != 200:
        print(f"service tidak hidup di {BASE} (health={st})")
        return 1

    ck = cookie_token()
    ck_headers = {"Cookie": f"at_auth={ck}"}
    br_headers = {"Authorization": f"Bearer {bearer()}"}

    # --- auth matrix -------------------------------------------------------
    check("queue tanpa auth = 401", call("/api/exec/queue")[0] == 401)
    check("queue Bearer = 200", call("/api/exec/queue", headers=br_headers)[0] == 200)
    check("queue cookie sah = 200", call("/api/exec/queue", headers=ck_headers)[0] == 200)
    check("queue cookie ngawur = 401",
          call("/api/exec/queue", headers={"Cookie": "at_auth=" + "0" * 32})[0] == 401)

    st, body = call("/api/exec/queue", headers=br_headers)
    payload = json.loads(body) if st == 200 else {}
    for field in ("ok", "enabled", "identity", "daily_max", "done_today", "lock", "cards"):
        check(f"payload queue punya '{field}'", field in payload)
    check("card queue punya id+name", all(
        {"id", "name"} <= set(c) for c in payload.get("cards", [])))

    # --- transisi status ---------------------------------------------------
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    card = db.execute(
        "SELECT id,name,status,llm_evaluated,updated_at FROM opportunities "
        "WHERE status='new' ORDER BY id DESC LIMIT 1").fetchone()
    if not card:
        print("tidak ada kartu status=new untuk diuji")
        return 1
    rq_before = db.execute("SELECT value FROM settings WHERE key='research_queue'").fetchone()
    try:
        # V1 (3 Des): 🚀 Auto → `valid` (gerbang validasi), BUKAN `acc`.
        st, _ = call("/api/opportunities", "POST", {"id": card["id"], "action": "acc"}, ck_headers)
        check("acc kartu new = 200", st == 200, f"status={st}")
        row = db.execute("SELECT status FROM opportunities WHERE id=?", (card["id"],)).fetchone()
        check("status jadi valid (bukan acc)", row["status"] == "valid", row["status"])

        _, body = call("/api/exec/queue", headers=br_headers)
        ids = [c["id"] for c in json.loads(body).get("cards", [])]
        check("kartu TIDAK masuk antrean exec", card["id"] not in ids, str(ids))
        _, body = call("/api/exec/validate", headers=br_headers)
        vcards = [c["id"] for c in json.loads(body).get("cards", [])]
        check("kartu muncul di gerbang validasi", card["id"] in vcards, str(vcards))
        check("promote tanpa verdict ready = 409",
              call("/api/exec/validate", "POST", {"id": card["id"], "action": "promote"}, ck_headers)[0] == 409)
        check("acc kartu yang sudah valid = 404",
              call("/api/opportunities", "POST", {"id": card["id"], "action": "acc"}, ck_headers)[0] == 404)
        check("acc id hantu = 404",
              call("/api/opportunities", "POST", {"id": 99999999, "action": "acc"}, ck_headers)[0] == 404)

        st, _ = call("/api/exec/validate", "POST", {"id": card["id"], "action": "cancel"}, ck_headers)
        check("cancel dari gerbang = 200", st == 200, f"status={st}")
        row = db.execute("SELECT status FROM opportunities WHERE id=?", (card["id"],)).fetchone()
        check("cancel balik ke new", row["status"] == "new", row["status"])
        _, body = call("/api/exec/queue", headers=br_headers)
        check("antrean kosong lagi",
              card["id"] not in [c["id"] for c in json.loads(body).get("cards", [])])
        check("cancel kartu non-valid = 400",
              call("/api/exec/validate", "POST", {"id": card["id"], "action": "cancel"}, ck_headers)[0] == 400)

        # Jejak audit: log_event dulu menulis kind='validate' yang DITOLAK CHECK
        # constraint lalu ditelan `except: pass` → validasi tak pernah muncul di
        # exec_events. Uji dengan skema nyata (memory DB) supaya regresi ketahuan.
        import importlib.util
        spec = importlib.util.spec_from_file_location("hv_check", REPO / "scripts" / "hat-validate.py")
        hv = importlib.util.module_from_spec(spec); spec.loader.exec_module(hv)
        tmp = sqlite3.connect(":memory:")
        tmp.execute("CREATE TABLE exec_events(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, kind TEXT CHECK (kind IN ('start','step','done','fail','gate','park','kill','notice')), card TEXT, detail TEXT)")
        hv.log_event(tmp, "uji", "no_template")
        row = tmp.execute("SELECT kind,detail FROM exec_events").fetchone()
        check("validate tercatat di exec_events (kind gate)", row is not None and row[0] == "gate", str(row))
        check("detail event berawalan validate", bool(row) and row[1].startswith("validate "), str(row))

        # unacc harus menerima `valid` (kartu yang nyangkut di gerbang bisa dibatalkan)
        call("/api/opportunities", "POST", {"id": card["id"], "action": "acc"}, ck_headers)
        st, _ = call("/api/opportunities", "POST", {"id": card["id"], "action": "unacc"}, ck_headers)
        check("unacc kartu valid = 200", st == 200, f"status={st}")
        row = db.execute("SELECT status FROM opportunities WHERE id=?", (card["id"],)).fetchone()
        check("unacc balik ke new", row["status"] == "new", row["status"])
        check("unacc kartu non-acc = 404",
              call("/api/opportunities", "POST", {"id": card["id"], "action": "unacc"}, ck_headers)[0] == 404)
    finally:
        db.execute("UPDATE opportunities SET status=?,llm_evaluated=?,updated_at=? WHERE id=?",
                   (card["status"], card["llm_evaluated"], card["updated_at"], card["id"]))
        if rq_before:
            db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('research_queue',?)",
                       (rq_before["value"],))
        else:
            db.execute("DELETE FROM settings WHERE key='research_queue'")
        db.commit()
        row = db.execute("SELECT status FROM opportunities WHERE id=?", (card["id"],)).fetchone()
        check("state kartu dipulihkan", row["status"] == card["status"], row["status"])

    # --- invariant produksi ------------------------------------------------
    lock = db.execute("SELECT value FROM settings WHERE key='exec_lock'").fetchone()
    check("exec_lock bersih (0/kosong)",
          lock is None or str(lock["value"]).strip() in ("", "0"), str(lock["value"] if lock else None))
    bad = db.execute("SELECT COUNT(*) c FROM opportunities WHERE status NOT IN "
                     "('new','valid','acc','garap','dup','skip','done','batal')").fetchone()["c"]
    check("tidak ada status liar", bad == 0, f"{bad} baris")

    fails = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(fails)}/{len(results)} lulus")
    if fails:
        print("gagal: " + ", ".join(fails))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
