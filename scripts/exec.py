#!/usr/bin/env python3
"""hat-exec — F5b executor cron (rebuild-final 26 Nov; gabungan versi arsip + rebuild).

Membaca kartu status='acc' → cocokkan host vs template aa (by domain) →
aa quest import + run → parse envelope + exit code → exec_events + tulis balik kartu.
Sunyi kecuali: ✅ sukses dan 🚨 alarm (cron no-agent deliver stdout).

Env override (uji): HAT_DB, HAT_QUEST_DIR, HAT_AA_BIN, HAT_PROOF_DIR, HAT_KILL.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

HOME = Path.home()
AA_HOME = str(HOME / ".airdrop-agent")
AA_BIN = os.environ.get("HAT_AA_BIN", str(Path("aa")))
PROOF_DIR = Path(os.environ.get("HAT_PROOF_DIR", str(HOME / ".airdrop-agent/proofs")))
KILL_FILE = Path(os.environ.get("HAT_KILL", str(HOME / ".airdrop-agent/KILL")))
QUEST_DIR = Path(os.environ.get("HAT_QUEST_DIR", str(HOME / ".airdrop-agent/quests")))
DB_PATH = os.environ.get("HAT_DB", str(Path("data/airdrop.db")))

EXCLUDED_TEMPLATES = {"sepolia-daily", "discord-role", "galxe-daily"}
MAX_PER_RUN = 1        # serial ketat: satu kartu per tick
LOCK_TTL = 900         # 15 menit — lock lebih tua dianggap basi (run mati)
RUN_TIMEOUT = 420      # 7 menit per quest
STREAK_PARK = 3
EVENT_KINDS = ("start", "step", "done", "fail", "gate", "park", "kill", "notice")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def host_of(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    for p in ("www.", "app.", "testnet.", "devnet."):
        if h.startswith(p):
            h = h[len(p):]
    return h


def load_templates() -> list:
    out = []
    for p in sorted(QUEST_DIR.glob("*.yaml")):
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^id:\s*(\S+)", txt, re.M)
        qid = m.group(1) if m else p.stem
        m = re.search(r"^url:\s*(\S+)", txt, re.M)
        url = m.group(1) if m else ""
        if qid in EXCLUDED_TEMPLATES or not url.startswith("http"):
            continue
        out.append({
            "id": qid, "file": str(p), "host": host_of(url), "url": url,
            "wallet": bool(re.search(r"^- wallet:", txt, re.M)),
        })
    return out


def match_template(card_links: list, templates: list):
    hosts = [h for h in (host_of(u) for u in card_links if isinstance(u, str)) if h]
    for tpl in templates:
        th = tpl["host"]
        if not th:
            continue
        for ch in hosts:
            if ch == th or ch.endswith("." + th) or th.endswith("." + ch):
                return tpl
    return None


def aa_call(args: list) -> tuple:
    """`aa <args>` → (rc, envelope_dict_or_None, raw_tail)."""
    env = dict(os.environ)
    env["AIRDROP_HOME"] = AA_HOME
    try:
        r = subprocess.run([AA_BIN] + args, cwd=str(Path("vendor/airdrop-agent")),
                           capture_output=True, text=True, timeout=RUN_TIMEOUT, env=env)
        rc, raw = r.returncode, ((r.stdout or "") + (r.stderr or ""))
    except subprocess.TimeoutExpired:
        return 3, None, f"timeout {RUN_TIMEOUT}s"
    try:
        return rc, json.loads(r.stdout), raw
    except ValueError:
        return rc, None, raw[-300:]


def aa_import(tpl) -> tuple:
    """True kalau terpasang (ok, atau 'quest exists' — already-imported bukan gagal)."""
    rc, env_j, raw = aa_call(["quest", "import", tpl["file"]])
    if env_j and env_j.get("ok"):
        return True, ""
    err = str((env_j or {}).get("error") or raw)
    if "quest exists" in err:
        return True, "already-imported"
    return False, f"rc={rc} {err[:200]}"


def latest_proof(since_ts: float):
    best = (0.0, "")
    try:
        for p in PROOF_DIR.glob("*.png"):
            m = p.stat().st_mtime
            if m >= since_ts and m > best[0]:
                best = (m, p.name)
    except OSError:
        pass
    return best[1] or None


import shutil  # noqa: E402

AIRDROP_ROOT = os.environ.get("HAT_AIRDROP_ROOT", "./workspace")
TEMPLATE_DIR = os.environ.get("HAT_TEMPLATE_DIR", "./templates/_template")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or f"airdrop-{int(time.time())}"


def _resolve_slug(base: str, opp_id: int) -> str:
    """Folder dipakai ulang HANYA kalau meta.json tracker_project_id cocok; selain itu suffix."""
    slug = base
    for n in range(2, 100):
        meta_path = os.path.join(AIRDROP_ROOT, slug, "meta.json")
        if not os.path.exists(meta_path):
            return slug
        try:
            if json.load(open(meta_path)).get("tracker_project_id") == opp_id:
                return slug
        except Exception:
            pass
        slug = f"{base}-{n}"
    return f"{base}-{int(time.time())}"


def ensure_workspace(db, opp_id: int, card_name: str):
    """Project row + folder workspace untuk kartu acc. Return (path, project_id) atau (None, None)."""
    # sudah ada project utk kartu ini?
    row = db.execute("SELECT id, workspace FROM projects WHERE opp_id=? ORDER BY id LIMIT 1", (opp_id,)).fetchone()
    if row:
        return row[1] or None, row[0]
    slug = _resolve_slug(_slugify(card_name), opp_id)
    final_dir = os.path.join(AIRDROP_ROOT, slug)
    now = now_iso()
    try:
        os.makedirs(AIRDROP_ROOT, exist_ok=True)
        if not os.path.exists(final_dir):
            tmp_dir = os.path.join(AIRDROP_ROOT, f".tmp-{slug}")
            shutil.rmtree(tmp_dir, ignore_errors=True)
            if os.path.isdir(TEMPLATE_DIR):
                shutil.copytree(TEMPLATE_DIR, tmp_dir)
            else:
                os.makedirs(tmp_dir, exist_ok=True)
            # substitusi placeholder sederhana di file teks template
            for root, _dirs, files in os.walk(tmp_dir):
                for fn in files:
                    p = os.path.join(root, fn)
                    try:
                        text = open(p, encoding="utf-8").read()
                        if "{{" in text:
                            text = (text.replace("{{NAME}}", card_name).replace("{{SLUG}}", slug)
                                        .replace("{{TYPE}}", "airdrop").replace("{{CREATED}}", now)
                                        .replace("{{NOW}}", now).replace("{{PATH}}", final_dir)
                                        .replace("{{CHAINS}}", "[]").replace("{{DEADLINE}}", ""))
                            open(p, "w", encoding="utf-8").write(text)
                    except Exception:
                        pass  # binary — skip
            os.rename(tmp_dir, final_dir)  # atomic
        meta_path = os.path.join(final_dir, "meta.json")
        meta = {}
        try:
            meta = json.load(open(meta_path))
        except Exception:
            pass
        meta["tracker_project_id"] = opp_id
        meta["name"] = card_name
        json.dump(meta, open(meta_path, "w"), indent=2)
        cur = db.execute(
            "INSERT INTO projects (opp_id, name, url, category, status, created_at, updated_at, workspace) "
            "VALUES (?,?,?,?, 'active', ?, ?, ?)",
            (opp_id, card_name[:80], "", "other", now, now, final_dir))
        db.commit()
        return final_dir, cur.lastrowid
    except Exception as e:
        # folder gagal ≠ eksekusi gagal — lanjut tanpa workspace (pola "folder manual")
        print(f"⚠️ hat-exec: workspace gagal ({type(e).__name__}: {str(e)[:60]}) — eksekusi lanjut tanpa folder")
        return None, None


def copy_proof_to_workspace(db, opp_id: int, proof_name: str | None):
    """Salin bukti PNG ke <workspace>/artifacts/ — evidence ikut project."""
    if not proof_name:
        return None
    row = db.execute("SELECT workspace FROM projects WHERE opp_id=? ORDER BY id LIMIT 1", (opp_id,)).fetchone()
    if not row or not row[0]:
        return None
    ws = row[0]
    try:
        src = os.path.join(str(PROOF_DIR), proof_name)
        if not os.path.isfile(src):
            return None
        dest_dir = os.path.join(ws, "artifacts")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, proof_name)
        if not os.path.exists(dest):
            shutil.copy2(src, dest)
        return dest
    except Exception:
        return None


def main() -> int:
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.execute("PRAGMA busy_timeout=5000")
    st = {}

    def setting(key, default=""):
        if key not in st:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            st[key] = row[0] if row else default
        return st[key]

    def set_setting(key, value):
        st[key] = value
        db.execute("INSERT INTO settings(key, value) VALUES(?,?) "
                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def event(kind, card, detail):
        assert kind in EVENT_KINDS, kind
        db.execute("INSERT INTO exec_events(at, kind, card, detail) VALUES(?,?,?,?)",
                   (now_iso(), kind, card, detail))

    def finish(code: int) -> int:
        set_setting("exec_lock", "0")  # lock SELALU lepas — termasuk cabang alarm/crash
        db.commit()
        db.close()
        return code

    # Gate 1 — KILL switch (paling keras)
    if KILL_FILE.exists():
        event("kill", None, f"KILL file ada ({KILL_FILE}) — eksekusi dihentikan")
        print(f"🚨 hat-exec: KILL SWITCH aktif ({KILL_FILE}) — semua eksekusi berhenti. "
              "Hapus file itu untuk lanjut.")
        return finish(1)

    # Gate 2 — executor mati
    if setting("exec_enabled") != "1":
        return finish(0)
    # Gate 3 — parkir (fail streak)
    fails = int(setting("exec_fail_streak", "0") or 0)
    if fails >= STREAK_PARK:
        return finish(0)
    # Gate 4 — lock serial
    lock = float(setting("exec_lock", "0") or 0)
    if lock and (time.time() - lock) < LOCK_TTL:
        return finish(0)
    # Gate 5 — kuota harian (hanya kartu via exec hari ini)
    daily_max = int(setting("exec_daily_max", "5") or 5)
    done = db.execute(
        "SELECT COUNT(*) FROM opportunities WHERE status='done' AND updated_at LIKE ? "
        "AND proof_json LIKE '%\"via\":\"exec\"%'", (today_utc() + "%",)).fetchone()[0]
    if done >= daily_max:
        return finish(0)
    # Gate 6 — antrean kosong
    queue = db.execute(
        "SELECT id, name, links_json FROM opportunities WHERE status='acc' "
        "ORDER BY updated_at LIMIT 5").fetchall()
    if not queue:
        return finish(0)
    # Gate 7 — nol template kebaca
    templates = load_templates()
    if not templates:
        print(f"🚨 hat-exec: nol template kebaca di {QUEST_DIR}")
        return finish(1)

    identity = setting("exec_identity", "executor1") or "executor1"

    # Ambil kartu pertama yang punya template bisa-jalan (non-wallet);
    # kartu lain dapat event notice jujur, tetap di antrean.
    picked = None
    for card_id, card_name, links_json in queue[:MAX_PER_RUN]:
        try:
            links = json.loads(links_json or "[]")
        except ValueError:
            links = []
        tpl = match_template(links, templates)
        if not tpl:
            event("notice", card_name, "nol template cocok (domain belum dipetakan) — tetap di antrean")
            continue
        if tpl["wallet"]:
            event("notice", card_name, f"template {tpl['id']} butuh wallet — nunggu F5c (wm-sign)")
            continue
        picked = (card_id, card_name, tpl)
        break

    if not picked:
        db.commit()
        return finish(0)  # semua kartu ke-block gate yang jujur (notice sudah ditulis)

    card_id, card_name, tpl = picked
    # F8 pre-flight: validasi ulang halaman target SEBELUM eksekusi (template tidak dipercaya buta)
    pre = aa_call(["quest", "probe", tpl["url"], "--identity", identity])
    pre_data = (pre[1] or {}).get("data") or {} if isinstance(pre[1], dict) else {}
    pre_text = (pre_data.get("text") or "").lower()
    pre_ok = bool(pre_data) and pre_data.get("cf") in ("clear", "", None)
    if not pre_ok:
        # halaman mati/CF-blocked → skip + tandai stale + notif grup (kartu tetap antrean)
        db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                   (f"template_stale:{tpl['id']}", json.dumps({"at": now_iso(), "url": tpl["url"],
                                                               "cf": pre_data.get("cf"), "reason": "preflight gagal"})))
        event("notice", card_name, f"template {tpl['id']} STALE — preflight gagal (cf={pre_data.get('cf')}) — kartu tetap antrean")
        print(f"🚨 hat-exec: template {tpl['id']} basi/mati — halaman tidak siap (cf={pre_data.get('cf')}). Perlu rewrite.")
        return finish(0)
    event("notice", card_name, f"preflight OK — {tpl['url'][:60]}")
    db.commit()
    # Buat folder workspace ./workspace/<slug> + project row SEBELUM eksekusi
    # — sinkron "new project" operator: hasil aa terkumpul di tempat yang sama dgn garapan manual.
    ws_dir, project_id = ensure_workspace(db, card_id, card_name)
    if ws_dir:
        event("notice", card_name, f"workspace: {ws_dir} (project {project_id})")
        db.commit()
    set_setting("exec_lock", str(int(time.time())))
    db.commit()
    event("start", card_name, f"template {tpl['id']} · identity {identity}")
    db.commit()

    started = time.time()
    ok_imp, err_imp = aa_import(tpl)
    if ok_imp:
        rc, env_j, raw = aa_call(["quest", "run", tpl["id"], "--identity", identity])
    else:
        rc, env_j, raw = 3, None, f"import gagal: {err_imp}"
    parked = bool((env_j or {}).get("data", {}).get("parked")) if isinstance(env_j, dict) else False
    shot = latest_proof(started)

    if rc == 0 and not parked:
        proof = {"via": "exec", "template": tpl["id"], "identity": identity, "exit": 0,
                 "parked": False, "proof_file": shot, "at": now_iso()}
        ws_copy = copy_proof_to_workspace(db, card_id, shot)
        if ws_copy:
            proof["workspace_copy"] = ws_copy
        db.execute("UPDATE opportunities SET status='done', outcome='auto-exec selesai', "
                   "reward='', proof_json=?, updated_at=? WHERE id=?",
                   (json.dumps(proof)[:4000], now_iso(), card_id))
        set_setting("exec_fail_streak", "0")
        event("done", card_name, f"template {tpl['id']} sukses · proof {shot or '-'}")
        db.commit()
        print(f"✅ hat-exec: '{card_name}' selesai lewat {tpl['id']} (proof {shot or '-'})")
        return finish(0)
    if rc == 0 and parked:
        event("park", card_name, f"template {tpl['id']} parkir di step manual — kartu tetap di antrean")
        return finish(0)  # parkir itu hasil sah, bukan kegagalan
    if rc == 10:
        event("gate", card_name, f"butuh approval operator (exit 10) — {raw[-200:]}")
        print(f"🚨 hat-exec: kartu '{card_name}' butuh approval (exit 10). Lihat aa gate list.")
        return finish(0)
    if rc == 99:
        event("kill", card_name, "aa balik exit 99 — KILL switch aktif di sisi aa")
        print("🚨 hat-exec: aa exit 99 (KILL) — eksekusi berhenti. Cek ~/.airdrop-agent/KILL")
        return finish(1)

    # rc 2 (denied) / 3 (fail) / import gagal — streak naik, kartu tetap antre
    fails += 1
    set_setting("exec_fail_streak", str(fails))
    event("fail", card_name, f"exit {rc} · streak {fails}/{STREAK_PARK} · {raw[-300:]}")
    if fails >= STREAK_PARK:
        event("park", card_name, f"{STREAK_PARK}x gagal — executor parkir, nunggu operator")
    db.commit()
    print(f"🚨 hat-exec: '{card_name}' GAGAL (exit {rc}, streak {fails}/{STREAK_PARK}) — {raw[-160:]}")
    return finish(1)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 — cron boundary: crash harus jadi alarm, bukan traceback senyap
        print(f"🚨 hat-exec CRASH: {type(e).__name__}: {e}")
        sys.exit(1)
