"""SIGNAL check — Telegram bot (MVP, 2026-12-12). Send a pump.fun token address, get a short card:
creator history (48 h), bonding-curve progress, early buyers. Information only, never advice.
Secrets only via env: TELEGRAM_BOT_TOKEN, SHYFT_API_KEY. Error texts are never sent to users (may hold URLs)."""
import os
import json, re, time
from collections import Counter
from urllib.request import Request, urlopen
from src.catalog.build_catalog import discover_graduations
from src.schemas import PoolSnapshot
from src.funding import funder_facts

MINT_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")
CREATE_ENDINGS = ("Instruction: Create", "Instruction: CreateV2")
TEXT = {
    "en": {
        "disclaimer": "Information, not advice. One warning (serial creator) passed our registered test, hidden funding did not. Graduated does not mean profitable.",
        "help": "Send a pump.fun token address — I'll show its creator's last 48 hours, its progress to graduation "
                "and its early buyers.\n\nPrivacy: signalcheck.duckdns.org/privacy · Terms: signalcheck.duckdns.org/terms",
        "not_found": "Couldn't find this token's creation. Is it a pump.fun token created in the last ~2 days?",
        "created": "Created {m} ago.",
        "new": "👤 Creator: no other tokens in the last 48 h (first launch).",
        "serial_fail": "⚠️ Creator: {pre}{n} other tokens in 48 h, none graduated.\n   In our test 0.53% of such "
                       "tokens graduated within 48 h, 2.88% of the rest (Dec 15–28, 2026, …pump addresses).",
        "proven": "👤 Creator: {pre}{n} other tokens in 48 h, {g} graduated.",
        "proven_instant": "   {i} of those {g} graduated within a minute of creation — looks like serial self-buyouts.",
        "other": "👤 Creator: {pre}{n} other tokens in 48 h, none graduated.",
        "graduated": "🎓 Already graduated ({m} ago).",
        "instant_same": "⚡ Graduated in the same second it was created — the whole curve was bought instantly "
                        "(creator or linked wallets). A regular buyer never had a chance.",
        "instant": "⚡ Graduated {s} s after creation — the whole curve was bought instantly "
                   "(creator or linked wallets). A regular buyer never had a chance.",
        "curve": "📈 ~{sol:.1f} SOL in the curve, {p:.0%} of the way to graduation.",
        "buyers": "🛒 First 10 min: {n} buyer{s}",
        "dev_buy": ", creator bought {x:.2f} SOL at launch",
        "snipers": ", {k} wallet{s} bought in the first second (snipers/bundle)",
        "sold": "📤 Creator already sold in the first 10 min ({x} SOL out).",
        "fund_busy": "🔗 Creator's wallet was funded from a high-volume wallet (exchange or service), so no link is drawn.",
        "fund_hidden0": "🔗 No SOL visibly came into the creator's wallet before launch: we could not see where its money came from.",
        "fund_sib": "🔗 The wallet that funded this creator also funded {c} other creator{cs}: {t} token{ts}, {g} graduated.",
        "fund_chain": "🔗 Creator's SOL came through {n} single-use wallet{ns} created {a} before launch{tail}",
        "tail_hidden": ", and no SOL visibly came into the first of them: we could not see the original source.",
        "tail_hub": "; the source also funded {c} other creator{cs}: {t} token{ts}, {g} graduated.",
        "tail_busy": "; the source is an exchange or service.",
    },
    "ru": {
        "disclaimer": "Это информация, а не совет. Один признак (серийный создатель) прошёл нашу проверку, скрытое финансирование не прошло. Выход на биржу не означает прибыль.",
        "help": "Пришлите адрес токена pump.fun — покажу историю его создателя за 48 часов, "
                "прогресс до выхода на биржу и ранних покупателей.\n\nКонфиденциальность: signalcheck.duckdns.org/privacy · Условия: signalcheck.duckdns.org/terms",
        "not_found": "Не нашёл создание этого токена. Это точно токен pump.fun, созданный за последние ~2 дня?",
        "created": "Создан {m} назад.",
        "new": "👤 Создатель: других токенов за 48 ч нет (первый запуск).",
        "serial_fail": "⚠️ Создатель: за 48 ч ещё {pre}{nt}, ни один не вышел на биржу.\n   В нашей проверке за 48 ч вышли "
                       "0,53% таких токенов и 2,88% остальных (15–28.12.2026, адреса …pump).",
        "proven": "👤 Создатель: за 48 ч ещё {pre}{nt}, на биржу вышли {g}.",
        "proven_instant": "   Из них {i} вышли на биржу в первую минуту — похоже на серийные выкупы собственных токенов.",
        "other": "👤 Создатель: за 48 ч ещё {pre}{nt}, на биржу не выходил ни один.",
        "graduated": "🎓 Уже вышел на биржу ({m} назад).",
        "instant_same": "⚡ Вышел на биржу в ту же секунду, что и создан — кривую выкупили сразу "
                        "(создатель или связанные кошельки). Обычный покупатель туда не успевал.",
        "instant": "⚡ Выход на биржу через {s} с после создания — кривую выкупили сразу "
                   "(создатель или связанные кошельки). Обычный покупатель туда не успевал.",
        "curve": "📈 В кривой ~{sol:.1f} SOL, путь до биржи пройден на {p:.0%}.",
        "buyers": "🛒 Первые 10 мин: {nb}",
        "dev_buy": ", создатель купил на старте {x:.2f} SOL",
        "snipers": ", {kb} в первую секунду (снайперы/бандл)",
        "sold": "📤 Создатель уже продал в первые 10 мин (получил {x} SOL).",
        "fund_busy": "🔗 Кошелёк создателя пополнен с биржи или сервиса (очень много получателей), связи не определяем.",
        "fund_hidden0": "🔗 До запуска на кошелёк создателя SOL видимым образом не поступал: откуда деньги, мы не увидели.",
        "fund_sib": "🔗 Кошелёк, пополнивший создателя, пополнил ещё {cc}: {tt}, на биржу вышли {g}.",
        "fund_chain": "🔗 SOL пришли к создателю через {nn}, созданных за {a} до запуска{tail}",
        "tail_hidden": ", а в первый из них SOL видимым образом не поступал: исходный источник мы не увидели.",
        "tail_hub": "; источник пополнил ещё {cc}: {tt}, на биржу вышли {g}.",
        "tail_busy": "; источник — биржа или сервис.",
    },
}
DISCLAIMER = TEXT["en"]["disclaimer"]
HELP = TEXT["en"]["help"] + "\n\n" + DISCLAIMER


