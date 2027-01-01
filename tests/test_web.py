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
    assert s == 200 and "&lt;script&gt;" not in body.split("<pre>")[1] and "<script>" not in body and "first launch" in body
    s, body = answer("mint=" + MINT + "&lang=ru", "1.1.1.1", C(), lim)
    assert C.n == 1 and "первый запуск" in body and 'lang="ru"' in body          # same cached facts, Russian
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
        assert r.status == 200 and "SIGNAL check" in body and "first launch" in body
    finally:
        ThreadingHTTPServer.serve_forever = orig
        if "s" in srv: srv["s"].shutdown()


def test_how_it_works_section():
    from src.web.server import section_page
    en = section_page("/how"); ru = section_page("/how", "lang=ru")
    assert "class=on" in en and "How it works" in en and "no request logs" in en
    assert "Как это работает" in ru


def test_policy_pages_render():
    from src.web.server import doc_page
    pr, te = doc_page("/privacy"), doc_page("/terms")
    assert "<h1>Privacy</h1>" in pr and "10 seconds" in pr and "<strong>" in pr
    assert "<blockquote>" in te and "not financial" in te and "<ol>" in te
    assert doc_page("/nope") is None


def test_tested_numbers_and_static_files():
    from src.web.server import STATIC, render, section_page
    en = section_page("/test"); home = render("", "", "en")
    assert 'href="/test"' in home and 'href="/how"' in home and "0.53%" not in home and "#test" not in home   # every menu item is its own page
    assert "4.72%" in en and "0.53%" in en and "2.88%" in en and "RESULTS_flags_2026-12.md" in en and "Hidden funding: Failed" in en and "prefers-color-scheme" not in en
    assert all(data for data, _ in STATIC.values())
