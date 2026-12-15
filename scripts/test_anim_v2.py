#!/usr/bin/env python3
"""Gate animasi v2 — satu skrip, semua fase (A/B, C–I, G1–G6, H1–H5).

Menjalankan browser nyata ke tracker lokal, mengukur animasi yang BENAR-BENAR jalan
(getComputedStyle / document.getAnimations), lalu mengembalikan setiap data yang
disentuhnya (exec_events, exec_lock, baris gates, status task, status kartu).

Pakai:
    python3 scripts/test_anim_v2.py [--no-frames]

Exit 0 = semua lulus, 1 = ada yang gagal. Setiap baris mencetak angka, bukan klaim.
"""
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:3112"
ENV = Path("./.env.local")
AADB = Path("./data/aa-home/data/state.sqlite3")
SKIP_FRAMES = "--no-frames" in sys.argv

hasil = []


def cek(nama, ok, detail):
    hasil.append((nama, bool(ok), detail))
    print(f"{'✓' if ok else '✗'} {nama} — {detail}")


def token():
    pin = [l.split("=", 1)[1].strip().strip('"').strip("'")
           for l in ENV.read_text().splitlines() if l.strip().startswith("APP_PIN=")][0]
    ep = ROOT / "data" / "auth-epoch"
    epoch = ep.read_text().strip() if ep.exists() else ""
    return hashlib.sha256((f"at:{pin}:{epoch}" if epoch else f"at:{pin}").encode()).hexdigest()[:32]


TOK = token()
db = sqlite3.connect(ROOT / "data" / "airdrop.db")
aa = sqlite3.connect(AADB)
max_ev = db.execute("SELECT COALESCE(MAX(id),0) FROM exec_events").fetchone()[0]
max_gate = aa.execute("SELECT COALESCE(MAX(id),0) FROM gates").fetchone()[0]
lock0 = db.execute("SELECT value FROM settings WHERE key='exec_lock'").fetchone()[0]
task = db.execute("SELECT id, title, last_done_date FROM tasks WHERE freq='daily' ORDER BY id LIMIT 1").fetchone()
kartu = db.execute("SELECT id, name, status, outcome FROM opportunities WHERE status='new' ORDER BY id LIMIT 1").fetchone()


def siapkan_strip(menit=1):
    st = time.time() - menit * 60
    iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(st)) + "+00:00"
    db.execute("INSERT INTO exec_events(at,kind,card,detail) VALUES(?,?,?,?)", (iso, "start", "Polyester Mission", "polyester-daily"))
    db.execute("UPDATE settings SET value=? WHERE key='exec_lock'", (str(int(st)),))
    db.commit()


def bersihkan_strip():
    db.execute("DELETE FROM exec_events WHERE id > ?", (max_ev,))
    db.execute("UPDATE settings SET value=? WHERE key='exec_lock'", (lock0,))
    db.commit()


FRAME_JS = """() => new Promise((res) => {
  const d = []; let last = performance.now(); const t0 = last;
  function tick(now) { d.push(now - last); last = now;
    if (now - t0 < 1200) requestAnimationFrame(tick); else res(d); }
  requestAnimationFrame(tick);
})"""