def plural(n, one, few, many):
    n = abs(int(n)); m10, m100 = n % 10, n % 100
    w = one if m10 == 1 and m100 != 11 else few if 2 <= m10 <= 4 and not 12 <= m100 <= 14 else many
    return f"{n} {w}"


def find_mint(text):
    for m in MINT_RE.findall(text or ""):
        return m
    return None


PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"


def _is_create(tx):
    """pump.fun Create/CreateV2 only: other launchpads also log "Instruction: Create"."""
    logs = (tx.get("meta") or {}).get("logMessages") or []
    return (any(l.rstrip().endswith(CREATE_ENDINGS) for l in logs)
            and any(PUMP_PROGRAM in l for l in logs))


def _is_v2(tx):
    return any(l.rstrip().endswith("Instruction: CreateV2") for l in (tx.get("meta") or {}).get("logMessages") or [])


def curve_state(h, txs, mint, v2=True):
    """-> (sol_in_curve, progress 0..1) from the latest txs (newest first), or None."""
    seen = Counter(o for tx in txs for o in h._token_owners_delta(tx, mint))
    bal = {}
    for tx in txs:
        for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
            if isinstance(b, dict) and b.get("mint") == mint and b.get("owner"):
                bal.setdefault(b["owner"], float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0))
    signers = h._signers(txs)
    ok = [o for o, _ in seen.most_common() if bal.get(o, 0.0) <= h.CURVE_REAL_MAX * 1.001 and o not in signers]
    if not ok: return None
    real = bal[ok[0]]                                   # newest balance (txs are newest first)
    real0 = h.CURVE_REAL0_NEW if v2 else h.CURVE_REAL0_OLD
    off = h.CURVE_VIRTUAL0 - real0
    v = real + off
    sol = h.CURVE_K / v - 30.0
    real_end = 279.9e6 - off                            # both curves migrate at virtual 279.9M tokens
    prog = (real0 - real) / (real0 - real_end) if real0 > real_end else 0.0
    return max(0.0, sol), max(0.0, min(1.0, prog))


def classify_creator(n_other, g_other):
    if n_other == 0: return "new"
    if g_other >= 1: return "proven"
    if n_other >= 3: return "serial_fail"
    return "other"


