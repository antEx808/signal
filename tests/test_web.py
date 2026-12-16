import threading, urllib.request
from src.web.server import Limits, answer

MINT = "Mint1111111111111111111111111111111111pump"

class C:
    n = 0
    def facts(self, m): C.n += 1; return {"mint": m, "age_min": 3, "creator_kind": "new", "n_other": 0, "g_other": 0,
                                          "truncated": False, "n_buyers": 0, "dev_buy": 0, "snipers": 0, "dev_sold": 0}

def test_answer_flow_and_escaping():
    t = {"now": 1000.0}; lim = Limits(clock=lambda: t["now"], per_ip_sec=10, daily_cap=2)
    s, body = answer("", "1.1.1.1", C(), lim); assert s == 200 and "<pre>" not in body
    s, body = answer("mint=hello", "1.1.1.1", C(), lim); assert "look like a Solana" in body
    s, body = answer("mint=" + MINT + "<script>", "1.1.1.1", C(), lim)
    assert s == 200 and "<script>" not in body and "other tokens from this wallet" in body and 'class="card"' in body
    s, body = answer("mint=" + MINT + "&lang=ru", "1.1.1.1", C(), lim)
    assert C.n == 1 and "токенов с этого кошелька" in body and 'lang="ru"' in body          # same cached facts, Russian
    s, body = answer("mint=" + MINT, "1.1.1.1", C(), lim); assert s == 200 and C.n == 1   # cached, no limit hit
    s, body = answer("mint=" + MINT.replace("1", "2"), "1.1.1.1", C(), lim); assert s == 429 and "wait a few seconds" in body
    t["now"] += 11
    s, body = answer("mint=" + MINT.replace("1", "3"), "1.1.1.1", C(), lim); assert s == 200
    t["now"] += 11
    s, body = answer("mint=" + MINT.replace("1", "4"), "1.1.1.1", C(), lim); assert "Daily check limit" in body

def test_errors_hidden():
    class Boom:
        def facts(self, m): raise RuntimeError("api_key=SECRET")
    s, body = answer("mint=" + MINT, "ip", Boom(), Limits(), log=lambda m: None)
    assert "SECRET" not in body and "check this token right now" in body

def test_real_http_server():
    import src.web.server as ws
    from http.server import ThreadingHTTPServer
    class Chk(C):
        def refresh_grads(self): pass
    orig = ThreadingHTTPServer.serve_forever
    srv = {}
    def capture(self, *a, **k):
        srv["s"] = self; return orig(self, *a, **k)
    ThreadingHTTPServer.serve_forever = capture
    try:
        th = threading.Thread(target=ws.serve, args=(Chk(), 18765), kwargs={"log": lambda m: None}, daemon=True); th.start()
        import time
        for _ in range(50):
            try:
                r = urllib.request.urlopen(f"http://127.0.0.1:18765/?mint={MINT}", timeout=2); break
            except Exception: time.sleep(0.1)
        body = r.read().decode()
        assert r.status == 200 and "SIGNAL check" in body and "other tokens from this wallet" in body
    finally:
        ThreadingHTTPServer.serve_forever = orig
        if "s" in srv: srv["s"].shutdown()


def test_how_it_works_section():
    from src.web.server import render
    en = render("", "", "en"); ru = render("", "", "ru")
    assert "<details>" in en and "How it works" in en and "no request logs" in en
    assert "Как это работает" in ru


def test_policy_pages_render():
    from src.web.server import doc_page
    pr, te = doc_page("/privacy"), doc_page("/terms")
    assert "<h1>Privacy</h1>" in pr and "10 seconds" in pr and "<strong>" in pr
    assert "<blockquote>" in te and "not financial" in te and "<ol>" in te
    assert doc_page("/nope") is None


def test_redesign_page_static_and_lang():
    from src.web.server import render, static_file
    en = render("", "", "en"); ru = render("", "", "ru")
    for page in (en, ru):
        assert "googleapis" not in page and "<script" not in page          # no third-party requests, no JS
        assert "/static/whale.png" in page and "/static/founder.jpg" in page
    assert 'lang="en"' in en and "Facts first" in en and 'href="/?lang=ru"' in en    # English base, language menu
    assert "Сначала факты" in ru
    assert static_file("/static/whale.png")[1] == "image/png"
    assert static_file("/static/founder.jpg")[1] == "image/jpeg"
    for bad in ("/static/../server.py", "/static/.hidden.png", "/static/x.py", "/static/a/b.png", "/static/"):
        assert static_file(bad) is None


def test_all_languages_complete_and_render():
    from src.web.i18n import LANGS, T
    from src.web.server import render
    keys = set(T["en"])
    for l in LANGS:
        assert set(T[l]) == keys, l
        assert len(T[l]["how"]) == len(T["en"]["how"]) and len(T[l]["trust"]) == 3, l
        page = render("", "", l)
        assert "{" not in page.split("</style>")[1] and "}" not in page.split("</style>")[1], l   # no unfilled fields
        import html as _h
        assert _h.escape(T[l]["h1"]) in page, l
        assert page.count('hreflang=') == len(LANGS) and 'aria-current="true"' in page
    assert 'lang="zh-Hans"' in render("", "", "zh")