try:
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=BASE)
        ctx.add_cookies([{"name": "at_auth", "value": TOK, "domain": "127.0.0.1", "path": "/"}])
        pg = ctx.new_page()

        # ---------- I: skeleton (permintaan pertama ditahan 1.2s) ----------
        # Handler route dipanggil untuk SETIAP request yang cocok; menahan semuanya
        # bikin request kedua menimpa yang pertama ("Route is already handled").
        # Jadi hanya request pertama yang ditahan, sisanya langsung.
        ditahan = {"sudah": False}

        def slow(route):
            if not ditahan["sudah"]:
                ditahan["sudah"] = True
                time.sleep(1.2)
            try:
                route.continue_()
            except Exception:
                pass

        pg.route("**/api/opportunities*", slow)
        pg.goto(BASE, wait_until="domcontentloaded")
        pg.wait_for_timeout(400)
        sk = pg.evaluate("""() => ({ n: document.querySelectorAll('.skeleton').length,
          anim: document.querySelector('.skeleton') ? getComputedStyle(document.querySelector('.skeleton'), '::after').animationName : null })""")
        cek("I skeleton saat memuat", sk["n"] >= 1 and sk["anim"] == "sheen", f"{sk['n']} skeleton, anim={sk['anim']}")
        pg.wait_for_timeout(2500)
        n_sk = pg.evaluate("() => document.querySelectorAll('.skeleton').length")
        cek("I skeleton hilang setelah muat", n_sk == 0, f"{n_sk} skeleton")
        pg.unroute("**/api/opportunities*")
        pg.goto(BASE, wait_until="networkidle")
        pg.wait_for_timeout(700)

        # ---------- gate 4: frame pindah tab ----------
        # Diukur di halaman yang baru dimuat dan BELUM diganggu aksi lain. Kalau diukur
        # setelah rentetan toast/toggle, GC sempat memunculkan satu frame 283ms dan
        # terbaca sebagai regresi padahal 5 pass bersih semuanya ≤66ms (median 16.8).
        if not SKIP_FRAMES:
            fr = {}
            for _ in range(2):
                for i, nama in [(1, "garapan"), (2, "agent"), (0, "peluang")]:
                    pg.locator("nav button").nth(i).click()
                    d = pg.evaluate(FRAME_JS)
                    fr.setdefault(nama, []).append(round(max(d), 1))
            puncak = {k: max(v) for k, v in fr.items()}
            cek("Gate 4 max frame < 167ms", max(puncak.values()) < 167,
                ", ".join(f"{k}={v}ms" for k, v in puncak.items()) + " (2 pass)")

        # ---------- A: press easing ----------
        tr = pg.evaluate("""() => { const b = document.querySelector('button'); const cs = getComputedStyle(b);
          return { dur: cs.transitionDuration, prop: cs.transitionProperty }; }""")
        cek("A press easing", "0.12s" in tr["dur"] and "transform" in tr["prop"], f"{tr['dur']} / {tr['prop']}")

        # ---------- B: burst cap ----------
        bc = pg.evaluate("""() => { const els = [...document.querySelectorAll('.enter')];
          const hidup = els.filter(e => getComputedStyle(e).animationName !== 'none').length;
          return { total: els.length, hidup }; }""")
        cek("B burst cap ≤8 beranimasi", bc["hidup"] <= 8, f"{bc['hidup']} beranimasi dari {bc['total']} .enter")

        # ---------- F: pill nav ----------
        pill0 = pg.evaluate("() => getComputedStyle(document.querySelector('.nav-pill')).transform")
        pg.locator("nav button").nth(1).click()
        pg.wait_for_timeout(700)
        pill1 = pg.evaluate("() => getComputedStyle(document.querySelector('.nav-pill')).transform")
        dur = pg.evaluate("() => getComputedStyle(document.querySelector('.nav-pill')).transitionDuration")
        cek("F pill nav geser", pill0 != pill1 and dur != "0s", f"{pill0} → {pill1} ({dur})")

        # ---------- Garapan: G4/G5/G6/G3 ----------
        gar = pg.evaluate("""() => {
          const g = (s) => document.querySelectorAll(s).length;
          const a = (s) => { const e = document.querySelector(s); return e ? getComputedStyle(e).animationName : null; };
          return { stamp: g('.stamp-in'), stamp_a: a('.stamp-in'), streak: g('.streak-live'), streak_a: a('.streak-live'),
                   taskin: g('.task-in'), taskin_a: a('.task-in'), sheen: g('.bar-sheen') };
        }""")
        cek("G4 stempel beres", gar["stamp"] >= 1 and gar["stamp_a"] == "stamp-in", f"{gar['stamp']} kartu, anim={gar['stamp_a']}")
        cek("G5 streak ≥3 bernapas", gar["streak"] >= 1 and gar["streak_a"] == "streak-pulse", f"{gar['streak']} kartu, anim={gar['streak_a']}")
        cek("G6 task masuk", gar["taskin"] >= 1 and gar["taskin_a"] == "task-in", f"{gar['taskin']} task, anim={gar['taskin_a']}")
        cek("G3 sheen progress", gar["sheen"] >= 1, f"{gar['sheen']} bar")

        # ---------- G1/G2: toggle task nyata (lalu dibalik) ----------
        if task:
            sel = f'button:has-text("{task[1][:18]}")'
            if pg.locator(sel).count() > 0:
                pg.locator(sel).first.click()
                pg.wait_for_timeout(120)
                tg = pg.evaluate("""() => ({ cb: document.querySelectorAll('.cb-on').length,
                  cb_a: document.querySelector('.cb-on') ? getComputedStyle(document.querySelector('.cb-on')).animationName : null,
                  row: document.querySelectorAll('.row-flash').length,
                  tick: document.querySelectorAll('.tick').length })""")
                cek("G1 checkbox pop + centang", tg["cb"] == 1 and tg["cb_a"] == "cb-pop" and tg["tick"] == 1,
                    f"cb-on={tg['cb']} anim={tg['cb_a']} tick={tg['tick']}")
                cek("G2 baris menyala", tg["row"] == 1, f"row-flash={tg['row']}")
                pg.wait_for_timeout(900)
                pg.locator(sel).first.click()
                pg.wait_for_timeout(800)
                balik = db.execute("SELECT last_done_date FROM tasks WHERE id=?", (task[0],)).fetchone()[0]
                cek("G1/G2 state dikembalikan", balik == task[2], f"last_done={balik} (semula {task[2]})")
            else:
                cek("G1 checkbox pop + centang", False, f"task '{task[1][:18]}' tidak ketemu di UI")
        else:
            cek("G1 checkbox pop + centang", False, "nol task daily di DB")

        # ---------- C: toast keluar (aksi nyata: copy reff) ----------
        if pg.locator('button[title="klik copy · dobel-klik edit"]').count() > 0:
            pg.locator('button[title="klik copy · dobel-klik edit"]').first.click()
            pg.wait_for_timeout(300)
            t1 = pg.evaluate("""() => { const t = [...document.querySelectorAll('div')].find(d => typeof d.className === 'string'
              && d.className.includes('shadow-lg') && d.className.includes('rounded-full'));
              return t ? { teks: t.innerText, anim: getComputedStyle(t).animationName } : null; }""")
            # Toast-out mulai ~2,3s dan elemen lepas ~2,5s (terukur 2,3s di headless,
            # bukan 2,45s seperti di kode) — jendelanya sempit, jadi tunggu sampai 2,2s
            # dulu lalu sampling 100ms.
            pg.wait_for_timeout(1900)
            keluar = None
            for _ in range(6):
                pg.wait_for_timeout(100)
                r = pg.evaluate("""() => { const t = [...document.querySelectorAll('div')].find(d => typeof d.className === 'string'
                  && d.className.includes('shadow-lg') && d.className.includes('rounded-full'));
                  return t ? getComputedStyle(t).animationName : null; }""")
                if r == "toast-out":
                    keluar = r
                    break
            pg.wait_for_timeout(400)
            t3 = pg.evaluate("() => [...document.querySelectorAll('div')].some(d => typeof d.className === 'string' && d.className.includes('shadow-lg') && d.className.includes('rounded-full'))")
            cek("C toast masuk → keluar → lepas", bool(t1) and t1["anim"] == "dialog-in" and keluar == "toast-out" and not t3,
                f"masuk={t1['anim'] if t1 else None} keluar={keluar} lepas={not t3}")
        else:
            cek("C toast", False, "nol tombol reff (butuh 1 project ber-reff)")

        # ---------- D: expand instruksi ----------
        pg.locator("nav button").nth(0).click()
        pg.wait_for_timeout(700)
        if pg.locator("text=instruksi lengkap").count() > 0:
            pg.locator("text=instruksi lengkap").first.click()
            pg.wait_for_timeout(90)
            ex = pg.evaluate("""() => { const e = document.querySelector('p.expand-in');
              return { ada: Boolean(e), anim: e ? getComputedStyle(e).animationName : null,
                       clamp: e ? e.className.includes('line-clamp-3') : null }; }""")
            cek("D expand fade", ex["ada"] and ex["anim"] == "expand-in" and ex["clamp"] is False,
                f"anim={ex['anim']} clamp={ex['clamp']}")
        else:
            cek("D expand fade", False, "nol tombol 'instruksi lengkap'")

        # ---------- E: kartu keluar (skip nyata, lalu status dikembalikan) ----------
        if kartu:
            card = pg.locator(f'article:has-text("{kartu[1]}")').first
            if card.count() > 0:
                card.locator("text=skip").first.click()
                pg.wait_for_timeout(350)
                pg.locator("textarea").fill("uji animasi keluar")
                pg.locator("button:has-text('Simpan')").click()
                pg.wait_for_timeout(70)
                keluar = pg.evaluate("""() => { const e = document.querySelector('article.card-out');
                  return e ? getComputedStyle(e).animationName : null; }""")
                pg.wait_for_timeout(900)
                sisa = pg.evaluate("() => document.querySelectorAll('article.card-out').length")
                cek("E kartu keluar sebelum refresh", keluar == "card-out" and sisa == 0, f"anim={keluar}, sisa={sisa}")
            else:
                cek("E kartu keluar", False, f"kartu '{kartu[1]}' tidak tampil")
        else:
            cek("E kartu keluar", False, "nol kartu status=new")

        # ---------- H1/H2/H4/H5 ----------
        siapkan_strip()
        aa.execute("INSERT INTO gates(kind,summary,status,created_at) VALUES(?,?,?,?)",
                   ("connect", "uji animasi gate", "pending", time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())))
        aa.commit()
        pg.locator("nav button").nth(2).click()
        pg.wait_for_timeout(2200)
        ag = pg.evaluate("""() => {
          const mas = document.querySelector('.mascot');
          const gp = document.querySelector('.gate-pulse');
          const txt = document.body.innerText;
          return { mascot: Boolean(mas), mascot_a: mas ? getComputedStyle(mas.querySelector('.mascot-bob') || mas).animationName : null,
                   strip: txt.includes('sedang mengerjakan'), label: (txt.match(/sedang mengerjakan[^\\n]*/) || [null])[0],
                   timer: (txt.match(/\\d+:\\d\\d/) || [null])[0],
                   gate: Boolean(gp), gate_a: gp ? getComputedStyle(gp).animationName : null }; }""")
        cek("H1 maskot + napas", ag["mascot"] and ag["mascot_a"] == "mascot-bob", f"ada={ag['mascot']} anim={ag['mascot_a']}")
        cek("H2 strip kerja + timer", ag["strip"] and bool(ag["timer"]), f"label='{ag['label']}' timer={ag['timer']}")
        cek("H4 gate berdenyut", ag["gate"] and ag["gate_a"] == "gate-pulse", f"anim={ag['gate_a']}")

        # timer jalan & tidak me-render ulang tab
        t_a = pg.evaluate("() => (document.body.innerText.match(/\\d+:\\d\\d/) || [null])[0]")
        mut = pg.evaluate("""() => new Promise((res) => {
          let n = 0; const mo = new MutationObserver((m) => { n += m.length; });
          mo.observe(document.querySelector('main') || document.body, { subtree: true, childList: true, characterData: true });
          setTimeout(() => { mo.disconnect(); res(n); }, 5000); })""")
        t_b = pg.evaluate("() => (document.body.innerText.match(/\\d+:\\d\\d/) || [null])[0]")
        cek("H2 timer hidup", t_a != t_b, f"{t_a} → {t_b}")
        cek("H2 timer tidak re-render tab", 3 <= mut <= 8, f"{mut} mutasi / 5 detik (5 tick)")

        # H5: dua poll dalam satu mount
        # route dipasang SETELAH tab ter-mount, jadi poll pertama sudah lewat tanpa
        # intersepsi — hitungan mulai dari 1 supaya poll berikutnya = "poll ke-2".
        n = {"c": 1}

        def patch_status(route):
            r = route.fetch(); body = r.json(); n["c"] += 1
            if n["c"] >= 2:
                body["results_today"] = list(body.get("results_today") or []) + [
                    {"id": 999001, "name": "Kartu Uji", "outcome": "done", "reward": None}]
            route.fulfill(response=r, body=json.dumps(body), headers={**r.headers, "content-type": "application/json"})

        pg.route("**/api/exec/status*", patch_status)
        pop = 0
        for _ in range(24):
            pg.wait_for_timeout(500)
            r = pg.evaluate("""() => { const e = document.querySelector('.res-pop');
              return { n: document.querySelectorAll('.res-pop').length, anim: e ? getComputedStyle(e).animationName : null }; }""")
            if r["n"]:
                pop = r["n"]
                cek("H5 hasil baru pop sekali", r["anim"] == "res-pop", f"pop={r['n']} anim={r['anim']} (poll ke-{n['c']})")
                break
        if not pop:
            cek("H5 hasil baru pop sekali", False, "tidak muncul dalam 12s (cek interval poll)")
        pg.wait_for_timeout(1000)
        cek("H5 pop dibersihkan", pg.evaluate("() => document.querySelectorAll('.res-pop').length") == 0, "0 setelah 700ms")
        pg.unroute("**/api/exec/status*")


        # ---------- gate 2: animasi idle ----------
        pg.locator("nav button").nth(0).click()
        pg.wait_for_timeout(1200)
        idle = pg.evaluate("""() => { const a = document.getAnimations().filter(x => x.playState === 'running');
          return { n: a.length, nama: [...new Set(a.map(x => x.animationName))] }; }""")
        cek("Gate 2 idle ≤2", idle["n"] <= 2, f"{idle['n']} ({', '.join(idle['nama'])})")

        # ---------- gate 6: current null-safe ----------
        bersihkan_strip()
        aa.execute("DELETE FROM gates WHERE id > ?", (max_gate,))
        aa.commit()
        pg.reload(wait_until="networkidle")
        pg.locator("nav button").nth(2).click()
        pg.wait_for_timeout(1500)
        nul = pg.evaluate("""() => ({ strip: document.body.innerText.includes('sedang mengerjakan'),
          crash: document.body.innerText.includes('Application error') })""")
        cek("Gate 6 current null-safe", not nul["strip"] and not nul["crash"], f"strip={nul['strip']} crash={nul['crash']}")

        # ---------- gate 3: reduced-motion ----------
        c2 = b.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        c2.add_cookies([{"name": "at_auth", "value": TOK, "domain": "127.0.0.1", "path": "/"}])
        g2 = c2.new_page()
        siapkan_strip()
        g2.goto(BASE, wait_until="networkidle")
        g2.locator("nav button").nth(2).click()
        g2.wait_for_timeout(2000)
        # getAnimations() juga mengembalikan animasi yang sudah SELESAI (state
        # 'finished'); menghitungnya membuat gate gagal palsu begitu ada kartu
        # di daftar (fade-up 450ms). Yang relevan: animasi yang masih BERJALAN.
        rm = g2.evaluate("""() => ({ anim: document.getAnimations().filter(a => a.playState === 'running').length,
          tr: [...document.querySelectorAll('button')].slice(0, 40).filter(x => getComputedStyle(x).transitionDuration !== '0s').length,
          label: (document.body.innerText.match(/sedang mengerjakan[^\\n]*/) || [null])[0],
          timer: (document.body.innerText.match(/\\d+:\\d\\d/) || [null])[0] })""")
        cek("Gate 3 reduced-motion 0 animasi", rm["anim"] == 0 and rm["tr"] == 0, f"anim={rm['anim']} transisi={rm['tr']}")
        cek("Gate 3 info tetap tampil", bool(rm["label"]) and bool(rm["timer"]), f"label='{rm['label']}' timer={rm['timer']}")
        c2.close()
        b.close()
