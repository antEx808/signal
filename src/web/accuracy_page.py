"""Static HTML for the accuracy page, rendered from the output of src.study.accuracy.compute.

Every value is HTML-escaped. No scripts, no external assets. `demo=True` stamps every
screen with a DEMO banner so synthetic numbers can never be mistaken for real ones.
"""
from html import escape as _e
import time

POP = {"full": "all launches", "sample": "hourly hash sample", "served": "cards served to users"}
FLAG = {"A": "Flag A: serial launcher, no graduates", "B": "Flag B: hidden or chained funding"}


def _pct(x, d=1):
    return "–" if x is None else f"{x * 100:.{d}f}%"


def _ci(v, pct=True):
    if not v: return ""
    return f" [{_pct(v[0])}–{_pct(v[1])}]" if pct else f" [{v[0]:.3f}–{v[1]:.3f}]"


def _utc(t):
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t))


def _card(e, primary=True):
    m, f = e["main"], e["funnel"]
    n, fa, fg, ua, ug = m["n"], m["flagged"], m["flagged_graduated"], m["unflagged"], m["unflagged_graduated"]
    pf = fg / fa if fa else None
    pu = ug / ua if ua else None
    if m.get("rr") is not None:
        head = (f"Flagged launches graduated <b>{_pct(pf)}</b> of the time, unflagged <b>{_pct(pu)}</b>. "
                f"Relative risk <b>{m['rr']:.3f}</b>{_ci(m.get('rr_ci'), False)} (95% CI, bootstrap by creator).")
    else:
        head = (f"<b>{_e(m.get('rr_note', 'not enough data'))}</b> for a relative risk. "
                f"Exact 95% CIs: flagged {_pct(pf)}{_ci(m.get('p_grad_flagged_exact_ci'))}, "
                f"unflagged {_pct(pu)}{_ci(m.get('p_grad_unflagged_exact_ci'))}.")
    wg = m["graduates_wrongly_flagged"]
    rows_funnel = "".join(f"<tr><td>{_e(k.replace('_', ' '))}</td><td>{v:,}</td></tr>" for k, v in f.items())
    sens = e["sensitivity"]
    def srow(name, s):
        rr = "–" if s.get("rr") is None else f"{s['rr']:.3f}"
        return f"<tr><td>{name}</td><td>{s['n']:,}</td><td>{_pct(s.get('coverage'))}</td><td>{rr}</td></tr>"
    sens_rows = (srow("main", {"n": n, "coverage": m.get("coverage"), "rr": m.get("rr")})
                 + srow("failed checks, worst case", sens["failed_check_worst"])
                 + srow("failed checks, best case", sens["failed_check_best"])
                 + srow("timely receipts only", sens["timely_receipts_only"]))
    miss = e.get("misses") or []
    miss_items = "".join(
        f'<li><a href="https://solscan.io/token/{_e(x["mint"])}" rel="nofollow noopener">{_e(x["mint"][:6])}…{_e(x["mint"][-6:])}</a>'
        f' launched {_e(_utc(x["T"]))}, graduated {_e(_utc(x["graduated_at"]))}</li>' for x in miss[:20])
    more = f"<p class=muted>+{len(miss) - 20} more in accuracy.json</p>" if len(miss) > 20 else ""
    return f"""
<section class="card{'' if primary else ' explore'}">
  <h3>{_e(FLAG.get(e['flag'], e['flag']))} <span class=tag>{_e(POP.get(e['population'], e['population']))} · {e['hours']} h</span></h3>
  <p class=lead>{head}</p>
  <div class=grid>
    <div><div class=k>Coverage</div><div class=v>{_pct(m.get('coverage'))}</div><div class=muted>{_ci(m.get('coverage_ci'))} of launches flagged</div></div>
    <div><div class=k>Graduates wrongly flagged</div><div class=v>{wg[0]:,} of {wg[1]:,}</div><div class=muted>{_ci(m.get('graduates_wrongly_flagged_ci'))} lower is better</div></div>
  </div>
  <table class=t2><tr><th></th><th>graduated</th><th>did not</th><th>total</th></tr>
    <tr><th>flagged</th><td>{fg:,}</td><td>{fa - fg:,}</td><td>{fa:,}</td></tr>
    <tr><th>not flagged</th><td>{ug:,}</td><td>{ua - ug:,}</td><td>{ua:,}</td></tr></table>
  <details><summary>Funnel: nothing is dropped silently</summary><table>{rows_funnel}</table></details>
  <details><summary>Sensitivity</summary><table><tr><th>view</th><th>n</th><th>coverage</th><th>RR</th></tr>{sens_rows}</table></details>
  <details><summary>Misses ({len(miss)}): flagged launches that graduated</summary><ul>{miss_items or '<li>none</li>'}</ul>{more}</details>
</section>"""


REPO = "https://github.com/antEx808/signal"


