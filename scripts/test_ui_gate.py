#!python3
"""Gate UI tracker v2 — kontras + tap target + layout, exit-code, dengan self-test.

Kenapa ada: bug `text-base` (judul "Agent Airdrop" jadi warna #0b0b0b di panel #151515,
kontras 1.08:1) lolos dari review manual. Gate ini mengukur DOM hidup, bukan membaca kode.

Pakai:
    ./scripts/test_ui_gate.py            # gate nyata -> exit 0 PASS / 1 FAIL
    ./scripts/test_ui_gate.py --self-test  # buktikan gate BISA gagal (mutan disuntik)

Butuh playwright (venv scrapling). Override interpreter: UI_GATE_PY=... (shebang).
Target: UI_GATE_URL (default https://tracker.example.com), PIN dari env vault.
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

BASE = os.environ.get("UI_GATE_URL", "https://tracker.example.com")
ENVF = os.environ.get("UI_GATE_ENV", "./.env.local")

# ambang: WCAG AA (4.5 teks normal / 3 teks besar) + tap target 32px (Apple 44, Material 48 — 32 = lantai)
MIN_TAP = 32

PROBE = r"""
(() => {
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const cx = cv.getContext('2d', {willReadFrequently: true});
  const resolve = (c) => { cx.clearRect(0,0,1,1); cx.fillStyle = '#000'; cx.fillStyle = c; cx.fillRect(0,0,1,1);
    const d = cx.getImageData(0,0,1,1).data; return [d[0], d[1], d[2], d[3]/255]; };
  const over = (t, b) => { const a = t[3]; return [0,1,2].map(i => Math.round(t[i]*a + b[i]*(1-a))).concat([1]); };
  const lum = (rgb) => { const [r,g,b] = rgb.slice(0,3).map(v => { v/=255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }); return 0.2126*r+0.7152*g+0.0722*b; };
  const ratio = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05); };
  const bgOf = (el) => { const st = []; let n = el;
    while (n && n !== document.documentElement) { const c = resolve(getComputedStyle(n).backgroundColor); if (c[3] > 0.01) st.push(c); if (c[3] >= 0.99) break; n = n.parentElement; }
    let base = [11,11,11,1]; for (let i = st.length-1; i >= 0; i--) base = over(st[i], base); return base; };
  const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    if (el.children.length) continue;
    const t = (el.textContent || '').trim(); if (!t) continue;
    const r = el.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
    const s = getComputedStyle(el); if (s.visibility === 'hidden' || s.display === 'none' || s.opacity === '0') continue;
    const fs = parseFloat(s.fontSize), bold = parseInt(s.fontWeight) >= 600;
    const large = fs >= 18.66 || (fs >= 14 && bold);
    const bg = bgOf(el), fg = over(resolve(s.color), bg), cr = ratio(fg, bg);
    if (cr < (large ? 3 : 4.5)) bad.push({txt: t.replace(/\s+/g,' ').slice(0,26), fs: Math.round(fs), cr: Math.round(cr*100)/100});
  }
  bad.sort((a,b)=>a.cr-b.cr);
  const small = [...document.querySelectorAll('button, select, summary')].filter(el => {
    const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && r.height < 32;
  }).map(el => { const r = el.getBoundingClientRect(); return {w: Math.round(r.width), h: Math.round(r.height), txt: (el.innerText||'').replace(/\s+/g,' ').trim().slice(0,20)}; });
  const chips = [...document.querySelectorAll('button')].filter(b=>/^(semua|tier [SABC]|⏳ belum|✅ selesai)$/.test(b.innerText.trim()))
    .map(b=>({t:b.innerText.trim(), h:Math.round(b.getBoundingClientRect().height)}));
  const inputs = [...document.querySelectorAll('input')].map(i => { const r=i.getBoundingClientRect(); const s=getComputedStyle(i);
    const m=document.createElement('canvas').getContext('2d'); m.font=`${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    return {ph:i.placeholder.slice(0,30), need:Math.round(m.measureText(i.placeholder).width), avail:Math.round(r.width-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight))}; });
  // baris "instruksi lengkap" + "buka halaman": tak boleh menempel (gap >= 8px) dan
  // link harus di slot kanan yang sama di semua kartu (dulu 0px -> terbaca "lengkapbuka").
  const linkRows = [...document.querySelectorAll('article')].map(card => {
    const lnk = [...card.querySelectorAll('a')].find(x => x.innerText.includes('buka halaman'));
    if (!lnk) return null;
    const tog = [...card.querySelectorAll('button')].find(x => x.innerText.includes('instruksi lengkap'));
    const c = lnk.getBoundingClientRect(), cr = card.getBoundingClientRect();
    const out = { right: Math.round(c.right), cardR: Math.round(cr.right), gap: null };
    if (tog) { const a = tog.getBoundingClientRect();
      if (Math.abs(a.top - c.top) < 8) out.gap = Math.round(c.left - a.right); }
    return out;
  }).filter(Boolean);
  const rows = [...document.querySelectorAll('.no-scrollbar')].map(r => ({
    over: r.scrollWidth - r.clientWidth, n: r.querySelectorAll('button').length }));
  return {bad, badCount: bad.length, small, chips, inputs, rows, linkRows,
          overflowX: document.documentElement.scrollWidth > innerWidth + 1};
})()
"""


def pin() -> str:
    for line in open(ENVF):
        if line.startswith("APP_PIN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("APP_PIN tidak ada di env vault")


async def login(page):
    await page.goto(f"{BASE}/login", wait_until="networkidle")
    await page.fill('input[type="password"]', pin())
    await page.click('button:has-text("Masuk")')
    await page.wait_for_url(f"{BASE}/", timeout=20000)
    await page.wait_for_timeout(1500)


async def run(self_test: bool) -> int:
    fails, checks = [], 0

    def check(ok, label, detail=""):
        nonlocal checks
        checks += 1
        if not ok:
            fails.append(f"{label}{(' — ' + detail) if detail else ''}")

    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True)
        p = await ctx.new_page()
        errs = []
        p.on("pageerror", lambda e: errs.append(str(e)[:120]))
        await login(p)

        for tab in ["Peluang", "Garapan", "Agent", "Setelan"]:
            await p.get_by_role("button", name=tab, exact=True).click()
            await p.wait_for_timeout(1100)
            r = await p.evaluate(PROBE)
            check(r["badCount"] == 0, f"{tab}: kontras", f"{r['badCount']} node < AA, terburuk {r['bad'][:2]}")
            check(not r["small"], f"{tab}: tap target <{MIN_TAP}px", f"{r['small'][:3]}")
            check(not r["overflowX"], f"{tab}: overflow horizontal")
            check(all(x["over"] <= 1 for x in r["rows"]), f"{tab}: baris chip meluber", f"{r['rows']}")
            if r["linkRows"]:
                gaps = [x["gap"] for x in r["linkRows"] if x["gap"] is not None]
                rights = {x["right"] for x in r["linkRows"]}
                check(all(g >= 8 for g in gaps), f"{tab}: instruksi/link menempel", f"{r['linkRows']}")
                check(len(rights) <= 1, f"{tab}: slot link tak konsisten", f"{sorted(rights)}")
            check(all(c["h"] <= 40 for c in r["chips"]), f"{tab}: chip wrap 2 baris", f"{r['chips']}")
            clipped = [i for i in r["inputs"] if i["need"] > i["avail"]]
            check(not clipped, f"{tab}: placeholder kepotong", f"{clipped}")

        # heading Agent harus terang (bug text-base)
        await p.get_by_role("button", name="Agent", exact=True).click()
        await p.wait_for_timeout(800)
        hc = await p.evaluate("""(() => { const el=[...document.querySelectorAll('h2')].find(x=>x.innerText.includes('Agent Airdrop'));
            return el ? getComputedStyle(el).color : null; })()""")
        check(hc == "rgb(253, 254, 249)", "Agent: judul pakai text-ink", f"color={hc}")

        # empty-state per filter
        await p.get_by_role("button", name="Peluang", exact=True).click()
        await p.wait_for_timeout(800)
        await p.get_by_role("button", name="tier S").click()
        await p.wait_for_timeout(800)
        txt = await p.evaluate("document.body.innerText")
        check("Nol kartu untuk" in txt, "Peluang: empty-state saat filter kosong")
        await p.get_by_role("button", name="reset filter").click()
        await p.wait_for_timeout(800)
        n = await p.evaluate("document.querySelectorAll('article').length")
        check(n > 0, "Peluang: reset filter memulihkan daftar", f"{n} kartu")

        # hapus destruktif harus 2 langkah
        await p.get_by_role("button", name="Setelan", exact=True).click()
        await p.wait_for_timeout(900)
        await p.evaluate("""(() => { const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='hapus'); if(b){b.scrollIntoView(); b.click();} })()""")
        await p.wait_for_timeout(400)
        conf = await p.evaluate("[...document.querySelectorAll('button')].some(b=>b.innerText.trim()==='yakin')")
        check(conf, "Setelan: hapus grup minta konfirmasi")
        await p.evaluate("""(() => { const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='batal'); if(b) b.click(); })()""")

        # detail project
        await p.get_by_role("button", name="Garapan", exact=True).click()
        await p.wait_for_timeout(900)
        href = await p.evaluate("(document.querySelector('a[href^=\"/project\"]')||{}).href || ''")
        if not href:
            print("  ! detail: DILEWATI — nol garapan, halaman detail tak bisa diuji")
        if href:
            await p.goto(href, wait_until="networkidle")
            await p.wait_for_timeout(900)
            r = await p.evaluate(PROBE)
            check(r["badCount"] == 0, "Detail: kontras", f"{r['badCount']}")
            check(not r["small"], "Detail: tap target", f"{r['small'][:3]}")

        check(not errs, "nol error JS", f"{errs[:2]}")

        # ---- self-test: suntik mutan, gate HARUS menangkapnya ----
        if self_test:
            await p.goto(f"{BASE}/", wait_until="networkidle")
            await p.wait_for_timeout(1200)
            await p.evaluate("""(() => {
              const d = document.createElement('div');
              d.id = '__mutan';
              d.style.cssText = 'background:#151515;color:#0b0b0b;font-size:16px;padding:8px';
              d.textContent = 'mutan kontras rendah';
              const btn = document.createElement('button');
              btn.id = '__mutan_btn'; btn.textContent = 'x'; btn.style.cssText = 'height:12px;width:12px';
              document.body.appendChild(d); document.body.appendChild(btn);
            })()""")
            r = await p.evaluate(PROBE)
            caught_c = any(x["txt"].startswith("mutan kontras") for x in r["bad"])
            caught_t = any(x["txt"] == "x" for x in r["small"])
            print(f"  self-test: mutan kontras tertangkap={caught_c} · mutan tap tertangkap={caught_t}")
            if not (caught_c and caught_t):
                fails.append("SELF-TEST GAGAL: gate tidak menangkap mutan yang disuntik")
            checks += 1
            await p.evaluate("document.getElementById('__mutan')?.remove(); document.getElementById('__mutan_btn')?.remove();")

        await b.close()

    print(f"\n{'='*54}\n{checks - len(fails)}/{checks} cek lulus")
    for f in fails:
        print("  ✗", f)
    print("VERDICT:", "PASS" if not fails else "FAIL")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run("--self-test" in sys.argv)))