finally:
    # pemulihan menyeluruh — apa pun yang terjadi di atas
    db.execute("DELETE FROM exec_events WHERE id > ?", (max_ev,))
    db.execute("UPDATE settings SET value=? WHERE key='exec_lock'", (lock0,))
    if task:
        db.execute("UPDATE tasks SET last_done_date=? WHERE id=?", (task[2], task[0]))
    if kartu:
        db.execute("UPDATE opportunities SET status=?, outcome=? WHERE id=?", (kartu[2], kartu[3], kartu[0]))
    db.commit()
    aa.execute("DELETE FROM gates WHERE id > ?", (max_gate,))
    aa.commit()
    sisa = {
        "exec_events": db.execute("SELECT COUNT(*) FROM exec_events WHERE id > ?", (max_ev,)).fetchone()[0],
        "gates": aa.execute("SELECT COUNT(*) FROM gates WHERE id > ?", (max_gate,)).fetchone()[0],
        "exec_lock": db.execute("SELECT value FROM settings WHERE key='exec_lock'").fetchone()[0],
        "task_last_done": db.execute("SELECT last_done_date FROM tasks WHERE id=?", (task[0],)).fetchone()[0] if task else None,
        "kartu_status": db.execute("SELECT status FROM opportunities WHERE id=?", (kartu[0],)).fetchone()[0] if kartu else None,
    }
    db.close(); aa.close()

lulus = sum(1 for _, ok, _ in hasil if ok)
gagal = [n for n, ok, _ in hasil if not ok]
print("\n" + "=" * 54)
print(f"{lulus}/{len(hasil)} cek lulus · pemulihan: {json.dumps(sisa)}")
print("VERDICT:", "LULUS" if not gagal else f"GAGAL — {', '.join(gagal)}")
sys.exit(0 if not gagal else 1)
