#!/usr/bin/env python3
"""Uji G1–G3 di menu Garapan: klik satu task, ukur animasi yang benar-benar jalan,
lalu klik lagi untuk mengembalikan state. Nol klaim tanpa angka."""
import hashlib
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(".")
ENV = Path("./.env.local")
BASE = "http://127.0.0.1:3112"


def cookie_value() -> str:
    pin = ""
    for line in ENV.read_text().splitlines():
        if line.strip().startswith("APP_PIN="):
            pin = line.split("=", 1)[1].strip().strip('"').strip("'")
    ep = ROOT / "data" / "auth-epoch"
    epoch = ep.read_text().strip() if ep.exists() else ""
    msg = f"at:{pin}:{epoch}" if epoch else f"at:{pin}"
    return hashlib.sha256(msg.encode()).hexdigest()[:32]


out = {}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    ctx.add_cookies([{"name": "at_auth", "value": cookie_value(), "domain": "127.0.0.1", "path": "/"}])
    pg = ctx.new_page()
    pg.goto(BASE + "/", wait_until="networkidle")
    pg.locator("nav button").nth(1).click()  # Garapan (text= dulu klik elemen lain)
    pg.wait_for_timeout(1400)

    out["sheen_spans"] = pg.evaluate("() => document.querySelectorAll('.bar-sheen').length")
    out["cb"] = pg.evaluate("() => document.querySelectorAll('.cb').length")
    out["task_t"] = pg.evaluate("""() => {
      const all = [...document.querySelectorAll('.task-t')];
      const done = all.filter(e => e.classList.contains('done'));
      return { total: all.length, done: done.length,
               done_deco: done[0] ? getComputedStyle(done[0]).textDecorationColor : null,
               pending_deco: all.find(e => !e.classList.contains('done'))
                 ? getComputedStyle(all.find(e => !e.classList.contains('done'))).textDecorationColor : null };
    }""")

    # klik task pertama yang BELUM selesai
    btn = pg.locator("li button.min-h-10").first
    before = pg.evaluate("() => document.querySelectorAll('.task-t.done').length")
    btn.click()
    pg.wait_for_timeout(60)
    out["after_click"] = pg.evaluate("""() => {
      const on = document.querySelector('.cb-on');
      const flash = document.querySelector('.row-flash');
      const tick = document.querySelector('.tick');
      return {
        cb_on: Boolean(on),
        cb_anim: on ? getComputedStyle(on).animationName : null,
        row_flash: Boolean(flash),
        flash_anim: flash ? getComputedStyle(flash).animationName : null,
        tick_anim: tick ? getComputedStyle(tick).animationName : null,
        tick_dashoffset: tick ? getComputedStyle(tick).strokeDashoffset : null,
      };
    }""")
    pg.wait_for_timeout(900)
    after = pg.evaluate("() => document.querySelectorAll('.task-t.done').length")
    out["done_count"] = {"before": before, "after": after}

    # kembalikan state: klik task yang sama sekali lagi
    pg.locator("li button.min-h-10").first.click()
    pg.wait_for_timeout(900)
    out["restored_done_count"] = pg.evaluate("() => document.querySelectorAll('.task-t.done').length")
    b.close()

print(json.dumps(out, indent=2, ensure_ascii=False))
