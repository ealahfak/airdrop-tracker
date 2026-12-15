#!/usr/bin/env python3
"""QA animasi — harness validasi per fase (A/B/G/H/...).

Pakai: python3 scripts/anim_qa.py [--shot nama]

Yang diukur (bukan diklaim):
  1. press easing   : tombol `active:scale-95` → transitionProperty memuat transform
  2. burst cap      : `.enter` yang animationName = none (anak ke-9 dst)
  3. max frame      : klik tab, ukur frame terpanjang (rAF) + longtask
  4. reduced-motion : emulasi reduce → jumlah animasi berjalan harus 0
  5. idle animasi   : jumlah animasi infinite saat diam
Cookie auth dihitung dari APP_PIN + data/auth-epoch (nol cetak rahasia).
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = Path("./.env.local")
BASE = "http://127.0.0.1:3112"


def pin() -> str:
    for line in ENV.read_text().splitlines():
        line = line.strip()
        if line.startswith("APP_PIN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("APP_PIN tidak ada di env")


def cookie_value() -> str:
    epoch_file = ROOT / "data" / "auth-epoch"
    epoch = epoch_file.read_text().strip() if epoch_file.exists() else ""
    msg = f"at:{pin()}:{epoch}" if epoch else f"at:{pin()}"
    return hashlib.sha256(msg.encode()).hexdigest()[:32]



RECORDER = """
() => {
  window.__rec = { frames: [], long: [] };
  let last = performance.now();
  (function loop() {
    requestAnimationFrame((now) => { window.__rec.frames.push(now - last); last = now; loop(); });
  })();
  try {
    new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__rec.long.push(e.duration)))
      .observe({ entryTypes: ["longtask"] });
  } catch (e) {}
  return true;
}
"""

READ = """
() => {
  const f = window.__rec.frames.slice(2);   // buang 2 frame pemanasan
  const sorted = [...f].sort((a, b) => a - b);
  const out = {
    max: Math.round(Math.max(...f) * 10) / 10,
    p95: Math.round(sorted[Math.floor(sorted.length * 0.95)] * 10) / 10,
    frames: f.length,
    longtask_max: window.__rec.long.length ? Math.round(Math.max(...window.__rec.long)) : 0,
  };
  window.__rec = { frames: [], long: [] };
  return out;
}
"""

MEASURE = """
() => {
  const t0 = performance.now();
  const frames = [];
  let last = t0;
  return new Promise((res) => {
    function tick(now) {
      frames.push(now - last); last = now;
      if (now - t0 < 1200) requestAnimationFrame(tick);
      else res({ max: Math.max(...frames), p95: frames.sort((a,b)=>a-b)[Math.floor(frames.length*0.95)], n: frames.length });
    }
    requestAnimationFrame(tick);
  });
}
"""


def main() -> int:
    shot = sys.argv[sys.argv.index("--shot") + 1] if "--shot" in sys.argv else "anim"
    from playwright.sync_api import sync_playwright

    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        ctx.add_cookies([{"name": "at_auth", "value": cookie_value(), "domain": "127.0.0.1", "path": "/"}])
        pg = ctx.new_page()
        pg.goto(BASE + "/", wait_until="networkidle")
        time.sleep(1.2)

        out["title"] = pg.title()
        out["url"] = pg.url

        # 1. press easing
        out["press"] = pg.evaluate(r"""() => {
          const els = [...document.querySelectorAll('button,a')].filter(e => /scale-9|scale-\[/.test(e.className||''));
          const withT = els.filter(e => getComputedStyle(e).transitionProperty.includes('transform'));
          return { total: els.length, with_transform: withT.length,
                   sample: els[0] ? getComputedStyle(els[0]).transitionProperty + ' / ' + getComputedStyle(els[0]).transitionDuration : null };
        }""")

        # 2. burst cap
        out["cap"] = pg.evaluate("""() => {
          const all = [...document.querySelectorAll('.enter')];
          const none = all.filter(e => getComputedStyle(e).animationName === 'none');
          return { total: all.length, animation_none: none.length };
        }""")

        # 5. idle animations
        out["idle_anims"] = pg.evaluate("""() => document.getAnimations()
          .filter(a => a.playState === 'running' && a.effect && a.effect.getTiming().iterations === Infinity)
          .map(a => (a.animationName || a.constructor.name)).length""")

        # 3. max frame saat pindah tab. PENTING: pakai nav button by index —
        # `text=Garapan` dulu klik elemen lain (nol pindah tab) sehingga angka
        # "switch" yang dilaporkan sebenarnya mengukur layar diam.
        nav = lambda i: pg.locator("nav button").nth(i)

        def switch(idx, label):
            pg.evaluate(RECORDER)          # mulai rekam SEBELUM klik
            nav(idx).click()
            pg.wait_for_timeout(1100)      # biarkan render + animasi selesai
            out[label] = pg.evaluate(READ)

        switch(1, "switch_garapan")
        pg.wait_for_timeout(300)
        switch(0, "switch_peluang")
        pg.wait_for_timeout(300)
        # 3b. lantai: animasi dimatikan paksa → biaya render murni React
        pg.add_style_tag(content="*{animation:none!important;transition:none!important}")
        switch(1, "switch_garapan_noanim")
        pg.wait_for_timeout(300)
        switch(0, "switch_peluang_noanim")

        pg.screenshot(path=f"./cache/scratch/{shot}-peluang.png", full_page=False)
        nav(1).click()
        pg.wait_for_timeout(900)
        pg.screenshot(path=f"./cache/scratch/{shot}-garapan.png", full_page=False)
        nav(2).click()
        pg.wait_for_timeout(900)
        pg.screenshot(path=f"./cache/scratch/{shot}-agent.png", full_page=False)

        # 4. reduced motion
        ctx2 = b.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        ctx2.add_cookies([{"name": "at_auth", "value": cookie_value(), "domain": "127.0.0.1", "path": "/"}])
        p2 = ctx2.new_page()
        p2.goto(BASE + "/", wait_until="networkidle")
        time.sleep(0.8)
        out["reduced"] = p2.evaluate("""() => ({
          anims: document.getAnimations().filter(a => a.playState === 'running').length,
          trans: [...document.querySelectorAll('button')].filter(e => getComputedStyle(e).transitionProperty !== 'none').length
        })""")
        b.close()

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
