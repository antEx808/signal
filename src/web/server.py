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

STYLE = """@font-face{font-family:SG;src:url(/sg.woff2) format("woff2");font-weight:700;font-display:swap}
@font-face{font-family:JM;src:url(/jbm.woff2) format("woff2");font-display:swap}
:root{color-scheme:dark;--bg:#04091a;--panel:rgba(8,18,42,.82);--fg:#f3f4f6;--mut:#aebcd3;--acc:#38bdf8;--bd:rgba(56,189,248,.26);--ck:rgba(165,243,252,.8)}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:74px}body{margin:0;min-height:100vh;color:var(--fg);background:var(--bg);font:15.5px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
body::before{content:"";position:fixed;inset:0;z-index:-1;background:linear-gradient(180deg,rgba(4,9,26,.35),rgba(4,9,26,.8)),url(/bg.jpg) center/cover}a{color:#7dd3fc}
.top{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:10px;height:58px;padding:0 18px;background:rgba(4,9,26,.9);border-bottom:1px solid var(--bd)}
.logo{display:flex;align-items:center;gap:7px;color:#fff;text-decoration:none;font:700 21px/1 SG,system-ui,sans-serif}.logo img{width:31px;height:37px}.logo i{font-style:normal;color:var(--acc)}.top small{margin-left:auto;font:500 12px JM,ui-monospace,monospace;color:#9bdcf9}
.shell{display:flex}.side{position:sticky;top:58px;width:218px;height:calc(100vh - 58px);flex-shrink:0;padding:16px 12px;border-right:1px solid var(--bd);background:rgba(4,9,26,.72);display:flex;flex-direction:column;gap:5px}
.side a{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:10px;border:1px solid transparent;color:var(--mut);text-decoration:none;font-weight:500}.side a:hover{color:#fff;background:rgba(56,189,248,.1)}
.side a.on{color:#fff;font-weight:600;border-color:rgba(56,189,248,.6);background:linear-gradient(90deg,rgba(56,189,248,.32),rgba(37,99,235,.14));box-shadow:0 0 18px rgba(56,189,248,.22)}.side svg{width:17px;height:17px;flex-shrink:0}.side .sp{flex:1}
.fact{font-size:12.5px;line-height:1.45;color:var(--mut);padding:12px;border:1px solid var(--bd);border-radius:12px;background:rgba(56,189,248,.07)}.fact b{display:block;color:#fff}
main{flex:1;min-width:0;max-width:980px;padding:26px 24px 50px;overflow-wrap:anywhere}
h1{font:700 40px/1.08 SG,system-ui,sans-serif;margin:0 0 10px;letter-spacing:-.01em}h1 i{font-style:normal;color:var(--acc);text-shadow:0 0 26px rgba(56,189,248,.6)}h2{font:700 20px/1.25 SG,system-ui,sans-serif;margin:0 0 6px}
.k{font:500 12px JM,ui-monospace,monospace;letter-spacing:.09em;color:#7dd3fc;margin:0 0 12px;text-transform:uppercase}p.sub{color:#d3e2f6;margin:0;font-size:17px}.note{color:var(--mut);font-size:13.5px;margin-top:20px}
.hero{display:flex;align-items:center;gap:28px}.hero>div{flex:1;min-width:0}.hero img{width:150px;height:auto;filter:drop-shadow(0 0 26px rgba(56,189,248,.5))}
.box,pre,details{position:relative;background-color:var(--panel);border:1px solid var(--bd);border-radius:14px;background-repeat:no-repeat;background-image:linear-gradient(var(--ck),var(--ck)),linear-gradient(var(--ck),var(--ck)),linear-gradient(var(--ck),var(--ck)),linear-gradient(var(--ck),var(--ck));background-size:16px 1.5px;background-position:8px 0,calc(100% - 8px) 0,8px 100%,calc(100% - 8px) 100%}
.box{padding:20px;margin-top:16px}form{display:flex;gap:10px;margin-top:18px}input{flex:1;min-width:0;height:52px;padding:0 16px;border-radius:11px;border:1px solid var(--bd);background:rgba(3,7,22,.9);color:var(--fg);font:500 15px JM,ui-monospace,monospace}
input:focus{outline:2px solid var(--acc);outline-offset:1px}button{height:52px;padding:0 28px;border:0;border-radius:11px;background:linear-gradient(135deg,#38bdf8,#2563eb);color:#fff;font-weight:700;font-size:16px;cursor:pointer;box-shadow:0 0 24px rgba(56,189,248,.4)}
pre{white-space:pre-wrap;word-break:break-word;padding:18px;margin:16px 0 0;font:15.5px/1.6 system-ui,sans-serif;border-color:rgba(56,189,248,.6)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:14px 0}.two div{padding:15px 17px;border-radius:12px;border:1px solid rgba(56,189,248,.5);background:rgba(3,7,22,.72);font-size:14px;color:#d3e2f6}
.two b{display:block;font:700 36px/1.1 SG,system-ui,sans-serif;color:#67e8f9;margin-bottom:5px}.two .y{border-color:rgba(251,191,36,.5)}.two .y b{color:#fcd34d}.box p{margin:8px 0}
details{margin-top:16px;padding:15px 18px}summary{cursor:pointer;font-weight:600}details ul{padding-left:18px;margin:10px 0 0}li{margin:7px 0}
.four{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:16px}.four .box{margin:0;padding:15px 16px;font-size:14px;line-height:1.45;color:#d3e2f6}.four b{display:block;color:#fff;font:700 16px/1.3 SG,system-ui,sans-serif;margin-bottom:5px}.more{display:block;margin-top:16px;padding:14px 18px;border:1px solid var(--bd);border-radius:12px;background:var(--panel);text-decoration:none;font-weight:600}.sec h1{font-size:32px;margin-bottom:12px}.sec .box ul{margin:0;padding-left:18px}
.doc h1{font-size:30px}.doc h2{margin-top:30px}blockquote{margin:16px 0;padding:12px 16px;border:1px solid var(--bd);border-left:4px solid var(--acc);border-radius:12px;background:var(--panel)}
@media (max-width:820px){.four{grid-template-columns:1fr 1fr}.shell{display:block}.side{position:static;width:auto;height:auto;flex-direction:row;overflow-x:auto;padding:8px 12px;border-right:0;border-bottom:1px solid var(--bd);scrollbar-width:none}.side a{white-space:nowrap;padding:7px 11px;font-size:14px}.side svg,.side .sp,.fact{display:none}main{padding:22px 16px 46px}}
@media (max-width:560px){h1{font-size:33px}form{flex-direction:column}input{flex:none;width:100%}button{width:100%}.two b{font-size:28px}.hero{gap:14px}.hero img{width:84px}.top small{display:none}}"""

