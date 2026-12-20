"""SIGNAL check — web page (MVP, 2026-12-12). Same card as the Telegram bot, served by the stdlib HTTP server.
GET /            -> form
GET /?mint=ADDR  -> form + card
Limits: one check per IP every `per_ip_sec`, `daily_cap` checks a day in total, card cache per mint.
Error details go to the server log only."""
import json, os, re
import html, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse
from src.bot.telegram_bot import find_mint, render_card
from src.web.card import card_html
from src.web.i18n import CARD_LANGS, HTML_LANG, LANGS, NAMES, T

PAGE = """<!doctype html><html lang="{html_lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SIGNAL check</title><link rel="icon" href="/icon.png">
<meta name="description" content="Free pump.fun token check from public Solana data: creator history, funding chain, path to graduation, early buyers.">
<meta property="og:title" content="SIGNAL check — pump.fun token facts"><meta property="og:type" content="website">
<meta property="og:description" content="Creator history, funding chain, path to graduation and early buyers, from public Solana data. Not advice.">
<meta property="og:image" content="https://signalcheck.duckdns.org/static/og.png?v=2027a"><meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630"><meta property="og:image:alt" content="SIGNAL: pump.fun token check. Facts first. Then decide.">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="https://signalcheck.duckdns.org/static/og.png?v=2027a">
<meta name="theme-color" content="#020b0a">
<style>
@font-face{{font-family:SG;font-weight:700;font-display:swap;src:url(/static/space-grotesk-latin-700-normal.woff2) format("woff2")}}
@font-face{{font-family:JB;font-weight:500;font-display:swap;src:url(/static/jetbrains-mono-latin-500-normal.woff2) format("woff2")}}
@font-face{{font-family:JB;font-weight:500;font-display:swap;src:url(/static/jetbrains-mono-cyrillic-500-normal.woff2) format("woff2");unicode-range:U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116}}
:root{{--bg:#020b0a;--card:#04120e;--fg:#e8fff4;--mut:#9fcfbb;--dim:#7fbfa6;--acc:#3cf5a0;--bd:#1d5a43;--ln:#12392b}}
*{{box-sizing:border-box}} html{{scroll-behavior:smooth}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
a{{color:var(--acc)}} a:hover{{color:#8dffc9}} :focus-visible{{outline:2px solid var(--acc);outline-offset:2px}}
.wrap{{max-width:1120px;margin:0 auto;padding:0 20px}}
header{{position:sticky;top:0;z-index:2;background:rgba(2,11,10,.92);border-bottom:1px solid var(--ln)}}
nav{{display:flex;flex-wrap:wrap;align-items:center;gap:10px 22px;padding:12px 0}}
nav a{{color:#cfeee0;text-decoration:none;font-size:15px}} .links{{display:flex;gap:22px}} nav a:hover{{color:var(--acc)}}
.brand{{display:flex;align-items:center;gap:10px;margin-right:auto;color:var(--fg);font:700 20px/1 SG,system-ui,sans-serif;letter-spacing:1px}}
.brand img{{width:34px;height:34px;border-radius:50%}}

.k{{font:500 14px JB,ui-monospace,monospace;letter-spacing:3px;color:var(--acc);text-transform:uppercase}}
h1,h2{{font-family:SG,system-ui,sans-serif;line-height:1.08}}
h1{{font-size:clamp(34px,6vw,58px);margin:14px 0}} h2{{font-size:clamp(26px,4vw,38px);margin:12px 0 24px}}
.glow{{color:var(--acc);text-shadow:0 0 20px rgba(60,245,160,.45)}}
.lead{{font-size:18px;color:var(--mut);margin:0 0 26px;max-width:720px}}
section{{padding:56px 0;border-top:1px solid var(--ln)}} section.hero{{border-top:0;padding:56px 0 40px}}
form{{display:flex;flex-wrap:wrap;gap:10px;max-width:760px}}
input{{flex:1 1 300px;min-width:0;height:56px;padding:0 18px;border-radius:12px;border:1.5px solid var(--bd);background:var(--card);
color:var(--fg);font:500 16px JB,ui-monospace,monospace}} input:focus{{border-color:var(--acc);outline:none}}
button{{height:56px;padding:0 28px;border:0;border-radius:12px;background:var(--acc);color:#02140d;font-weight:700;font-size:17px;
cursor:pointer;box-shadow:0 0 22px rgba(60,245,160,.35)}}
.small{{font-size:14px;color:var(--dim);margin:12px 0 0}}
pre{{white-space:pre-wrap;word-break:break-word;background:var(--card);border:1.5px solid var(--bd);border-radius:16px;
padding:20px;margin:24px 0 0;max-width:760px;font:15px/1.6 system-ui,sans-serif}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:18px}}
.box{{display:block;border:1px solid var(--bd);border-radius:14px;padding:22px;color:var(--fg);text-decoration:none}}
.box h3{{margin:8px 0;font-size:20px}} .box p{{margin:0;color:var(--mut)}} .num{{font:500 14px JB,monospace;color:var(--acc)}}
a.box:hover{{border-color:var(--acc)}}
.now{{margin-top:22px;display:flex;flex-wrap:wrap;align-items:center;gap:12px 20px;border:1px solid var(--acc);border-radius:14px;
padding:18px 22px;background:rgba(60,245,160,.06)}} .now div{{flex:1 1 300px}}
.tag{{font:500 12px JB,monospace;color:var(--acc);margin-left:6px}}
details{{margin-top:22px;max-width:760px;background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:14px 18px}}
summary{{cursor:pointer;font-weight:600}} details ul{{padding-left:18px;margin:8px 0 0}} details li{{margin:6px 0;color:var(--mut)}}
.me{{display:flex;flex-wrap:wrap;align-items:center;gap:28px 40px}}
.me img{{width:240px;height:240px;object-fit:cover;border-radius:20px;border:1.5px solid var(--acc);box-shadow:0 0 32px rgba(60,245,160,.25)}}
.me div{{flex:1 1 340px}} .me p{{font-size:18px;color:var(--mut);margin:0 0 12px}}
.btn{{display:inline-block;text-decoration:none;border:1px solid var(--bd);border-radius:10px;padding:10px 16px;margin:6px 8px 0 0}}
footer{{border-top:1px solid var(--ln)}} footer .wrap{{display:flex;flex-wrap:wrap;gap:10px 22px;padding:24px 20px 40px;font-size:14px;color:var(--dim)}}
footer span{{margin-right:auto}}
.card{{margin:24px 0 0;max-width:760px;border:1.5px solid var(--bd);border-radius:16px;background:var(--card);overflow:hidden}}
.ch{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;padding:14px 20px;border-bottom:1px solid var(--ln);font:500 14px JB,monospace}}
.cm{{color:#cfeee0}} .ca{{color:var(--dim)}}
.cg{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}}
.cb{{padding:16px 20px;border-bottom:1px solid var(--ln)}} .cb p{{margin:6px 0 0;color:var(--fg)}}
.ct{{font-size:12px;letter-spacing:2px;text-transform:uppercase;color:var(--dim);font-weight:600}}
.cb.warn .ct{{color:#ffb4a8}} .cb.warn p:first-of-type{{color:#ffd2ca}}
.bar{{height:10px;border-radius:5px;background:#0f3d2c;margin-top:10px;overflow:hidden}} .bar i{{display:block;height:100%;background:var(--acc)}}
.cf{{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;padding:12px 20px;font-size:13px;color:var(--dim)}} .cf .btn{{margin:0;font-size:14px}}
.lm{{position:relative;margin:0;padding:0;border:0;background:none;max-width:none}}
.lm summary{{list-style:none;font:500 14px JB,monospace;color:var(--dim);border:1px solid var(--bd);border-radius:8px;padding:6px 10px}}
.lm summary::-webkit-details-marker{{display:none}}
.lm div{{position:absolute;right:0;top:40px;z-index:3;display:grid;min-width:170px;background:var(--card);border:1px solid var(--bd);
border-radius:12px;padding:6px}} .lm div a{{padding:9px 12px;border-radius:8px}} .lm div a:hover,.lm div a[aria-current]{{background:#0b2a1f;color:var(--acc)}}
@media (max-width:700px){{.lm{{order:2;margin-left:auto}} .links{{order:3;width:100%;overflow-x:auto;gap:18px;scrollbar-width:none;padding-bottom:2px}} .links a{{white-space:nowrap;flex:0 0 auto}} section{{padding:44px 0}} .me img{{width:200px;height:200px}}}}
</style></head><body>
<header><div class="wrap"><nav aria-label="Main">
<a class="brand" href="/?lang={lang}"><img src="/static/whale.png?v=2027a" alt="">SIGNAL</a>
<div class="links"><a href="#check">{n_check}</a><a href="#trust">{n_trust}</a><a href="#more">{n_more}</a><a href="#about">{n_about}</a></div>
<details class="lm"><summary aria-label="Language">{code} ▾</summary><div>{menu}</div></details></nav></div></header>
<main class="wrap">
<section class="hero" id="check"><div class="k">&gt; {kicker}</div>
<h1>SIGNAL check<br><span class="glow">{h1}</span></h1>
<p class="lead">{sub}</p>
<p class="small" style="margin:0 0 18px">{scale}</p>
<form method="get" action="/"><label for="mint" style="position:absolute;left:-9999px">{ph}</label>
<input id="mint" name="mint" placeholder="{ph}" value="{mint}" autocomplete="off" spellcheck="false">
<input type="hidden" name="lang" value="{lang}"><button type="submit">{btn}</button></form>
<p class="small">{small}</p>{card}
{how}
</section>
<section id="trust"><div class="k">&gt; {t_k}</div><h2>Receipts, not vibes.</h2>
<div class="grid">{trust}</div>
<div class="now"><div><strong>{now_b}</strong> {now}</div><a href="https://github.com/antEx808/signal/blob/main/research/PREREG_flags_2026-12.md">{rules} ↗</a></div>
</section>
<section id="more"><div class="k">&gt; {m_k}</div><div class="grid" style="margin-top:20px">
<a class="box" href="https://t.me/signal_check_sol_bot"><h3>{bot}</h3><p>{bot_d}</p></a>
<div class="box"><h3>Stampcall<span class="tag">{soon}</span></h3><p>{ci_d}</p></div>
<a class="box" href="/api/check?mint="><h3>JSON API</h3><p style="font:500 14px JB,monospace">/api/check?mint=…</p></a>
</div></section>
<section id="about"><div class="me"><img src="/static/founder.jpg?v=2027a" alt="{alt}" loading="lazy" width="240" height="240">
<div><div class="k">&gt; {a_k}</div><h2 style="margin-bottom:14px">AntEx</h2><p>{a1}</p><p>{a2}</p>
<a class="btn" href="https://x.com/KenigWhales">X ↗</a><a class="btn" href="mailto:antex808@gmail.com">antex808@gmail.com</a></div></div>
</section>
<p class="small" style="padding-bottom:24px">{disclaimer}</p>
</main>
<footer><div class="wrap"><span>SIGNAL · {nfa}</span><a href="/privacy">Privacy</a><a href="/terms">Terms</a>
<a href="https://github.com/antEx808/signal">Open source</a><a href="https://t.me/signal_check_sol_bot">Telegram bot</a></div></footer>
</body></html>"""


