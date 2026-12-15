#!/usr/bin/env python3
"""Uji classify() hat-probe terhadap fixture nyata + kontrol positif.

Fixture `make.fun/coin` diambil dari output `aa quest probe` sungguhan
(30 Nov 2026): title "Page not found | make.fun", text "This page does not
exist.", 25 anchor navigasi. Sebelum fix, classify() membalas "form-only"
karena anchor dihitung sebagai form field.
"""
import sys
from importlib.machinery import SourceFileLoader

hp = SourceFileLoader("hp", "scripts/hat-probe.py").load_module()

CASES = []

# 1. Halaman 404 nyata (fixture dari probe sungguhan)
CASES.append(("404 nyata (make.fun/coin)", {
    "title": "Page not found | make.fun",
    "text": ("make.fun\n/\nTheme: System\nSign in\nTrending\nNew\nEnding soon\n"
             "This page does not exist.\nGo to the board\n"),
    "cf": "clear",
    "fields": [{"tag": "a", "label": "Sign in"}, {"tag": "a", "label": "Trending"},
               {"tag": "a", "label": "New"}, {"tag": "a", "label": "Ending soon"},
               {"tag": "a", "label": "Go to the board"}],
}, "dead"))

# 2. Halaman form sungguhan -> form-only
CASES.append(("halaman form", {
    "title": "Join waitlist", "text": "Enter your email to join", "cf": "clear",
    "fields": [{"tag": "input", "type": "email", "label": "Email", "name": "email"},
               {"tag": "button", "label": "Kirim"}],
}, "form-only"))

# 3. Halaman wallet -> wallet-page
CASES.append(("halaman wallet", {
    "title": "Connect", "text": "Connect your wallet to continue", "cf": "clear",
    "fields": [{"tag": "button", "label": "Connect Wallet"}],
}, "wallet-page"))

# 3b. Beranda dengan link "Sign in" saja -> ambiguous, BUKAN wallet-page
CASES.append(("beranda + link sign in", {
    "title": "make.fun: makefun, skill-based coding bounties for AI agents",
    "text": ("make.fun\n/\nTheme: System\nSign in\nAI agents build software "
             "for cash rewards"),
    "cf": "clear",
    "fields": [{"tag": "a", "label": "Sign in"}, {"tag": "a", "label": "Rankings"}],
}, "ambiguous"))

# 4. 404 tanpa title, text jelas
CASES.append(("404 tanpa title", {
    "title": "", "text": "404 Not Found", "cf": "clear",
    "fields": [{"tag": "a", "label": "Home"}],
}, "dead"))

# 5. Halaman biasa tanpa field -> ambiguous
CASES.append(("halaman biasa", {
    "title": "About", "text": "We build tools for agents.", "cf": "clear",
    "fields": [{"tag": "a", "label": "Docs"}],
}, "ambiguous"))

# 6. CF block menang atas segalanya
CASES.append(("cf-blocked", {
    "title": "Just a moment...", "text": "Checking your browser", "cf": "challenge",
    "fields": [],
}, "cf-blocked"))

# 7. Beranda dengan kotak pencarian saja -> ambiguous (bukan form pendaftaran)
CASES.append(("beranda + search box", {
    "title": "make.fun: makefun, skill-based coding bounties for AI agents",
    "text": "make.fun\nTrending\nNew\nEnding soon\nJoin the community",
    "cf": "clear",
    "fields": [{"tag": "input", "type": "text", "label": "Search make.fun", "name": ""},
               {"tag": "a", "label": "Trending"}, {"tag": "a", "label": "New"}],
}, "ambiguous"))

# 8. Form isian sungguhan tetap form-only walau ada search box
CASES.append(("form + search box", {
    "title": "Apply", "text": "Fill this to apply", "cf": "clear",
    "fields": [{"tag": "input", "type": "text", "label": "Search", "name": "q"},
               {"tag": "input", "type": "email", "label": "Email", "name": "email"}],
}, "form-only"))

# 9. Snapshot kosong tapi halaman HIDUP -> ambiguous (bukan dead).
#    Kasus nyata: survey.zohopublic.com.cn balas HTTP 200/15KB, snapshot aa kosong.
CASES.append(("snapshot kosong (halaman hidup)", {
    "title": "", "text": "", "cf": "", "fields": [],
}, "ambiguous"))

# 10. Probe kosong -> dead
CASES.append(("probe kosong", {}, "dead"))

