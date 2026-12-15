"""SIGNAL check — web page (MVP, 2026-12-12). Same card as the Telegram bot, served by the stdlib HTTP server.
GET /            -> form
GET /?mint=ADDR  -> form + card
Limits: one check per IP every `per_ip_sec`, `daily_cap` checks a day in total, card cache per mint.
Error details go to the server log only."""
import json, os, re
import html, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse
from src.bot.telegram_bot import TEXT, find_mint, render_card

PAGE = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SIGNAL check</title><link rel="icon" href="/icon.png">
<meta name="description" content="Free pump.fun token check from public Solana data: creator history, funding chain, path to graduation, early buyers.">
<meta property="og:title" content="SIGNAL check — pump.fun token facts"><meta property="og:type" content="website">
<meta property="og:description" content="Creator history, funding chain, path to graduation and early buyers, from public Solana data. Not advice.">
<meta property="og:image" content="https://signalcheck.duckdns.org/icon.png"><meta name="twitter:card" content="summary">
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
.lang{{font:500 14px JB,monospace;color:var(--dim)!important;border:1px solid var(--bd);border-radius:8px;padding:6px 10px}}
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
@media (max-width:700px){{.links{{order:3;width:100%;overflow-x:auto;gap:18px;scrollbar-width:none;padding-bottom:2px}} .links a{{white-space:nowrap;flex:0 0 auto}} section{{padding:44px 0}} .me img{{width:200px;height:200px}}}}
</style></head><body>
<header><div class="wrap"><nav aria-label="Main">
<a class="brand" href="/?lang={lang}"><img src="/static/whale.png" alt="">SIGNAL</a>
<div class="links"><a href="#check">{n_check}</a><a href="#trust">{n_trust}</a><a href="#more">{n_more}</a><a href="#about">{n_about}</a></div>
<a class="lang" href="/?lang={other}{mint_q}" hreflang="{other}">{other_label}</a></nav></div></header>
<main class="wrap">
<section class="hero" id="check"><div class="k">&gt; {kicker}</div>
<h1>SIGNAL check<br><span class="glow">{h1}</span></h1>
<p class="lead">{sub}</p>
<form method="get" action="/"><label for="mint" style="position:absolute;left:-9999px">{ph}</label>
<input id="mint" name="mint" placeholder="{ph}" value="{mint}" autocomplete="off" spellcheck="false">
<input type="hidden" name="lang" value="{lang}"><button type="submit">{btn}</button></form>
<p class="small">{small}</p>{card}
{how}
</section>
<section id="trust"><div class="k">&gt; {t_k}</div><h2>Receipts, not vibes.</h2>
<div class="grid">{trust}</div>
<div class="now"><div>{now}</div><a href="https://github.com/antEx808/signal/blob/main/research/PREREG_flags_2026-12.md">{rules} ↗</a></div>
</section>
<section id="more"><div class="k">&gt; {m_k}</div><div class="grid" style="margin-top:20px">
<a class="box" href="https://t.me/signal_check_sol_bot"><h3>{bot}</h3><p>{bot_d}</p></a>
<div class="box"><h3>Called It<span class="tag">{soon}</span></h3><p>{ci_d}</p></div>
<a class="box" href="/api/check?mint="><h3>JSON API</h3><p style="font:500 14px JB,monospace">/api/check?mint=…</p></a>
</div></section>
<section id="about"><div class="me"><img src="/static/founder.jpg" alt="{alt}" loading="lazy" width="240" height="240">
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