_I = lambda d: f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{d}</svg>'
MENU = {"en": ("Check a token", "The test", "How it works", "Telegram bot", "Open source", "Privacy", "Terms", "Facts only", "Public Solana data. Not advice and not a signal to buy."),
        "ru": ("Проверить токен", "Тест", "Как это работает", "Бот в Telegram", "Открытый код", "Privacy", "Terms", "Только факты", "Публичные данные Solana. Не совет и не сигнал к покупке.")}


def menu_html(lang="en", on="check"):
    m = [html.escape(x) for x in MENU[lang]]; q = "?lang=ru" if lang == "ru" else ""; home = "/" + q
    row = lambda key, href, icon, text: f'<a href="{href}"{" class=on" if key == on else ""}>{_I(icon)}{text}</a>'
    return ('<nav class="side" aria-label="Sections">' + row("check", home, '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>', m[0])
            + row("test", "/test" + q, '<path d="M4 19V5M4 19h16M8 15v-4M13 15V7M18 15v-2"/>', m[1]) + row("how", "/how" + q, '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>', m[2])
            + row("bot", "https://t.me/signal_check_sol_bot", '<path d="M21 4 3 11l6 2 2 6 3-4 5 4z"/>', m[3]) + row("src", "https://github.com/antEx808/signal", '<path d="m8 7-5 5 5 5M16 7l5 5-5 5"/>', m[4])
            + row("/privacy", "/privacy", '<path d="M12 3 5 6v6c0 4 3 7 7 9 4-2 7-5 7-9V6z"/>', m[5]) + row("/terms", "/terms", '<path d="M6 3h9l4 4v14H6zM9 12h7M9 16h7"/>', m[6])
            + f'<span class="sp"></span><div class="fact"><b>{m[7]}</b>{m[8]}</div></nav>')


TOP = '<header class="top"><a class="logo" href="/"><img src="/emblem.webp" alt="">SIGNAL <i>check</i></a><small>by Zone808</small></header>'