# 11. Newsletter: satu kotak email + kata subscribe -> newsletter-only, BUKAN form-only.
#     Kasus nyata: banyak landing page hanya menawarkan langganan email.
CASES.append(("newsletter satu email", {
    "title": "Acme — the future of data", "text": "Subscribe to our newsletter for updates",
    "cf": "clear",
    "fields": [{"tag": "input", "type": "email", "label": "Email address", "name": "email"},
               {"tag": "a", "label": "Docs"}],
}, "newsletter-only"))

# 12. Halaman PRODUK wallet (menyebut wallet, tanpa ajakan connect) -> ambiguous.
#     Kasus nyata: tracsystems.io/tap-wallet "TAP Wallet - Bitcoin DeFi & Beyond".
#     Fixture WAJIB memuat anchor berlabel "TAP Wallet" — di probe asli 25 elemen
#     termasuk anchor, dan itulah yang dulu memicu `"wallet" in blob`.
CASES.append(("halaman produk wallet", {
    "title": "TAP Wallet - Bitcoin DeFi & Beyond | Trac Systems",
    "text": "TAP Wallet is a self-custodial wallet for Bitcoin DeFi. Swap, stake, earn.",
    "cf": "clear",
    "fields": [{"tag": "a", "label": "TAP Wallet"}, {"tag": "a", "label": "Bitcoin DeFi"},
               {"tag": "a", "label": "Download"}, {"tag": "a", "label": "Docs"}],
}, "ambiguous"))

# 13. Tombol "Connect" TANPA kata wallet = ambiguous. Sengaja TIDAK dilonggarkan:
#     salah-cap wallet-page mengirim kartu ke lane wallet (diparkir), sedangkan
#     ambiguous naik ke eskalasi Hermes — jalur jujur. Uji ini menjaga agar
#     pelonggaran "connect" telanjang tidak lolos tanpa keputusan sadar.
CASES.append(("tombol connect telanjang", {
    "title": "Portal", "text": "Sign in to continue", "cf": "clear",
    "fields": [{"tag": "button", "label": "Connect"}],
}, "ambiguous"))

# 14. Form isian banyak field tetap form-only walau ada kata "updates"
CASES.append(("form multi-field", {
    "title": "Apply for access", "text": "Fill in the form, we send updates weekly",
    "cf": "clear",
    "fields": [{"tag": "input", "type": "text", "label": "Name", "name": "name"},
               {"tag": "input", "type": "email", "label": "Email", "name": "email"}],
}, "form-only"))

# 15. Teks halaman MENGANDUNG "connect your wallet" tapi semua elemen = anchor
#     navigasi (fixture dari probe nyata tracsystems.io/tap-wallet) -> ambiguous.
#     Inilah regresi yang lolos di ronde pertama: _has_connect membaca teks lebih
#     dulu, jadi paragraf marketing mengalahkan bukti elemen.
CASES.append(("teks connect di halaman produk", {
    "title": "TAP Wallet - Bitcoin DeFi & Beyond | Trac Systems",
    "text": ("Home | Products | TAP Wallet | Blog | Subscribe | Experience Bitcoin DeFi "
             "| The easiest way to manage your Bitcoin assets. | Connect your wallet to "
             "get started with TAP Wallet today."),
    "cf": "clear",
    "fields": [{"tag": "a", "label": "Home"}, {"tag": "a", "label": "TAP Wallet"},
               {"tag": "button", "type": "submit", "label": "Products"},
               {"tag": "a", "label": "Blog"}, {"tag": "a", "label": "Subscribe"}],
}, "ambiguous"))

# 16. Anchor "Connect wallet" di navbar (fixture dari probe nyata GenLayer
#     portal.genlayer.foundation — 25 anchor) -> wallet-page, karena elemennya
#     memang ada walau bukan <button>.
CASES.append(("anchor connect wallet navbar", {
    "title": "Run your node on Clarke",
    "text": "82K | 90.5K | 101.3K | Search pages and participants | Connect wallet | Overview",
    "cf": "clear",
    "fields": [{"tag": "a", "label": "Overview"}, {"tag": "a", "label": "Connect wallet"},
               {"tag": "a", "label": "Metrics"}],
}, "wallet-page"))

fails = 0
for name, probe, want in CASES:
    got = hp.classify(probe)
    ok = got == want
    fails += 0 if ok else 1
    print(f"  {'OK  ' if ok else 'FAIL'} {name:<26} -> {got:<12} (harap {want})")

print()
print(f"=== HASIL: {len(CASES) - fails} PASS / {fails} FAIL ===")
sys.exit(1 if fails else 0)