UI = {"en": {"sub": "Paste a token address. SIGNAL reads public Solana data: who made it, what else they launched, where their SOL came from, how close it is to graduation, who bought first.",
              "ph": "Token address (…pump)", "btn": "Check", "bad": "That doesn't look like a Solana token address.",
              "fail": "Couldn't check this token right now. Please try again in a minute.",
              "wait": "Please wait a few seconds between checks.", "cap": "Daily check limit reached. Please try tomorrow."},
      "ru": {"sub": "Вставьте адрес токена. SIGNAL читает публичные данные Solana: кто его создал, что ещё запускал, откуда пришли его SOL, сколько осталось до выхода на биржу, кто купил первым.",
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


SITE = {"en": dict(n_check="Check", n_trust="How we test ourselves", n_more="Bot & API", n_about="About", other_label="RU",
    kicker="pump.fun token check", h1="Facts first. Then decide.", small="No wallet, no sign-in, no request logs. Not financial advice.",
    t_k="how we test ourselves", trust=[("01", "Rules first", "Every test is written down and published on GitHub before the data exists."),
    ("02", "Sealed before the outcome", "Flags are recorded before anyone knows how the token ends. No quiet edits later."),
    ("03", "Recompute it yourself", "Results, misses included, rebuild from open code with one command.")],
    now="<strong>Current test:</strong> two risk flags, Dec 15–29, 2026. Results after Dec 31, pass or fail.", rules="Read the rules",
    m_k="same check, other places", bot="Telegram bot", bot_d="@signal_check_sol_bot · in groups with /check, or inline in any chat.",
    soon="SOON", ci_d="Seal your price calls before the move. Wins and misses stay on the record.",
    a_k="who's behind this", alt="AntEx, founder of SIGNAL, cyberpunk portrait",
    a1="Solo founder. I build SIGNAL in public: open code, rules published before the data, results posted pass or fail.",
    a2="Every claim on this site comes with a receipt. Mine too.", nfa="Not financial advice"),
  "ru": dict(n_check="Проверка", n_trust="Как мы проверяем себя", n_more="Бот и API", n_about="Обо мне", other_label="EN",
    kicker="проверка токена pump.fun", h1="Сначала факты. Потом решение.", small="Без кошелька, без регистрации, без логов запросов. Не финансовый совет.",
    t_k="как мы проверяем себя", trust=[("01", "Сначала правила", "Каждый тест записан и опубликован на GitHub до того, как появились данные."),
    ("02", "Запечатано до исхода", "Флаги фиксируются до того, как известна судьба токена. Тихо поправить потом нельзя."),
    ("03", "Пересчитайте сами", "Результаты, включая промахи, пересобираются из открытого кода одной командой.")],
    now="<strong>Текущий тест:</strong> два флага риска, 15–29 декабря 2026. Результаты после 31 декабря, удачные или нет.", rules="Правила теста",
    m_k="та же проверка в других местах", bot="Telegram-бот", bot_d="@signal_check_sol_bot · в группах командой /check или inline в любом чате.",
    soon="СКОРО", ci_d="Зафиксируйте прогноз до движения цены. Попадания и промахи остаются в истории.",
    a_k="кто за этим стоит", alt="AntEx, основатель SIGNAL, портрет в стиле киберпанк",
    a1="Соло-основатель. Делаю SIGNAL публично: открытый код, правила до данных, результаты публикуются в любом случае.",
    a2="У каждого заявления на этом сайте есть чек. У моих тоже.", nfa="Не финансовый совет")}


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
    u, t = UI[lang], SITE[lang]
    e = html.escape
    card = f"<pre>{e(card_text)}</pre>" if card_text else ""
    other = "ru" if lang == "en" else "en"
    mint_q = ("&amp;mint=" + e(quote(mint_text, safe=""))) if mint_text else ""
    trust = "".join(f'<div class="box"><div class="num">{e(n)}</div><h3>{e(h)}</h3><p>{e(d)}</p></div>' for n, h, d in t["trust"])
    plain = {k: e(v) for k, v in t.items() if k not in ("trust", "now")}
    return PAGE.format(mint=e(mint_text or ""), card=card, how=how_html(lang), disclaimer=e(TEXT[lang]["disclaimer"]),
                       lang=lang, other=other, mint_q=mint_q, sub=e(u["sub"]), ph=e(u["ph"]), btn=e(u["btn"]),
                       trust=trust, now=t["now"], **plain)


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


_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
_STATIC_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}


def static_file(path):
    """/static/<name> -> (bytes, content type) or None. Only flat names from our own folder."""
    name = path[len("/static/"):]
    ext = os.path.splitext(name)[1]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,80}", name) or ext not in _STATIC_TYPES: return None
    try: return open(os.path.join(_STATIC_DIR, name), "rb").read(), _STATIC_TYPES[ext]
    except OSError: return None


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