PAGE = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SIGNAL check</title><link rel="icon" href="/icon.png">
<meta name="description" content="Free pump.fun token check from public Solana data: creator history, funding chain, path to graduation, early buyers.">
<meta property="og:title" content="SIGNAL check — pump.fun token facts"><meta property="og:type" content="website">
<meta property="og:description" content="Creator history, funding chain, path to graduation and early buyers, from public Solana data. Not advice.">
<meta property="og:image" content="https://scan.zone808.app/og.jpg"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#04091a"><style>{style}</style></head><body>{top}<div class="shell">{menu}<main{cls}>
{main}
<p class="note">{disclaimer}</p>
<p class="note"><a href="/privacy">Privacy</a> · <a href="/terms">Terms</a> · <a href="https://github.com/antEx808/signal">Open source</a> · <a href="https://t.me/signal_check_sol_bot">Telegram bot</a> · <a href="https://x.com/KenigWhales">X</a></p></main></div></body></html>"""

HOME = """<div class="hero"><div><p class="k">pump.fun · Solana</p><h1>SIGNAL <i>check</i></h1><p class="sub">{sub}</p></div><img src="/emblem.webp" alt="" width="150" height="182"></div>
<form method="get" action="/"><input name="mint" placeholder="{ph}" aria-label="{ph}" value="{mint}" autocomplete="off" spellcheck="false">
<input type="hidden" name="lang" value="{lang}"><button type="submit">{btn}</button></form>{card}
{four}
<a class="more" href="/test{q}">{more} →</a>"""

# the registered test, 15-28 December 2026; the numbers are in research/RESULTS_flags_2026-12.md and are not computed here
REPORT = "https://github.com/antEx808/signal/blob/main/research/RESULTS_flags_2026-12.md"
TEST = {"en": ("We tested our own warnings", "of launches by serial creators left the pump.fun curve within 48 hours", "of all the other launches",
               "520,695 launches, 15–28 December 2026, addresses ending in “pump”. The rules were published before the test. Serial creator: 3 or more other launches by the same wallet in the 48 hours before, none of which had left the curve. It was wrong for 15.8% of the tokens that did leave.",
               "Read the results"),
        "ru": ("Мы проверили собственные предупреждения", "запусков серийных создателей вышли с кривой pump.fun за 48 часов", "всех остальных запусков",
               "520 695 запусков, 15–28 декабря 2026, адреса на «pump». Правила опубликованы до теста. Серийный создатель: 3 и больше других запусков того же кошелька за 48 часов до этого, и ни один не вышел с кривой. Признак ошибся для 15.8% токенов, которые вышли.",
               "Читать итоги")}


TEST2 = {"en": ("Serial creator", "Passed", "Hidden funding", "Failed", "of new-wallet launches with this fact left the curve within 48 hours", "of new-wallet launches without it",
                "28,216 sampled launches by wallets with at most 2 other launches in the 48 hours before. The warning pointed the wrong way, so it lost that role: the card now shows it as a plain fact."),
         "ru": ("Серийный создатель", "Прошло", "Скрытое финансирование", "Не прошло", "запусков с новых кошельков с этим фактом вышли с кривой за 48 часов", "запусков с новых кошельков без него",
                "28 216 запусков в выборке, кошельки с не более чем 2 другими запусками за 48 часов до этого. Предупреждение показывало не в ту сторону, поэтому перестало быть предупреждением: в карточке это просто факт.")}


def test_html(lang="en"):
    h, a, b, t, r = (html.escape(x) for x in TEST[lang]); s1, ok, s2, no, a2, b2, t2 = (html.escape(x) for x in TEST2[lang])
    return (f'<p class="k">15–28.12.2026</p><h1>{h}</h1><section class="box"><h2>{s1}: {ok}</h2><div class="two"><div class="y"><b>0.53%</b>{a}</div><div><b>2.88%</b>{b}</div></div><p class="note">{t}</p></section>'
            f'<section class="box"><h2>{s2}: {no}</h2><div class="two"><div class="y"><b>4.72%</b>{a2}</div><div><b>3.13%</b>{b2}</div></div><p class="note">{t2}</p></section><a class="more" href="{REPORT}">{r} →</a>')


FOUR = {"en": (("Creator", "Other tokens of the same wallet in the last 48 hours"), ("Graduation", "Whether the token has left the pump.fun curve"), ("Curve", "SOL in the curve and how close it is to graduation"), ("Early buyers", "The first 10 minutes, the very first second, the creator's own buy")),
        "ru": (("Создатель", "Другие токены того же кошелька за 48 часов"), ("Выход на биржу", "Вышел ли токен с кривой pump.fun"), ("Кривая", "Сколько SOL в кривой и сколько осталось до выхода"), ("Ранние покупатели", "Первые 10 минут, первая секунда, покупка самого создателя"))}


def four_html(lang="en"):
    return '<div class="four">' + "".join(f'<div class="box"><b>{html.escape(a)}</b>{html.escape(b)}</div>' for a, b in FOUR[lang]) + "</div>"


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
    "👤 Creator: how many other tokens the same wallet launched in the last 48 hours, and how many of them graduated.",
    "🎓 / ⚡ Graduation: whether the token already filled its bonding curve and moved to a DEX. ⚡ means the whole curve was bought within seconds of creation.",
    "📈 Curve: how much SOL is in the bonding curve and how close the token is to graduation.",
    "🛒 Early buyers: buyers in the first 10 minutes, the creator's own buy at launch, and wallets that bought in the very first second (snipers or bundles). 📤 shows that the creator already sold.",
    "Scope: tokens created in the last ~2 days. Data comes from a public Solana RPC and can lag by a minute.",
    "Also in Telegram: @signal_check_sol_bot (works in groups with /check and inline: type @signal_check_sol_bot and an address in any chat). JSON API: /api/check?mint=<address>.",
    "What it doesn't do: no buy or sell advice, no price predictions, no trading. Cards show facts about the past, not forecasts. No account and no request logs."]),
       "ru": ("Как это работает", [
    "Вставьте адрес токена pump.fun. SIGNAL читает публичные транзакции Solana по токену и его создателю. Без подключения кошелька и регистрации.",
    "👤 Создатель: сколько ещё токенов этот кошелёк выпустил за последние 48 часов и сколько из них вышли на биржу.",
    "🎓 / ⚡ Выход на биржу: заполнена ли уже кривая и переехал ли токен на DEX. ⚡ — вся кривая выкуплена за секунды после создания.",
    "📈 Кривая: сколько SOL в кривой и сколько осталось до выхода на биржу.",
    "🛒 Ранние покупатели: покупатели за первые 10 минут, покупка создателя при запуске и кошельки, купившие в первую же секунду (снайперы или бандлы). 📤 — создатель уже продал.",
    "Охват: токены, созданные за последние ~2 дня. Данные из публичного RPC Solana, задержка до минуты.",
    "Также в Telegram: @signal_check_sol_bot (в группах — командой /check, в любом чате — inline: наберите @signal_check_sol_bot и адрес). JSON API: /api/check?mint=<адрес>.",
    "Чего здесь нет: советов купить или продать, прогнозов цены, торговли. Карточка — факты о прошлом, не прогноз. Без аккаунтов и без логов запросов."])}


def how_html(lang="en"):
    title, items = HOW[lang]
    lis = "".join(f"<li>{html.escape(x)}</li>" for x in items)
    return f'<h1>{html.escape(title)}</h1><section class="box"><ul>{lis}</ul></section>'


DOC_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · SIGNAL check</title><link rel="icon" href="/icon.png">
<style>{style}</style></head><body>{top}<div class="shell">{menu}<main class="doc">
{body}</main></div></body></html>"""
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
    return DOC_PAGE.format(style=STYLE, top=TOP, menu=menu_html("en", path), title=html.escape(title), body=md_to_html(md))