def test_card_language_fallback_and_note():
    from src.web.server import Limits, answer, render
    FACTS = {"mint": "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU", "age_min": 180, "creator_kind": "serial_fail",
             "n_other": 14, "g_other": 0, "truncated": False, "curve": [18.7, 0.22], "n_buyers": 9, "snipers": 5,
             "dev_buy": 1.5, "dev_sold": 2.0}
    class C:
        def facts(self, m): return dict(FACTS, mint=m)
    MINT = FACTS["mint"]
    s, zh = answer("lang=zh&mint=" + MINT, "1.1.1.1", C(), Limits())
    assert "创建者" in zh and "other tokens in 48 h" in zh and "代币卡片以英文显示" in zh      # zh titles, English lines + note
    s, ru = answer("lang=ru&mint=" + MINT, "1.1.1.2", C(), Limits())
    assert "Создатель" in ru and "ни один не вышел" in ru and "代币" not in ru
    s, bad = answer("lang=xx&mint=" + MINT, "1.1.1.3", C(), Limits())
    assert 'lang="en"' in bad and "Early buyers" in bad
    s, de = answer("lang=de&mint=hello", "1.1.1.4", C(), Limits())
    assert "Solana-Token-Adresse" in de and "Die Token-Karte" not in de                     # no card note on messages
    withmint = render('a"<b', "x", "en")
    assert "mint=a%22%3Cb" in withmint and 'a"<b' not in withmint


def test_card_blocks_match_bot_text():
    from src.web.card import blocks, card_html
    f = {"mint": "M" * 40 + "pump", "age_min": 61, "creator_kind": "serial_fail", "n_other": 14, "g_other": 0,
         "truncated": True, "chain": 3, "chain_age_min": 40, "origin": "hidden", "flag_b": True,
         "grad_min": 5, "grad_secs": 0, "n_buyers": 1, "snipers": 1, "dev_buy": 0.5, "dev_sold": 0.004}
    b = {k: (lines, warn, prog) for k, lines, warn, prog in blocks(f, "en")}
    assert list(b) == ["b_creator", "b_funding", "b_curve", "b_buyers"]
    assert b["b_creator"][1] and b["b_creator"][0][0].startswith("≥14 other tokens")             # label moved to the title
    assert b["b_funding"][1] and b["b_funding"][0][0].startswith("Creator's SOL came through 3")  # ⚠️🔗 stripped, warn kept
    assert b["b_curve"] == (b["b_curve"][0], True, 1.0) and "same second" in b["b_curve"][0][1]
    assert b["b_buyers"][1] and "<0.01" in b["b_buyers"][0][-1]
    h = card_html(dict(f, mint='<x>"' + "M" * 40), "en")
    assert "<x>" not in h and "&lt;x&gt;" in h and "solscan.io/token/" in h
    assert blocks({"mint": "m", "age_min": 1}, "en") == []                                        # nothing known -> no blocks


def test_og_preview_image():
    from src.web.server import render, static_file
    page = render("", "", "en")
    assert 'content="https://signalcheck.duckdns.org/static/og.png?v=2027a"' in page and "summary_large_image" in page
    data, ctype = static_file("/static/og.png")
    assert ctype == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) < 300_000


def test_jan_review_fixes():
    from src.web.server import _inline_md, render
    from src.web.card import card_html
    from src.web import i18n
    # a quote can't close an href
    import re
    out = _inline_md('[x](https://a.example"onclick="alert(1))')
    assert not re.search(r"<a[^>]*onclick", out)          # stays plain text outside the tag
    # Russian card age in Russian, warning not by colour alone, never an empty card
    f = {"mint": "Mint1111111111111111111111111111111111pump", "age_min": 65, "creator_kind": "serial_fail",
         "n_other": 5, "g_other": 0, "truncated": False}
    ru = card_html(f, "ru")
    age = ru.split('class="ca">')[1].split("<")[0]
    assert "h " not in age and "min" not in age, age
    assert "⚠ " in ru
    empty = card_html({"mint": f["mint"], "age_min": 3}, "en")
    assert i18n.T["en"]["few"] in empty
    # January texts: no 'current' test, no SOON, no overclaims
    for l in i18n.LANGS:
        t = i18n.T[l]
        assert t["few"] and t["soon"] not in ("SOON", "СКОРО")
    en = i18n.T["en"]
    assert "Current" not in en["now_b"] and "comes with a receipt" not in en["a2"]
    assert "No quiet edits" not in str(en["trust"]) and "one command" not in str(en["trust"])
    assert "snipers or bundles" not in " ".join(en["how"]) and "usually by the creator" not in " ".join(en["how"])


def test_html_security_headers():
    import threading, urllib.request
    from http.server import HTTPServer
    import src.web.server as srv
    assert "frame-ancestors 'none'" in srv._CSP and "script-src" not in srv._CSP
