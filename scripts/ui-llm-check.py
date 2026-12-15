import hashlib, json, os, re, sys
from playwright.sync_api import sync_playwright

env = open('./.env.local').read()
pin = re.search(r'^APP_PIN=(\S+)', env, re.M).group(1)
tok = hashlib.sha256(('at:' + pin).encode()).digest()[:16].hex()
BASE = 'http://127.0.0.1:3112'

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={'width': 420, 'height': 900})
    ctx.add_cookies([{'name': 'at_auth', 'value': tok, 'domain': '127.0.0.1', 'path': '/'}])
    pg = ctx.new_page()
    pg.goto(BASE + '/', wait_until='networkidle')
    pg.get_by_text('Setelan', exact=False).first.click()
    pg.wait_for_timeout(1200)
    # tombol uji koneksi
    pg.get_by_text('🧪 Uji koneksi').first.click()
    # tunggu probe selesai: teks tombol balik dari "⏳ ngetes…" (probe bisa 3-45s)
    for _ in range(60):
        pg.wait_for_timeout(1500)
        if pg.get_by_text('🧪 Uji koneksi').count() and pg.get_by_text('⏳ ngetes…').count() == 0:
            break
    txt_after_test = pg.inner_text('body')
    pg.screenshot(path='./cache/scratch/ui-llm-test.png', full_page=True)
    # tombol jalankan enrich
    btn = pg.get_by_text('▶ Jalankan enrich').first
    btn.click()
    pg.wait_for_timeout(3000)
    mid = pg.inner_text('body')
    pg.wait_for_timeout(20000)
    end = pg.inner_text('body')
    pg.screenshot(path='./cache/scratch/ui-llm-run.png', full_page=True)
    b.close()

def has(t, *keys): return {k: (k in t) for k in keys}
print('AFTER_TEST', json.dumps(has(txt_after_test, 'SIAP', 'Uji koneksi', 'provider', '🧪'), ensure_ascii=False))
print('MID_RUN', json.dumps(has(mid, '⏳', 'enrich'), ensure_ascii=False))
import re as _re
m = _re.search(r'.{0,140}(selesai|exit non-zero|sunyi).{0,300}', end, _re.S)
print('END_RUN_BLOCK', (m.group(0).replace(chr(10), ' | ') if m else 'TIDAK ADA blok hasil'))
print('END_RUN', json.dumps(has(end, 'enrich', 'Genlayer'), ensure_ascii=False))
print('SHOTS ok')
