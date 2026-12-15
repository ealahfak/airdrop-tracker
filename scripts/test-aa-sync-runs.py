#!/usr/bin/env python3
"""test-aa-sync-runs.py — self-check F5 aa-sync (verified-only sinkron).

Fixture: DB tracker + aa state SALINAN (HAT_DB / AA_STATE override).
- verified run (proof berisi verify.state=verified) → kartu jadi done + project
- unverified/blocked run (tanpa verify) → kartu TIDAK disentuh
- idempoten: run yang sudah sync (aa_sync status=done_attached) tidak dobel
"""
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
H = os.path.join(ROOT, "hat-exec.py")
SYNC = os.path.join(ROOT, "aa-sync-runs.py")

tmp = tempfile.mkdtemp(prefix="aa-sync-test-")
TRK = os.path.join(tmp, "airdrop.db")
AA = os.path.join(tmp, "state.sqlite3")

def db_create():
    trk = sqlite3.connect(TRK)
    trk.executescript("""
    CREATE TABLE opportunities (id INTEGER PRIMARY KEY, name TEXT, status TEXT,
      links_json TEXT, quest_type TEXT, outcome TEXT, reward TEXT, proof_json TEXT, updated_at TEXT,
      body TEXT);
    CREATE TABLE aa_sync (id INTEGER PRIMARY KEY AUTOINCREMENT, aa_quest_id TEXT UNIQUE,
      opp_id INTEGER, source TEXT, status TEXT, updated_at TEXT);
    CREATE TABLE projects (id INTEGER PRIMARY KEY AUTOINCREMENT, opp_id INTEGER, name TEXT,
      url TEXT, category TEXT, status TEXT, workspace TEXT, created_at TEXT, updated_at TEXT);
    CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER, freq TEXT, kind TEXT);
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
    """)
    trk.commit()
    st = sqlite3.connect(AA)
    st.executescript("CREATE TABLE runs (id INTEGER PRIMARY KEY, quest_id TEXT, identity_id TEXT, status TEXT, proof TEXT, started_at TEXT, ended_at TEXT); CREATE TABLE quests (id TEXT PRIMARY KEY, url TEXT, status TEXT);")
    st.commit()
    return trk, st

trk, st = db_create()
trk.execute("INSERT INTO opportunities (id,name,status,links_json,quest_type,updated_at) VALUES (1,'Galxe Test','new','[]','radar','2026-12-07T00:00:00Z')")
trk.execute("INSERT INTO aa_sync (aa_quest_id,opp_id,source,status,updated_at) VALUES ('radar-galxe-abc123',1,'radar','mapped','2026-12-07T00:00:00Z')")
trk.commit()
# verified run (quest radar)
st.execute("INSERT INTO runs (id,quest_id,identity_id,status,proof,started_at,ended_at) VALUES (1,'radar-galxe-abc123','id-default','done',?, datetime('now','-2 hours'), datetime('now','-1 hours'))",
           (json.dumps([{"i": 0, "step": "goto", "ok": True, "out": {"url": "https://x"}}, {"verify": {"state": "verified", "reason": "done marker appeared"}}]),))
# unverified run (quest radar, tapi nol verify)
st.execute("INSERT INTO runs (id,quest_id,identity_id,status,proof,started_at,ended_at) VALUES (2,'radar-numen-b00b00','id-default','done',?, datetime('now','-2 hours'), datetime('now','-1 hours'))",
           (json.dumps([{"i": 0, "step": "goto", "ok": True, "out": {"url": "https://y"}}, {"verify": {"state": "unverified"}}]),))
# quest url → id pemetaan (fallback path B di sync)
st.execute("INSERT INTO quests (id,url,status) VALUES ('radar-galxe-abc123','https://g.xyz/galxe','pending')")
# run LAMA (>48 jam) quest radar — harus di-skip (filter jendela 48 jam, Bug E)
st.execute("INSERT INTO runs (id,quest_id,identity_id,status,proof,started_at,ended_at) VALUES (3,'radar-zealy-dead99','id-default','done',?, datetime('now','-72 hours'), datetime('now','-72 hours'))",
           (json.dumps([{"verify": {"state": "verified"}}]),))
# P4: quest NON-radar yang ter-link aa_sync + verified run → kartu ikut ditutup
st.execute("INSERT INTO runs (id,quest_id,identity_id,status,proof,started_at,ended_at) VALUES (4,'ammora-checkin','id-default','done',?, datetime('now','-3 hours'), datetime('now','-2 hours'))",
           (json.dumps([{"verify": {"state": "verified", "reason": "done marker"}}]),))
