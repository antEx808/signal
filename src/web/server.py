"""SIGNAL check — web page (MVP, 2026-12-12). Same card as the Telegram bot, served by the stdlib HTTP server.
GET /            -> form
GET /?mint=ADDR  -> form + card
Limits: one check per IP every `per_ip_sec`, `daily_cap` checks a day in total, card cache per mint.
Error details go to the server log only."""
import json, os, re
import html, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from src.bot.telegram_bot import TEXT, find_mint, render_card

PAGE = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SIGNAL check</title><link rel="icon" href="/icon.png">
<meta name="description" content="Free pump.fun token check from public Solana data: creator history, funding chain, path to graduation, early buyers.">
<meta property="og:title" content="SIGNAL check — pump.fun token facts"><meta property="og:type" content="website">
<meta property="og:description" content="Creator history, funding chain, path to graduation and early buyers, from public Solana data. Not advice.">
<meta property="og:image" content="https://signalcheck.duckdns.org/icon.png"><meta name="twitter:card" content="summary">
<style>
:root{{--bg:#0f1115;--card:#181b22;--fg:#e8e8ea;--mut:#9aa0aa;--acc:#7cc4ff;--bd:#2a2f3a}}
@media (prefers-color-scheme: light){{:root{{--bg:#f6f7f9;--card:#fff;--fg:#15171c;--mut:#5b6270;--acc:#0a66c2;--bd:#dde1e7}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:640px;margin:0 auto;padding:24px 16px}}
h1{{font-size:22px;margin:0 0 4px}} p.sub{{color:var(--mut);margin:0 0 20px}}
form{{display:flex;gap:8px}} input{{flex:1;min-width:0;padding:12px;border-radius:10px;border:1px solid var(--bd);
background:var(--card);color:var(--fg);font-size:15px}}
button{{padding:12px 16px;border:0;border-radius:10px;background:var(--acc);color:#000;font-weight:600;font-size:15px}}
pre{{white-space:pre-wrap;word-break:break-word;background:var(--card);border:1px solid var(--bd);border-radius:12px;
padding:16px;margin-top:20px;font:15px/1.55 system-ui,sans-serif}}
.note{{color:var(--mut);font-size:13px;margin-top:24px}}
details{{margin-top:24px;background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:12px 16px}}
summary{{cursor:pointer;font-weight:600}} details ul{{padding-left:18px;margin:8px 0 0}} details li{{margin:6px 0}}
</style></head><body><main>
<h1>SIGNAL check</h1><p class="sub">{sub}</p>
<form method="get" action="/"><input name="mint" placeholder="{ph}" value="{mint}" autocomplete="off">
<input type="hidden" name="lang" value="{lang}"><button type="submit">{btn}</button></form>{card}
{how}
<p class="note">{disclaimer}</p>
<p class="note"><a href="/privacy">Privacy</a> · <a href="/terms">Terms</a> · <a href="https://github.com/antEx808/signal">Open source</a> · <a href="https://t.me/signal_check_sol_bot">Telegram bot</a></p></main></body></html>"""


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


UI = {"en": {"sub": "pump.fun token check: creator history, path to graduation, early buyers.",
              "ph": "Token address (…pump)", "btn": "Check", "bad": "That doesn't look like a Solana token address.",
              "fail": "Couldn't check this token right now. Please try again in a minute.",
              "wait": "Please wait a few seconds between checks.", "cap": "Daily check limit reached. Please try tomorrow."},
      "ru": {"sub": "Проверка токена pump.fun: история создателя, путь до биржи, ранние покупатели.",
             "ph": "Адрес токена (…pump)", "btn": "Проверить", "bad": "Не похоже на адрес токена Solana.",
             "fail": "Не получилось проверить токен сейчас. Попробуйте через минуту.",
             "wait": "Подождите несколько секунд между проверками.", "cap": "Дневной лимит проверок исчерпан. Попробуйте завтра."}}


HOW = {"en": ("How it works", [
    "Paste a pump.fun token address. SIGNAL reads public Solana transactions for the token and its creator. No wallet connection, no sign-in.",
    "👤 Creator: how many other tokens the same wallet launched in the last 48 hours, and how many of them graduated. Wallets that launch many tokens that never graduate are a common pattern.",
    "🎓 / ⚡ Graduation: whether the token already filled its bonding curve and moved to a DEX. ⚡ means the whole curve was bought within seconds of creation, usually by the creator or linked wallets.",
    "📈 Curve: how much SOL is in the bonding curve and how close the token is to graduation.",
    "🛒 Early buyers: buyers in the first 10 minutes, the creator's own buy at launch, and wallets that bought in the very first second (snipers or bundles). 📤 shows that the creator already sold.",
    "Scope: tokens created in the last ~2 days. Data comes from a public Solana RPC and can lag by a minute.",
    "Also in Telegram: @signal_check_sol_bot (works in groups with /check and inline: type @signal_check_sol_bot and an address in any chat). JSON API: /api/check?mint=<address>.",
    "What it doesn't do: no buy or sell advice, no price predictions, no trading. Cards show facts about the past, not forecasts. No account and no request logs."]),
       "ru": ("Как это работает", [
    "Вставьте адрес токена pump.fun. SIGNAL читает публичные транзакции Solana по токену и его создателю. Без подключения кошелька и регистрации.",
    "👤 Создатель: сколько ещё токенов этот кошелёк выпустил за последние 48 часов и сколько из них вышли на биржу. Кошельки, которые выпускают много токенов без выхода на биржу, — частый паттерн.",
    "🎓 / ⚡ Выход на биржу: заполнена ли уже кривая и переехал ли токен на DEX. ⚡ — вся кривая выкуплена за секунды после создания, обычно создателем или связанными кошельками.",
    "📈 Кривая: сколько SOL в кривой и сколько осталось до выхода на биржу.",
    "🛒 Ранние покупатели: покупатели за первые 10 минут, покупка создателя при запуске и кошельки, купившие в первую же секунду (снайперы или бандлы). 📤 — создатель уже продал.",
    "Охват: токены, созданные за последние ~2 дня. Данные из публичного RPC Solana, задержка до минуты.",
    "Также в Telegram: @signal_check_sol_bot (в группах — командой /check, в любом чате — inline: наберите @signal_check_sol_bot и адрес). JSON API: /api/check?mint=<адрес>.",
    "Чего здесь нет: советов купить или продать, прогнозов цены, торговли. Карточка — факты о прошлом, не прогноз. Без аккаунтов и без логов запросов."])}


def how_html(lang="en"):
    title, items = HOW[lang]
    lis = "".join(f"<li>{html.escape(x)}</li>" for x in items)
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
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
    return re.sub(r"(?<![\"'>=])(https?://[^\s<]+[^\s<.,)])", r'<a href="\1">\1</a>', t)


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


def render(mint_text, card_text, lang="en"):
    u = UI[lang]
    card = f"<pre>{html.escape(card_text)}</pre>" if card_text else ""
    return PAGE.format(mint=html.escape(mint_text or ""), card=card, how=how_html(lang), disclaimer=html.escape(TEXT[lang]["disclaimer"]),
                       lang=lang, sub=html.escape(u["sub"]), ph=html.escape(u["ph"]), btn=html.escape(u["btn"]))


def answer(query, ip, checker, limits, log=print):
    """Pure request logic -> (status, html)."""
    q = parse_qs(query)
    lang = "ru" if (q.get("lang") or ["en"])[0] == "ru" else "en"
    raw = (q.get("mint") or [""])[0].strip()[:100]
    if not raw: return 200, render("", "", lang)
    mint = find_mint(raw)
    if not mint: return 200, render(raw, UI[lang]["bad"], lang)
    facts = limits.cached(mint)                         # cached facts, rendered in any language
    if facts is None:
        msg = limits.allow(ip)
        if msg: return 429, render(mint, UI[lang][msg], lang)
        try:
            facts = checker.facts(mint); limits.store(mint, facts)
        except Exception as e:
            log(f"check failed {mint[:8]}: {type(e).__name__}")
            return 200, render(mint, UI[lang]["fail"], lang)
    return 200, render(mint, render_card(facts, lang, disclaimer=False), lang)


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
            if u.path in _DOCS:
                page = doc_page(u.path)
                data = (page or "Not found").encode("utf-8")
                self.send_response(200 if page else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers(); self.wfile.write(data); return
            if u.path not in ("/", "/index.html"):
                self.send_response(404); self.end_headers(); return
            with lock:
                status, body = answer(u.query, _client_ip(self), checker, limits, log)
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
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