class Limits:
    def __init__(self, clock=time.time, per_ip_sec=10, daily_cap=500, cache_sec=60):
        self.clock, self.per_ip_sec, self.daily_cap, self.cache_sec = clock, per_ip_sec, daily_cap, cache_sec
        self.last_ip, self.day, self.count, self.cache = {}, None, 0, {}
        self.lock = threading.Lock()

    def cached(self, mint):
        with self.lock:
            hit = self.cache.get(mint)
            return hit[1] if hit and self.clock() - hit[0] < self.cache_sec else None

    def store(self, mint, card):
        with self.lock:
            self.cache[mint] = (self.clock(), card)
            if len(self.cache) > 2000:
                for k in sorted(self.cache, key=lambda k: self.cache[k][0])[:1000]: del self.cache[k]

    def allow(self, ip):
        """-> None if allowed, else a message for the user."""
        with self.lock:
            now = self.clock(); day = int(now // 86400)
            for k in [k for k, t in self.last_ip.items() if now - t >= self.per_ip_sec]: del self.last_ip[k]   # privacy: 10 s max
            if day != self.day: self.day, self.count = day, 0
            if self.count >= self.daily_cap: return "cap"
            if now - self.last_ip.get(ip, 0) < self.per_ip_sec: return "wait"
            self.last_ip[ip] = now; self.count += 1
            if len(self.last_ip) > 10000: self.last_ip.clear()
            return None


UI = {l: {k: T[l][k] for k in ("sub", "ph", "btn", "bad", "fail", "wait", "cap")} for l in LANGS}
HOW = {l: (T[l]["how_t"], T[l]["how"]) for l in LANGS}


def pick_lang(raw):
    return raw if raw in LANGS else "en"


_HOW_LEAD = re.compile(r"^(?:[👤🎓📈🛒]|⚡)(?:\s*/\s*⚡)?\s*")


def how_html(lang="en"):
    title, items = HOW[lang]
    # the web card shows no emoji (card.py strips them), so the legend drops its leading ones too
    lis = "".join(f"<li>{html.escape(_HOW_LEAD.sub('', x))}</li>" for x in items)
    return f"<details><summary>{html.escape(title)}</summary><ul>{lis}</ul></details>"


DOC_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · SIGNAL check</title><link rel="icon" href="/icon.png">
<style>:root{{color-scheme:light dark;--bg:#f6f7f9;--fg:#15181d;--mut:#5b6470;--card:#fff;--bd:#dde1e6;--acc:#0b63c5}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1216;--fg:#e8ebef;--mut:#9aa4b1;--card:#171b21;--bd:#2a3038;--acc:#5aa2ff}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:720px;margin:0 auto;padding:24px 16px 48px;overflow-wrap:anywhere}} a{{color:var(--acc)}} h1{{font-size:26px}} h2{{font-size:19px;margin-top:28px}}
blockquote{{margin:16px 0;padding:12px 16px;background:var(--card);border:1px solid var(--bd);border-left:4px solid var(--acc);border-radius:8px}}
li{{margin:6px 0}} .back{{font-size:14px}}</style></head><body><main><p class="back"><a href="/">← SIGNAL check</a></p>
{body}</main></body></html>"""
_DOCS = {"/privacy": "PRIVACY.md", "/terms": "TERMS.md"}


def _inline_md(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    # quotes are excluded from URLs so an href can never be closed early (own files today, safe tomorrow)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s\"']+)\)", r'<a href="\2">\1</a>', t)
    return re.sub(r"(?<![\"'>=])(https?://[^\s<\"']+[^\s<.,)\"'])", r'<a href="\1">\1</a>', t)


def md_to_html(md):
    """Tiny Markdown subset for our own policy files: #/## headings, > quote, - and 1. lists, paragraphs."""
    out, lst = [], None
    for block in re.split(r"\n\s*\n", md.strip()):
        lines = block.splitlines()
        if lines[0].startswith("## "): out.append(f"<h2>{_inline_md(lines[0][3:])}</h2>"); continue
        if lines[0].startswith("# "): out.append(f"<h1>{_inline_md(lines[0][2:])}</h1>"); continue
        if lines[0].startswith("> "): out.append("<blockquote>" + _inline_md(" ".join(l[2:] for l in lines)) + "</blockquote>"); continue
        if re.match(r"(- |\d+\. )", lines[0]):
            tag = "ol" if lines[0][0].isdigit() else "ul"; items, cur = [], ""
            for l in lines:
                if re.match(r"(- |\d+\. )", l):
                    if cur: items.append(cur)
                    cur = re.sub(r"^(- |\d+\. )", "", l)
                else: cur += " " + l.strip()
            items.append(cur)
            out.append(f"<{tag}>" + "".join(f"<li>{_inline_md(i)}</li>" for i in items) + f"</{tag}>"); continue
        out.append("<p>" + _inline_md(" ".join(lines)) + "</p>")
    return "\n".join(out)


def doc_page(path):
    name = _DOCS.get(path)
    if not name: return None
    p = os.path.join(os.path.dirname(__file__), "..", "..", name)
    try: md = open(p, encoding="utf-8").read()
    except OSError: return None
    title = md.splitlines()[0].lstrip("# ").strip()
    return DOC_PAGE.format(title=html.escape(title), body=md_to_html(md))


def render(mint_text, card_text, lang="en", card_is_message=False, card_block=None):
    t, e = T[lang], html.escape
    card = ""
    if card_block:
        card = card_block
        if t["card_note"]: card += f'<p class="small">{e(t["card_note"])}</p>'
    elif card_text:
        card = f"<pre>{e(card_text)}</pre>"
        if t["card_note"] and not card_is_message: card += f'<p class="small">{e(t["card_note"])}</p>'
    mq = ("&amp;mint=" + e(quote(mint_text, safe=""))) if mint_text else ""
    cur = ' aria-current="true"'
    menu = "".join(f'<a href="/?lang={l}{mq}" hreflang="{l}" lang="{HTML_LANG.get(l, l)}"{cur if l == lang else ""}>{e(NAMES[l])}</a>'
                   for l in LANGS)
    trust = "".join(f'<div class="box"><div class="num">0{i}</div><h3>{e(h)}</h3><p>{e(d)}</p></div>'
                    for i, (h, d) in enumerate(t["trust"], 1))
    plain = {k: e(v) for k, v in t.items() if isinstance(v, str)}
    plain.update(mint=e(mint_text or ""), card=card, how=how_html(lang), lang=lang, html_lang=HTML_LANG.get(lang, lang),
                 menu=menu, code=lang.upper(), trust=trust, disclaimer=e(t["disc"]))
    return PAGE.format(**plain)


def answer(query, ip, checker, limits, log=print):
    """Pure request logic -> (status, html)."""
    q = parse_qs(query)
    lang = pick_lang((q.get("lang") or ["en"])[0])
    raw = (q.get("mint") or [""])[0].strip()[:100]
    if not raw: return 200, render("", "", lang)
    mint = find_mint(raw)
    if not mint: return 200, render(raw, UI[lang]["bad"], lang, card_is_message=True)
    facts = limits.cached(mint)                         # cached facts, rendered in any language
    if facts is None:
        msg = limits.allow(ip)
        if msg: return 429, render(mint, UI[lang][msg], lang, card_is_message=True)
        try:
            facts = checker.facts(mint); limits.store(mint, facts)
        except Exception as e:
            log(f"check failed {mint[:8]}: {type(e).__name__}")
            return 200, render(mint, UI[lang]["fail"], lang, card_is_message=True)
    card_lang = lang if lang in CARD_LANGS else "en"
    if facts.get("not_found"):
        return 200, render(mint, render_card(facts, card_lang, disclaimer=False), lang, card_is_message=True)
    return 200, render(mint, "", lang, card_block=card_html(facts, lang))


API_NOTE = "Information, not advice. Public Solana data; tokens created in the last ~2 days."


def api_answer(query, ip, checker, limits, log=print):
    """GET /api/check?mint=... -> (status, dict). Same cache and limits as the page."""
    q = parse_qs(query)
    mint = find_mint((q.get("mint") or [""])[0].strip()[:100])
    if not mint: return 400, {"error": "bad_mint", "message": "Pass ?mint=<pump.fun token address>."}
    facts = limits.cached(mint)
    if facts is None:
        msg = limits.allow(ip)
        if msg == "wait": return 429, {"error": "rate_limited", "message": "One check per 10 seconds per client."}
        if msg == "cap": return 429, {"error": "daily_cap", "message": "Daily check limit reached."}
        try:
            facts = checker.facts(mint); limits.store(mint, facts)
        except Exception as e:
            log(f"api check failed {mint[:8]}: {type(e).__name__}")
            return 502, {"error": "upstream", "message": "Couldn't check this token right now."}
    return 200, {"mint": mint, "facts": facts, "card": render_card(facts, "en", disclaimer=False), "note": API_NOTE}


try:
    ICON = open(os.path.join(os.path.dirname(__file__), "icon.png"), "rb").read()
except OSError:
    ICON = b""


_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
_STATIC_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


def static_file(path):
    """/static/<name> -> (bytes, content type) or None. Only flat names from our own folder."""
    name = path[len("/static/"):]
    ext = os.path.splitext(name)[1]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,80}", name) or ext not in _STATIC_TYPES: return None
    try: return open(os.path.join(_STATIC_DIR, name), "rb").read(), _STATIC_TYPES[ext]
    except OSError: return None


_CSP = ("default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; font-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def _html_headers(h):
    """No scripts on our pages: a strict CSP and no framing."""
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Content-Security-Policy", _CSP)
    h.send_header("X-Frame-Options", "DENY")
    h.send_header("Referrer-Policy", "no-referrer")


def _client_ip(h):
    ip = h.client_address[0]
    if ip == "127.0.0.1":
        xff = h.headers.get("X-Forwarded-For", "")
        if xff.strip():
            ip = xff.split(",")[-1].strip()
    return ip


def serve(checker, port=8080, log=print, grads_every=600):
    limits = Limits()
    lock = threading.Lock()           # provider client is not thread-safe: one check at a time

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/api/check":
                with lock:
                    status, obj = api_answer(u.query, _client_ip(self), checker, limits, log)
                data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers(); self.wfile.write(data); return
            if u.path in ("/icon.png", "/favicon.ico"):
                data = ICON
                self.send_response(200 if data else 404)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers(); self.wfile.write(data); return
            if u.path.startswith("/static/"):
                hit = static_file(u.path)
                if not hit:
                    self.send_response(404); self.end_headers(); return
                data, ctype = hit
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "public, max-age=604800")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers(); self.wfile.write(data); return
            if u.path in _DOCS:
                page = doc_page(u.path)
                data = (page or "Not found").encode("utf-8")
                self.send_response(200 if page else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                _html_headers(self)
                self.end_headers(); self.wfile.write(data); return
            if u.path not in ("/", "/index.html"):
                self.send_response(404); self.end_headers(); return
            with lock:
                status, body = answer(u.query, _client_ip(self), checker, limits, log)
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            _html_headers(self)
            self.end_headers(); self.wfile.write(data)

        def log_message(self, fmt, *args):
            pass                      # no per-request logs (no IPs on disk)

    def refresher():
        while True:
            try:
                with lock: checker.refresh_grads()
            except Exception as e:
                log(f"grads refresh failed: {type(e).__name__}")
            time.sleep(grads_every)

    threading.Thread(target=refresher, daemon=True).start()
    log(f"listening on :{port}")
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