def page(main, lang, on, cls=""):
    return PAGE.format(style=STYLE, top=TOP, menu=menu_html(lang, on), main=main, cls=cls, disclaimer=html.escape(TEXT[lang]["disclaimer"]), lang=lang)


def render(mint_text, card_text, lang="en"):
    u = UI[lang]
    card = f"<pre>{html.escape(card_text)}</pre>" if card_text else ""
    return page(HOME.format(mint=html.escape(mint_text or ""), card=card, four=four_html(lang), more=html.escape(TEST[lang][0]), q="?lang=ru" if lang == "ru" else "",
                            lang=lang, sub=html.escape(u["sub"]), ph=html.escape(u["ph"]), btn=html.escape(u["btn"])), lang, "check")


SECTIONS = {"/test": ("test", test_html), "/how": ("how", how_html)}


def section_page(path, query=""):
    lang = "ru" if (parse_qs(query).get("lang") or ["en"])[0] == "ru" else "en"
    on, body = SECTIONS[path]
    return page(body(lang), lang, on, ' class="sec"')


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


def _asset(name):
    try:
        with open(os.path.join(os.path.dirname(__file__), name), "rb") as f: return f.read()
    except OSError:
        return b""


ICON = _asset("icon.png")
STATIC = {"/icon.png": (ICON, "image/png"), "/favicon.ico": (ICON, "image/png"), "/emblem.webp": (_asset("emblem.webp"), "image/webp"), "/bg.jpg": (_asset("bg.jpg"), "image/jpeg"), "/og.jpg": (_asset("og.jpg"), "image/jpeg"),
          "/sg.woff2": (_asset("sg.woff2"), "font/woff2"), "/jbm.woff2": (_asset("jbm.woff2"), "font/woff2")}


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
            if u.path in STATIC:
                data, ctype = STATIC[u.path]
                self.send_response(200 if data else 404)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers(); self.wfile.write(data); return
            if u.path in _DOCS or u.path in SECTIONS:
                page = doc_page(u.path) if u.path in _DOCS else section_page(u.path, u.query)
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