def render(res, demo=False, corrections=None):
    pick = lambda lst, w: [e for e in lst if e["window"] == w]
    conf30, conf_all = pick(res["confirmatory"], "30d"), pick(res["confirmatory"], "all")
    same = all(a["funnel"] == b["funnel"] for a, b in zip(conf30, conf_all))
    windows = "".join(
        f"<tr><td>{_e(FLAG.get(e['flag'], e['flag']))}</td><td>{e['window']}</td><td>{e['main']['n']:,}</td>"
        f"<td>{'–' if e['main'].get('rr') is None else format(e['main']['rr'], '.3f')}{_ci(e['main'].get('rr_ci'), False)}</td></tr>"
        for e in res["confirmatory"])
    mf = res["manifest"]
    anchors = "".join(f"<tr><td>{_e(k)}</td><td><code>{_e(str(mf.get(k)))}</code></td></tr>" for k in
                      ("prereg_sha256", "spec_sha256", "code_commit", "output_sha256", "seed", "n_boot", "python"))
    ref = str(mf.get("code_commit") or "main").split("+")[0]
    ref = ref if len(ref) >= 7 and all(c in "0123456789abcdef" for c in ref) else "main"
    link = lambda path: f'<a href="{REPO}/blob/{_e(ref)}/{_e(path)}">{_e(path)}</a>'
    as_of_arg = time.strftime("%Y-%m-%dT%H", time.gmtime(res["as_of"]))
    cmd = f"git clone {REPO} && cd signal && git checkout {ref} && python3 -m src.cli accuracy --data &lt;dataset folder&gt; --as-of {as_of_arg} --boot {mf.get('n_boot')}"
    corr = "".join(f"<li><b>{_e(c['date'])}</b> {_e(c['text'])}</li>" for c in (corrections or [])) or "<li>No corrections yet.</li>"
    banner = '<div class=demo>DEMO — synthetic data, not real results</div>' if demo else ""
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>SIGNAL accuracy</title>
<style>
:root{{--bg:#fff;--fg:#111;--mut:#666;--card:#f5f5f7;--line:#ddd;--acc:#2f6fdb;--warn:#b42318}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111316;--fg:#eee;--mut:#9aa0a6;--card:#1c1f24;--line:#2c3036;--acc:#7aa7ff;--warn:#ff8a7a}}}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:760px;margin:0 auto;padding:20px 16px 60px}} h1{{margin:.2em 0 0}} h2{{margin-top:2em}}
.muted{{color:var(--mut);font-size:.9em}} .lead{{font-size:1.05em}}
.card{{background:var(--card);border-radius:14px;padding:16px;margin:14px 0}} .card.explore{{opacity:.92}}
.tag{{font-size:.65em;font-weight:500;color:var(--mut);display:block}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0}} .k{{color:var(--mut);font-size:.85em}} .v{{font-size:1.4em;font-weight:700}}
table{{border-collapse:collapse;width:100%;margin:8px 0;font-size:.92em}} td,th{{border-bottom:1px solid var(--line);padding:6px 4px;text-align:left}}
.t2 td,.t2 th{{text-align:right}} .t2 th:first-child{{text-align:left}}
details{{margin:6px 0}} summary{{cursor:pointer;color:var(--acc)}} a{{color:var(--acc)}} code{{font-size:.8em;word-break:break-all}}
pre.cmd{{white-space:pre-wrap;word-break:break-all;background:var(--card);padding:10px;border-radius:10px;font-size:.8em}}
.demo{{background:#b42318;color:#fff;font-weight:700;text-align:center;padding:10px;position:sticky;top:0;z-index:2}}
</style></head><body>{banner}<main>
<h1>SIGNAL accuracy</h1>
<p class=muted>Data as of {_e(_utc(res['as_of']))}. Every number below can be rebuilt from public files with one command.</p>
<p>SIGNAL's flags are risk claims: <i>"launches like this rarely graduate"</i>. A launch counts as graduated if it migrated
within 48 hours. Only ~1–4% of launches graduate, so "accuracy %" would be meaningless; we show how often flagged
and unflagged launches graduated, and every flagged launch that graduated anyway.</p>
<h2>Pre-registered checks</h2>
<p class=muted>Fixed before the test began. Numbers below: last 30 days.{' While the data covers under 30 days, "30d" and "all time" are identical.' if same else ''}</p>
{''.join(_card(e) for e in conf30)}
<details><summary>All windows</summary><table><tr><th>flag</th><th>window</th><th>n</th><th>RR [95% CI]</th></tr>{windows}</table></details>
<h2>Exploratory</h2>
<p class=muted>Descriptive only: not corrected for multiple comparisons, not evidence that a flag works.
Served cards are a different population with a different start time and are not comparable with the checks above.</p>
<details><summary>Show exploratory views (last 30 days)</summary>{''.join(_card(e, False) for e in pick(res['exploratory'], '30d'))}</details>
<h2>Anchors</h2>
<table>{anchors}<tr><td>input files</td><td>{len(mf.get('inputs', {}))} read (sha256 in accuracy.json); {mf.get('files_after_as_of_not_read', 0)} later files not read</td></tr></table>
<p class=muted>Reproducibility: point estimates match on any Python version; bootstrap intervals match byte for byte on the same Python minor version ({_e(str(mf.get('python')))}).</p>
<p class=muted><a href="accuracy.json">accuracy.json</a> · methodology: {link("research/ACCURACY_PAGE_SPEC.md")} · pre-registration: {link("research/PREREG_flags_2026-12.md")}</p>
<p class=muted>code_commit is the single commit used for both the numbers and this page. Input data: the SIGNAL open
dataset (daily launch and graduation files, see the dataset README). Rebuild and compare output_sha256:</p>
<pre class=cmd>{cmd}</pre>
<h2>Corrections</h2><ul>{corr}</ul>
</main></body></html>"""
