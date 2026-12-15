#!/usr/bin/env python3
"""test-probe-resolver — gate untuk resolver URL infra di hat-probe.

Yang diuji bukan "bisa ambil jaringan" tapi KEPUTUSAN: kartu ber-link infra
saja harus tetap punya jalur probe, dan resolver tidak boleh mengembalikan
lampiran/URL noise sebagai tujuan program.

Offline: _http_get di-monkeypatch dengan fixture. Nol request nyata.
"""
import importlib.util
import sys

SPEC = importlib.util.spec_from_file_location("hp", "./scripts/hat-probe.py")
hp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hp)

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {name}")
    else:
        FAIL += 1
        print(f"FAIL {name} {detail}")


FIX = {
    "tweet_with_url": '{"text":"Firing is live https://t.co/abc","entities":{"urls":[{"expanded_url":"https://gamatiles.com/firing"}]},"user":{"screen_name":"GAMA_GIWA"}}',
    "tweet_media_only": '{"text":"numbers only https://t.co/xyz","entities":{"media":[{"expanded_url":"https://x.com/GAMA_GIWA/status/1/video/1"}]},"user":{"screen_name":"GAMA_GIWA"}}',
    "tweet_no_url": '{"text":"no link here at all","entities":{},"user":{"screen_name":"x"}}',
    "tg_post": '<div class="tgme_widget_message_text">Register: <a href="https://www.trylumora.space/">site</a></div>',
    "tg_no_url": '<div class="tgme_widget_message_text">no link</div>',
}


def fake_get(url):
    if "syndication" in url:
        if "id=1" in url:
            return FIX["tweet_with_url"]
        if "id=2" in url:
            return FIX["tweet_media_only"]
        return FIX["tweet_no_url"]
    if "t.me/" in url:
        import re as _re
        m = _re.search(r"t\.me/[^/]+/(\d+)", url)
        return FIX["tg_post"] if m and m.group(1) == "111" else FIX["tg_no_url"]
    raise AssertionError(f"url tak terduga: {url}")


hp._http_get = fake_get

# 1. tweet dengan URL proyek → URL proyek
got = hp.resolve_infra_url("https://x.com/GAMA_GIWA/status/1")
check("tweet+url → url proyek", got and got["urls"] == ["https://gamatiles.com/firing"], got)

# 2. tweet yang isinya cuma media → None (lampiran bukan tujuan)
got = hp.resolve_infra_url("https://x.com/GAMA_GIWA/status/2")
check("tweet media-only → None", got is None, got)

# 3. tweet tanpa link → None
got = hp.resolve_infra_url("https://x.com/x/status/3")
check("tweet tanpa url → None", got is None, got)

# 4. post t.me → URL proyek
got = hp.resolve_infra_url("https://t.me/channel-a/111")
check("t.me post → url proyek", got and got["urls"] == ["https://www.trylumora.space/"], got)

# 5. post t.me tanpa link → None
got = hp.resolve_infra_url("https://t.me/channel-a/222")
check("t.me tanpa url → None", got is None, got)

# 6. resolve_card_urls pada kartu infra-only → dapat URL + meta
url, meta = hp.resolve_card_urls(["https://x.com/GAMA_GIWA/status/1"])
check("kartu infra-only → resolve", url == "https://gamatiles.com/firing" and meta and meta["via"] == "x", (url, meta))

# 7. resolve_card_urls TIDAK menyentuh kartu yang sudah punya link non-infra
called = {"n": 0}
_orig = hp.resolve_infra_url


def spy(u):
    called["n"] += 1
    return _orig(u)


hp.resolve_infra_url = spy
url, meta = hp.resolve_card_urls(["https://zayro.trade/"])
check("kartu normal → nol resolve (nol request)", url == "" and meta is None and called["n"] == 0, (url, called))

# 8. noise filter: t.co / pic.x.com / telesco.pe tidak boleh jadi hasil
clean = hp._resolve_clean(["https://t.co/abc", "https://pic.x.com/abc",
                           "https://cdn5.telesco.pe/file/x", "https://real.xyz/app"])
check("noise dibuang, host nyata lolos", clean == ["https://real.xyz/app"], clean)

# 9. Mini App Telegram: tujuan ada, tapi bukan halaman web → kind mini-app
got = hp.resolve_infra_url("https://t.me/AgeOfGramApp/ageofgram?startapp=r323461038")
check("mini-app dikenali", got and got.get("kind") == "mini-app", got)
url, meta = hp.resolve_card_urls(["https://t.me/AgeOfGramApp/ageofgram?startapp=r323461038"])
check("mini-app → url kosong tapi meta kind", url == "" and meta and meta.get("kind") == "mini-app", (url, meta))

# 10. is_infra tetap benar setelah blok baru (regresi)
check("regresi is_infra", hp.is_infra("https://x.com/a/status/1") and not hp.is_infra("https://zayro.trade/"))

# 11. stale verdict: no-target TIDAK mengunci kartu setelah dapat link nyata
#     (diuji di level keputusan, bukan lewat DB — replika aturan seleksi)
def _should_skip(verdict, has_real_link):
    if verdict in ("no-target", "mini-app") and has_real_link:
        return False  # verdict lama tidak berlaku
    return bool(verdict)


check("no-target + link nyata → TIDAK di-skip", _should_skip("no-target", True) is False)
check("mini-app + link nyata → TIDAK di-skip", _should_skip("mini-app", True) is False)
check("no-target tanpa link baru → tetap di-skip (nol loop)", _should_skip("no-target", False) is True)
check("ambiguous tetap di-skip (verdict halaman, bukan link)", _should_skip("ambiguous", True) is True)

print(f"\n{PASS}/{PASS + FAIL} PASS")
sys.exit(0 if FAIL == 0 else 1)
