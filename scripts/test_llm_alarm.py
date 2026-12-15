#!/usr/bin/env python3
"""Gate: heartbeat harus alarm saat breaker LLM trip, dan DIAM saat normal/dimatikan."""
import sys, os, sqlite3, subprocess, shutil

SRC = './data/airdrop.db'
SB = './cache/scratch/hb_test.db'
# WAL-safe: shutil hanya menyalin file utama, isi -wal (4 MB) hilang
_s = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True)
_d = sqlite3.connect(SB)
with _d:
    _s.backup(_d)
_d.close(); _s.close()

def setk(k, v):
    c = sqlite3.connect(SB)
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v)))
    c.commit(); c.close()

def run():
    env = dict(os.environ, HAT_DB=SB)
    r = subprocess.run(['/usr/bin/python3', './scripts/heartbeat-hat.py', '--no-send'],
                       env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout.strip()

fails = []
def check(name, cond, detail=''):
    print(('  ✓ ' if cond else '  ✗ ') + name + ((' — ' + detail) if detail else ''))
    if not cond: fails.append(name)

print('=== KASUS 1: breaker 0, llm_enabled 1 -> harus DIAM soal LLM ===')
setk('llm_breaker_fails', 0); setk('llm_enabled', 1)
rc, out = run()
check('nol alarm breaker', 'LLM' not in out, out.splitlines()[0][:60] if out else '(sunyi)')

print('=== KASUS 2: breaker 7 -> warning 🟠 ===')
setk('llm_breaker_fails', 7)
rc, out = run()
check('warning muncul', 'LLM breaker 7/10' in out)

print('=== KASUS 3: breaker 12 -> alarm 🚨 trip ===')
setk('llm_breaker_fails', 12)
rc, out = run()
check('alarm trip muncul', 'LLM BREAKER TRIP 12/10' in out)

print('=== KASUS 4: dedup — llm_alarm_sent baru <6 jam -> DIAM ===')
# mode --no-send sengaja TIDAK memanggil _mark_gates_sent (mode uji tak boleh
# menulis), jadi dedup diuji dengan menanam penanda seperti yang dilakukan
# jalur produksi setelah kirim sukses.
from datetime import datetime, timezone
setk('llm_alarm_sent', datetime.now(timezone.utc).isoformat(timespec='seconds'))
rc, out = run()
check('dedup bekerja', 'BREAKER TRIP' not in out)

print('=== KASUS 4b: penanda basi 7 jam -> alarm LAGI ===')
setk('llm_alarm_sent', '2026-11-30T00:00:00+00:00')
rc, out = run()
check('alarm ulang setelah 6 jam', 'BREAKER TRIP' in out)

print('=== KASUS 5: llm_enabled 0 -> DIAM walau breaker 12 ===')
setk('llm_enabled', 0)
c = sqlite3.connect(SB); c.execute("DELETE FROM settings WHERE key='llm_alarm_sent'"); c.commit(); c.close()
rc, out = run()
check('diam saat lane dimatikan', 'LLM' not in out)

print()
print('VERDICT:', 'LULUS %d/%d' % (6-len(fails), 6) if not fails else 'GAGAL: ' + ', '.join(fails))
os.unlink(SB)
sys.exit(0 if not fails else 1)
