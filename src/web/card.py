"""Token card as HTML blocks for the web page.

Same facts and the same sentences as the Telegram card (src/bot/telegram_bot.py), only laid out
in four blocks: creator, funding, curve, early buyers. No new claims are made here.
"""
import html
import re

from src.bot import telegram_bot as tb
from src.web.i18n import CARD_LANGS, T

_LEAD = re.compile(r"^\s*(?:(?:⚠️|⚠|👤|🔗|🎓|⚡|📈|🛒|📤|🔎)\s*)+")
_LABEL = re.compile(r"^(Creator|Создатель):\s*")


def _clean(line):
    """'⚠️ Creator: 14 other tokens…' -> ('14 other tokens…', warn=True). The block title carries the label."""
    warn = line.lstrip().startswith("⚠️")
    out = []
    for part in line.split("\n"):
        part = _LABEL.sub("", _LEAD.sub("", part)).strip()
        if part: out.append(part[0].upper() + part[1:])
    return out, warn


def blocks(f, lang="en"):
    """facts -> [(key, lines, warn, progress or None)] in display order; empty blocks are skipped."""
    cl = lang if lang in CARD_LANGS else "en"
    out = []
    if f.get("creator_kind"):
        lines, warn = _clean(tb.creator_line(f["creator_kind"], f["n_other"], f["g_other"], f["truncated"], cl,
                                             f.get("instant_other", 0)))
        out.append(("b_creator", lines, warn or f["creator_kind"] == "serial_fail", None))
    if f.get("chain") or f.get("cond_hidden") or f.get("funder_busy") or f.get("sib_creators"):
        lines, warn = _clean(tb.funding_line(f, cl))
        out.append(("b_funding", lines, warn, None))
    if f.get("grad_min") is not None:
        text = [tb.TEXT[cl]["graduated"].format(m=tb.ago(f["grad_min"], cl))]
        s = f.get("grad_secs")
        instant = s is not None and 0 <= s <= 60
        if instant: text.append(tb.TEXT[cl]["instant_same"] if s == 0 else tb.TEXT[cl]["instant"].format(s=s))
        lines = [l for t in text for l in _clean(t)[0]]
        out.append(("b_curve", lines, instant, 1.0))
    elif f.get("curve"):
        lines, _ = _clean(tb.TEXT[cl]["curve"].format(sol=f["curve"][0], p=f["curve"][1]))
        out.append(("b_curve", lines, False, float(f["curve"][1])))
    if f.get("n_buyers") or f.get("dev_sold", 0) > 0:
        full = tb.render_card({**{k: f[k] for k in ("mint", "age_min")}, "n_buyers": f.get("n_buyers", 0),
                               "snipers": f.get("snipers", 0), "dev_buy": f.get("dev_buy", 0),
                               "dev_sold": f.get("dev_sold", 0)}, cl, disclaimer=False).split("\n")[2:]
        lines = [l for t in full for l in _clean(t)[0]]
        out.append(("b_buyers", lines, f.get("dev_sold", 0) > 0, None))
    return out


def card_html(f, lang="en"):
    t, e = T[lang], html.escape
    cl = lang if lang in CARD_LANGS else "en"
    mint = f["mint"]
    head = (f'<div class="ch"><span class="cm">{e(mint[:6])}…{e(mint[-4:])}</span>'
            f'<span class="ca">{e(t["created_ago"].format(t=tb.ago(f["age_min"], cl)))}</span></div>')
    cells = []
    for key, lines, warn, prog in blocks(f, lang):
        bar = (f'<div class="bar" role="img" aria-label="{round(prog * 100)}%"><i style="width:{round(prog * 100)}%"></i></div>'
               if prog is not None else "")
        body = "".join(f"<p>{e(l)}</p>" for l in lines)
        mark = "⚠ " if warn else ""                      # not by colour alone
        cells.append(f'<div class="cb{" warn" if warn else ""}"><div class="ct">{mark}{e(t[key])}</div>{bar}{body}</div>')
    if not cells:                                        # never an empty frame
        cells.append(f'<div class="cb"><p>{e(t["few"])}</p></div>')
    foot = (f'<div class="cf"><a class="btn" href="https://solscan.io/token/{e(mint)}" rel="noopener">{e(t["solscan"])} ↗</a>'
            f'<span>{e(t["past"])} {e(t["nfa"])}.</span></div>')
    return f'<div class="card">{head}<div class="cg">{"".join(cells)}</div>{foot}</div>'