def creator_line(kind, n_other, g_other, truncated, lang="en", instant=0):
    T = TEXT.get(lang, TEXT["en"])
    kw = dict(pre="≥" if truncated else "", n=n_other, g=g_other, i=instant,
              nt=plural(n_other, "токен", "токена", "токенов"))
    line = T[kind].format(**kw)
    if kind == "proven" and g_other >= 2 and instant >= max(2, g_other // 2):
        line += "\n" + T["proven_instant"].format(**kw)
    return line


def ago(minutes, lang="en"):
    """523 -> '8 h 43 min' / '8 ч 43 мин'; 2000 -> '1 d 9 h'."""
    m = int(minutes); u = ("д", "ч", "мин") if lang == "ru" else ("d", "h", "min")
    if m < 60: return f"{m} {u[2]}"
    if m < 1440: return f"{m // 60} {u[1]} {m % 60} {u[2]}" if m % 60 else f"{m // 60} {u[1]}"
    return f"{m // 1440} {u[0]} {m % 1440 // 60} {u[1]}" if m % 1440 // 60 else f"{m // 1440} {u[0]}"


def funding_line(f, lang="en"):
    """One card line for funding.funder_facts output; a plain fact without a warning mark: Flag B did not pass the
    registered test (flagged tokens graduated more often, 4.72% vs 3.13%), as promised in the pre-registration."""
    T = TEXT.get(lang, TEXT["en"])
    c, t, g = f.get("sib_creators", 0), f.get("sib_tokens", 0), f.get("sib_grad", 0)
    sib = dict(c=c, cs="" if c == 1 else "s", t=t, ts="" if t == 1 else "s", g=g,
               cc=plural(c, "создателя", "создателей", "создателей"), tt=plural(t, "токен", "токена", "токенов"))
    n, o = f.get("chain", 0), f.get("origin")
    if n:
        tail = (T["tail_hidden"] if o == "hidden" else T["tail_busy"] if o == "busy"
                else T["tail_hub"].format(**sib) if c else ".")
        return T["fund_chain"].format(n=n, ns="" if n == 1 else "s", a=ago(max(1, f.get("chain_age_min") or 0), lang),
                                      tail=tail, nn=plural(n, "одноразовый кошелёк", "одноразовых кошелька", "одноразовых кошельков"))
    if o == "hidden": return T["fund_hidden0"]
    if f.get("funder_busy"): return T["fund_busy"]
    return T["fund_sib"].format(**sib)


def render_card(f, lang="en", disclaimer=True):
    """facts dict (from Checker.facts) -> text in the chosen language."""
    T = TEXT.get(lang, TEXT["en"]); ru = lang == "ru"
    if f.get("not_found"): return T["not_found"]
    lines = [f"🔎 {f['mint'][:6]}…{f['mint'][-4:]}", T["created"].format(m=ago(f["age_min"], lang))]
    if f.get("creator_kind"):
        lines.append(creator_line(f["creator_kind"], f["n_other"], f["g_other"], f["truncated"], lang, f.get("instant_other", 0)))
    if f.get("chain") or f.get("cond_hidden") or f.get("funder_busy") or f.get("sib_creators"):
        lines.append(funding_line(f, lang))
    if f.get("grad_min") is not None:
        lines.append(T["graduated"].format(m=ago(f["grad_min"], lang)))
        s = f.get("grad_secs")
        if s is not None and 0 <= s <= 60:
            lines.append(T["instant_same"] if s == 0 else T["instant"].format(s=s))
    elif f.get("curve"):
        lines.append(T["curve"].format(sol=f["curve"][0], p=f["curve"][1]))
    if f.get("n_buyers"):
        n, k = f["n_buyers"], f["snipers"]
        line = T["buyers"].format(n=n, s="" if n == 1 else "s", nb=plural(n, "покупатель", "покупателя", "покупателей"))
        if f["dev_buy"] > 0: line += T["dev_buy"].format(x=f["dev_buy"])
        if k: line += T["snipers"].format(k=k, s="" if k == 1 else "s",
                                          kb=plural(k, "кошелёк купил", "кошелька купили", "кошельков купили"))
        lines.append(line + ".")
    if f.get("dev_sold", 0) > 0:
        x = f["dev_sold"]; lines.append(T["sold"].format(x="<0.01" if x < 0.01 else f"~{x:.2f}"))
    if disclaimer: lines += ["", T["disclaimer"]]
    return "\n".join(lines)


class Checker:
    def __init__(self, helius, cfg, clock=time.time, log=print, disclaimer=True, index=None):
        self.h, self.cfg, self.clock, self.log, self.disclaimer = helius, cfg, clock, log, disclaimer
        self.index = index                              # funding.CreatorIndex over our archive, optional
        self.grads, self.grads_until = {}, None

    def refresh_grads(self):
        now = int(self.clock())
        since = self.grads_until if self.grads_until else now - 48 * 3600
        self.grads.update(discover_graduations(self.h, since, now))
        self.grads_until = now
        cut = now - 50 * 3600
        self.grads = {m: t for m, t in self.grads.items() if t >= cut}
        if self.index is not None: self.index.refresh()

    def facts(self, mint):
        now = int(self.clock())
        first = list(self.h._gtfa_pages(mint, None, None, "asc", 10))
        ctx = next((tx for tx in first if _is_create(tx)), None)
        if ctx is None: return {"mint": mint, "not_found": True}
        created, creator, v2 = int(ctx.get("blockTime") or 0), self.h.creator_of([ctx]), _is_v2(ctx)
        f = {"mint": mint, "age_min": max(0, now - created) // 60}
        if creator:                                     # creator history (48 h)
            cap = 1000
            ctxs = list(self.h._gtfa_pages(creator, now - 48 * 3600, now, "desc", cap))
            made = {}
            for tx in ctxs:
                if _is_create(tx) and self.h.creator_of([tx]) == creator:
                    for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
                        m = b.get("mint") if isinstance(b, dict) else None
                        if isinstance(m, str) and m.endswith("pump"): made[m] = int(tx.get("blockTime") or 0)
            made.pop(mint, None)
            g = [m for m in made if m in self.grads]
            f.update(creator_kind=classify_creator(len(made), len(g)), n_other=len(made), g_other=len(g),
                     truncated=len(ctxs) >= cap, instant_other=sum(1 for m in g if 0 <= self.grads[m] - made[m] <= 60))
        if creator and self.index is not None and f.get("n_other", 0) <= 2:   # funding chain: fresh, near-new creators only
            try:
                ff = funder_facts(self.h, self.index, creator, now, created)
                if ff: f.update(ff)
            except Exception as e:
                self.log(f"funder check failed: {type(e).__name__}")
        if mint in self.grads:                          # curve progress
            f.update(grad_min=max(0, now - self.grads[mint]) // 60, grad_secs=self.grads[mint] - created)
        else:
            st = curve_state(self.h, list(self.h._gtfa_pages(mint, None, None, "desc", 20)), mint, v2)
            if st and 0 <= st[0] <= 120 and 0 <= st[1] <= 1:   # a real pump.fun curve graduates near 85 SOL
                f["curve"] = [round(st[0], 2), st[1]]
        pool = PoolSnapshot(mint, mint, created, False, False, 0.0, 0.0, 0.0, 0.0, 0.0)
        trades = self.h.get_pool_early_trades(pool, 100, 600)
        buys = [t for t in trades if t.side == "buy" and t.token_delta > 0]
        f.update(n_buyers=len({t.wallet for t in buys}),
                 dev_buy=sum(-t.sol_delta for t in buys if t.wallet == creator and t.ts <= created + 1),
                 snipers=len({t.wallet for t in buys if t.ts <= created + 1 and t.wallet != creator}),
                 dev_sold=sum(t.sol_delta for t in trades if creator and t.wallet == creator and t.side == "sell" and t.sol_delta > 0))
        return f

    def check(self, mint, lang="en"):
        return render_card(self.facts(mint), lang, self.disclaimer)


class TelegramBot:
    def __init__(self, token, checker, http=None, clock=time.time, log=print, per_chat_sec=10):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.checker, self.clock, self.log, self.per_chat_sec = checker, clock, log, per_chat_sec
        self.http = http or self._http
        self.offset, self.last_by_chat = None, {}

    @staticmethod
    def _http(url, payload, timeout=60):
        req = Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())

    def send(self, chat_id, text, reply_to=None):
        p = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if reply_to: p["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        self.http(self.base + "sendMessage", p)

    def _card(self, mint, lang):
        """Card text with a 60 s cache (inline queries repeat while the user types)."""
        if not hasattr(self, "cache"): self.cache = {}
        hit = self.cache.get((mint, lang)); now = self.clock()
        if hit and now - hit[0] < 60: return hit[1]
        card = self.checker.check(mint, lang); self.cache[(mint, lang)] = (now, card)
        if len(self.cache) > 1000: self.cache.clear()
        return card

    def handle_inline(self, iq):
        qid, q = iq.get("id"), iq.get("query") or ""
        lang = "ru" if str((iq.get("from") or {}).get("language_code") or "").startswith("ru") else "en"
        mint = find_mint(q); results = []
        if mint:
            user = (iq.get("from") or {}).get("id"); now = self.clock()
            cached = getattr(self, "cache", {}).get((mint, lang))
            if cached or now - self.last_by_chat.get(("inline", user), 0) >= 3:
                self.last_by_chat[("inline", user)] = now
                try:
                    card = self._card(mint, lang)
                    lines = card.split("\n")
                    results = [{"type": "article", "id": mint[:60], "title": "SIGNAL check · " + mint[:6] + "…pump",
                                "description": " ".join(lines[1:3])[:200],
                                "thumbnail_url": os.environ.get("SIGNAL_PUBLIC_URL", "https://signalcheck.duckdns.org") + "/icon.png",
                                "input_message_content": {"message_text": card, "link_preview_options": {"is_disabled": True}}}]
                except Exception as e:
                    self.log(f"inline check failed {mint[:8]}: {type(e).__name__}")
        self.http(self.base + "answerInlineQuery", {"inline_query_id": qid, "results": results, "cache_time": 60})

    def _forget(self, now):
        """Privacy: chat/user ids are kept only for the rate-limit window (10 s)."""
        for k in [k for k, t in self.last_by_chat.items() if now - t >= max(self.per_chat_sec, 10)]: del self.last_by_chat[k]

    def handle(self, upd):
        self._forget(self.clock())
        if upd.get("inline_query"):
            self.handle_inline(upd["inline_query"]); return
        msg = upd.get("message") or {}
        if msg.get("via_bot"): return                   # our own inline cards sent into a chat — nothing to answer
        chat = (msg.get("chat") or {}).get("id")
        text = msg.get("text") or ""
        if chat is None: return
        lang = "ru" if str((msg.get("from") or {}).get("language_code") or "").startswith("ru") else "en"
        T = TEXT[lang]; help_text = T["help"] + "\n\n" + T["disclaimer"]
        group = (msg.get("chat") or {}).get("type") in ("group", "supergroup")
        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        reply_to = msg.get("message_id") if group else None
        if cmd in ("/start", "/help"):
            self.send(chat, help_text, reply_to); return
        mint = find_mint(text)
        if not mint:
            if group and cmd != "/check": return                # in groups stay silent unless asked
            self.send(chat, ("Не вижу адреса токена. " if lang == "ru" else "No token address found. ")
                      + ("/check <адрес>" if lang == "ru" else "/check <address>") if group else
                      ("Не вижу адреса токена. " if lang == "ru" else "No token address found. ") + help_text, reply_to); return
        now = self.clock()
        if now - self.last_by_chat.get(chat, 0) < self.per_chat_sec:
            self.send(chat, "Подождите несколько секунд между проверками." if lang == "ru" else "Please wait a few seconds between checks.", reply_to); return
        self.last_by_chat[chat] = now
        try:
            self.send(chat, self._card(mint, lang), reply_to)
        except Exception as e:                      # details only to the server log, never to the user
            self.log(f"check failed {mint[:8]}: {type(e).__name__}")
            self.send(chat, "Не получилось проверить токен сейчас. Попробуйте через минуту." if lang == "ru" else "Couldn't check this token right now. Please try again in a minute.", reply_to)

    def poll_once(self, timeout=50):
        p = {"timeout": timeout, "allowed_updates": ["message", "inline_query"]}
        if self.offset is not None: p["offset"] = self.offset
        res = self.http(self.base + "getUpdates", p, timeout + 10)
        for upd in res.get("result") or []:
            self.offset = upd["update_id"] + 1
            self.handle(upd)

    def run_forever(self, sleep=time.sleep, grads_every=600):
        last = 0
        while True:
            try:
                if self.clock() - last > grads_every:
                    self.checker.refresh_grads(); last = self.clock()
                self.poll_once()
            except Exception as e:
                self.log(f"loop error: {type(e).__name__}")
                sleep(5)