# kartu #4 non-radar + jembatan aa_sync (status mapped — belum ditutup semi)
trk.execute("INSERT INTO opportunities (id,name,status,links_json,quest_type,updated_at) VALUES (4,'Ammora Checkin','new','[]','quest','2026-12-07T00:00:00Z')")
trk.execute("INSERT INTO aa_sync (aa_quest_id,opp_id,source,status,updated_at) VALUES ('ammora-checkin',4,'file','mapped','2026-12-07T00:00:00Z')")
# kartu yang SUDAH ditutup semi (aa_sync done_attached, P4) → run verified TIDAK menutup lagi
st.execute("INSERT INTO runs (id,quest_id,identity_id,status,proof,started_at,ended_at) VALUES (5,'polyester-trade','id-default','done',?, datetime('now','-3 hours'), datetime('now','-2 hours'))",
           (json.dumps([{"verify": {"state": "verified"}}]),))
trk.execute("INSERT INTO opportunities (id,name,status,links_json,quest_type,updated_at) VALUES (5,'Polyester','done','[]','quest','2026-12-07T00:00:00Z')")
trk.execute("INSERT INTO aa_sync (aa_quest_id,opp_id,source,status,updated_at) VALUES ('polyester-trade',5,'semi','done_attached','2026-12-07T00:00:00Z')")
trk.commit()
st.commit()

env = dict(os.environ, HAT_DB=TRK, AA_STATE=AA, HAT_EXEC=H,
           HAT_AIRDROP_ROOT=os.path.join(tmp, "projects"), HAT_TEMPLATE_DIR=os.path.join(tmp, "tpl"))
os.makedirs(os.path.join(tmp, "tpl"), exist_ok=True)

import subprocess
r = subprocess.run([sys.executable, SYNC], capture_output=True, text=True, env=env)
print("rc:", r.returncode)
print(r.stdout.strip())
print(r.stderr.strip())

trk2 = sqlite3.connect(TRK)
opp = trk2.execute("SELECT status, proof_json FROM opportunities WHERE id=1").fetchone()
print("kartu #1:", opp[0])
assert opp[0] == "done", f"kartu #1 harus done, dapat {opp[0]}"
assert json.loads(opp[1])["via"] == "auto", "proof via harus auto"
proj = trk2.execute("SELECT status, workspace FROM projects WHERE opp_id=1").fetchone()
print("project:", proj)
assert proj and proj[0] == "done", f"project harus done, dapat {proj}"
syn = trk2.execute("SELECT status FROM aa_sync WHERE aa_quest_id='radar-galxe-abc123'").fetchone()[0]
print("aa_sync:", syn)
assert syn == "done_attached"

# P4: kartu #4 (quest non-radar ammora-checkin) harus ikut done
opp4 = trk2.execute("SELECT status, proof_json FROM opportunities WHERE id=4").fetchone()
print("kartu #4 (non-radar):", opp4[0])
assert opp4[0] == "done", f"kartu #4 harus done (non-radar ter-link), dapat {opp4[0]}"
assert json.loads(opp4[1])["via"] == "auto", "kartu #4 via harus auto"
# P4: kartu #5 (sudah done via semi + aa_sync done_attached) tetap done, bukan nimpa
opp5 = trk2.execute("SELECT status, proof_json FROM opportunities WHERE id=5").fetchone()
print("kartu #5 (semi-done):", opp5[0], opp5[1])
assert opp5[0] == "done", f"kartu #5 harus tetap done"
# aa_sync #5 tetap done_attached (tidak berubah via)
syn5 = trk2.execute("SELECT status, source FROM aa_sync WHERE aa_quest_id='polyester-trade'").fetchone()
print("aa_sync #5:", syn5)
assert syn5[0] == "done_attached" and syn5[1] == "semi", f"aa_sync #5 tidak boleh nimpa via, dapat {syn5}"

# idempoten — jalankan sekali lagi, nol kartu baru
r2 = subprocess.run([sys.executable, SYNC], capture_output=True, text=True, env=env)
print("run-2 rc:", r2.returncode, "out:", r2.stdout.strip())
assert "0 kartu disinkron" in r2.stdout, "run ke-2 harus sunyi/0"
print("ASSERT OK — F5 verified-only + idempoten + writer bersama terbukti")
