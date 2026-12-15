"""Uji gate fix: hash-only, migrasi kolom, 409 jujur, guard stop/go."""
import json, os, sqlite3, sys, types
sys.path.insert(0, "./vendor/airdrop-agent")

import os as _os
_os.environ["AA_ALLOW_SHARED_POLL"] = "1"   # uji poll tanpa bot tracker nyata
from aa import config, db, gates, notify, guard
from aa.jsonio import Denied

ok = fail = 0
def chk(cond, name, extra=""):
    global ok, fail
    if cond: ok += 1; print(f"✅ {name}")
    else: fail += 1; print(f"❌ {name} {extra}")

# --- 0. migrasi + perms (sentuh db sekali)
before = [r["name"] for r in db.rows("PRAGMA table_info(gates)")]
chk("code" not in before, "kolom plaintext `code` hilang dari skema", before)
mode_db = oct(os.stat(db.DB_PATH).st_mode & 0o777)
mode_dir = oct(os.stat(config.DATA_DIR).st_mode & 0o777)
chk(mode_db == "0o600", f"state.sqlite3 600 (dapat {mode_db})")
chk(mode_dir == "0o700", f"data/ 700 (dapat {mode_dir})")

# --- 1. create tidak menyimpan plaintext, approve benar jalan
sent = []
_real_send_owner = notify.send_owner          # disimpan: dipakai lagi di kasus 3
notify.send_owner = lambda text, **kw: (sent.append(text), True)[1]
gid = gates.create("tx", f"UJI-{os.getpid()} kirim 0.001", {"to": "0xTEST", "amount": "0.001", "nonce": os.getpid()})
row = db.one("SELECT * FROM gates WHERE id=?", (gid,))
chk("code" not in row, "row gate tanpa kolom code")
chk(bool(row["code_hash"]) and len(row["code_hash"]) == 64, "code_hash sha256 tersimpan")
chk(sent and "APPROVAL" in sent[0], "notif gate terkirim (dimock)")
code = sent[0].split("aa gate approve")[1].split()[1].split("</code>")[0].strip()
chk(len(code) == 6, f"kode 6 char dari notif ({code})")

# kode salah → Denied, status tetap pending
try:
    gates.approve(gid, "WRONG1"); chk(False, "kode salah harus ditolak")
except Denied as e:
    chk("wrong code" in str(e), f"kode salah ditolak ({e})")
chk(db.one("SELECT status FROM gates WHERE id=?", (gid,))["status"] == "pending", "status tetap pending setelah kode salah")
# kode benar (lowercase → upper) → approved
chk(gates.approve(gid, code.lower())["status"] == "approved", "kode benar (lowercase) → approved")
db.execute("DELETE FROM gates WHERE id=?", (gid,))

# --- 2. 409 → Denied (bukan updated:{})
class FakeResp:
    status_code = 409
    def json(self): return {"ok": False, "error_code": 409, "description": "Conflict: terminated by other getUpdates request"}
import requests
orig_get = requests.get
requests.get = lambda *a, **k: FakeResp()
try:
    gates.poll_telegram(); chk(False, "409 harus raise")
except Denied as e:
    chk("409" in str(e) and "long-poll" in str(e), f"409 → Denied jelas ({str(e)[:60]}…)")

# --- 2b. ok:false non-409 → Denied
class R401(FakeResp):
    status_code = 401
    def json(self): return {"ok": False, "error_code": 401, "description": "Unauthorized"}
requests.get = lambda *a, **k: R401()
try:
    gates.poll_telegram(); chk(False, "401 harus raise")
except Denied as e:
    chk("401" in str(e), f"401 → Denied ({str(e)[:50]}…)")

# --- 2c. ok:true kosong → sukses senyap (bukan alarm palsu)
class REmpty(FakeResp):
    status_code = 200
    def json(self): return {"ok": True, "result": []}
requests.get = lambda *a, **k: REmpty()
res = gates.poll_telegram()
chk(res == {"updated": {}}, f"ok:true nol update → updated:{{}} (dapat {res})")

# --- 2d. perintah owner: approve salah + stop/go dalam satu batch
updates = [
    {"update_id": 1, "message": {"from": {"id": int(config.env("TG_OWNER_USER_ID"))}, "text": "approve 999999 ZZZZZZ"}},
    {"update_id": 2, "message": {"from": {"id": 42}, "text": "stop"}},                       # bukan owner
    {"update_id": 3, "message": {"from": {"id": int(config.env("TG_OWNER_USER_ID"))}, "text": "stop"}},
    {"update_id": 4, "message": {"from": {"id": int(config.env("TG_OWNER_USER_ID"))}, "text": "go"}},
]
class RUpd(FakeResp):
    status_code = 200
    def json(self): return {"ok": True, "result": updates}
requests.get = lambda *a, **k: RUpd()
res = gates.poll_telegram()
chk("999999" in res["updated"] and res["updated"]["999999"].startswith("error:"), f"gate tak ada → error per-item, batch lanjut ({res['updated'].get('999999')})")
chk(res["updated"].get("kill") == "off", f"stop→go: kill akhir off ({res['updated'].get('kill')})")
chk(not config.KILL_FILE.exists(), "KILL file tidak tertinggal")
requests.get = orig_get
# --- 3. kode gate tidak boleh jatuh ke grup saat owner id kosong
import importlib
from aa import notify as notify_mod
calls = []
notify_mod.send = lambda text, **kw: (calls.append(kw), True)[1]
notify_mod._send_with = lambda token, text, **kw: (calls.append({**kw, "via": "owner_bot"}), True)[1]
real_owner = notify_mod.owner_id
notify_mod.owner_id = lambda: ""
notify_mod.send_owner = _real_send_owner      # pulihkan implementasi asli
chk(notify_mod.send_owner("KODE RAHASIA") is False, "owner id kosong → send_owner False (tidak kirim)")
chk(calls == [], f"nol panggilan ke grup saat owner id kosong (dapat {calls})")
notify_mod.owner_id = real_owner
calls.clear()
notify_mod.send_owner("uji")
first = calls[0] if calls else {}
# Dua jalur sah: bot owner sendiri (via=_send_with) atau bot pelapor ke DM (to+topic="")
ok_route = (first.get("via") == "owner_bot" and first.get("to") == real_owner()) or (
    first.get("to") == real_owner() and first.get("topic") == "")
chk(ok_route, f"send_owner kirim ke DM owner (bukan grup) ({first})")
chk(first.get("to") == real_owner(), f"tujuan = owner id, bukan grup ({first.get('to')})")

# --- 4. guard shared-poller: dua poller pada token sama harus DITOLAK
_os.environ.pop("AA_ALLOW_SHARED_POLL", None)
try:
    gates._refuse_if_shared_poller(config.env("TG_REPORT_BOT_TOKEN"))
    chk(False, "token sama + tracker aktif harus raise")
except Denied as e:
    chk("DITOLAK" in str(e) or "ditolak" in str(e), f"guard shared-poller menolak ({str(e)[:45]}…)")
# token BEDA → boleh (bukan token tracker)
gates._refuse_if_shared_poller("123456:TOKEN-LAIN")
chk(True, "token beda → guard lewat")
# override sadar → boleh
_os.environ["AA_ALLOW_SHARED_POLL"] = "1"
gates._refuse_if_shared_poller(config.env("TG_REPORT_BOT_TOKEN"))
chk(True, "AA_ALLOW_SHARED_POLL=1 → guard lewat (sadar)")

print(f"\n{ok}/{ok+fail} lolos")
sys.exit(0 if fail == 0 else 1)
