"""Accuracy page numbers, rebuilt from public files (spec: research/ACCURACY_PAGE_SPEC.md v0.3).

Standard library only. Deterministic: sorted inputs, fixed seed, fixed rounding.

Input folder layout:
  calls/YYYY-MM-DD.jsonl   one row per evaluated call:
      {"pop": "full"|"sample"|"served", "mint": str, "creator": str, "T": int,
       "flags": {"A": bool|null, "B": bool|null}, "check": "ok"|"failed"}
  graduations/YYYY-MM-DD.jsonl   {"mint": str, "ts": int}   (earliest ts per mint is used)
  gaps.json        optional  [[start, end], ...]   archive gaps (UTC seconds)
  receipts.json    optional  {"calls/YYYY-MM-DD.jsonl": {"stamped_at": int}}
"""
import hashlib, json, math, platform, random
from collections import Counter, defaultdict
from pathlib import Path

H = 3600
RECEIPT_GRACE = 2 * H
MIN_GROUP = 200          # resolved launches per group for proportions
MIN_EVENTS = 10          # graduates in the smaller event cell for RR
SEED = 7
FUNNEL_KEYS = ("in_period", "pending", "excluded_archive_gap", "excluded_graduated_before_served",
               "excluded_failed_check", "resolved_scored", "repeat_views")
CONFIRMATORY = [("full", "A", 48), ("sample", "B", 48)]
EXPLORATORY = [("sample", "A", 48), ("full", "A", 24), ("sample", "B", 24), ("served", "A", 48), ("served", "B", 48)]
WINDOWS = {"7d": 7 * 86400, "30d": 30 * 86400, "all": None}


# ---------- statistics (stdlib) ----------
def _binomial(rng, n, p):
    """random.binomialvariate exists from Python 3.12; exact fallback for older versions."""
    f = getattr(rng, "binomialvariate", None)
    return f(n, p) if f else sum(1 for _ in range(n) if rng.random() < p)


def wilson(k, n, z=1.959964):
    if n == 0: return None
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def _binom_cdf(k, n, p):
    """P(X <= k), X ~ Bin(n, p), summed in log space."""
    if p <= 0: return 1.0
    if p >= 1: return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
             for i in range(0, k + 1)]
    m = max(terms)
    return min(1.0, math.exp(m) * sum(math.exp(t - m) for t in terms))


def clopper_pearson(k, n, alpha=0.05):
    if n == 0: return None
    def solve(f, lo=0.0, hi=1.0):
        for _ in range(80):
            mid = (lo + hi) / 2
            if f(mid): hi = mid
            else: lo = mid
        return (lo + hi) / 2
    lower = 0.0 if k == 0 else solve(lambda p: 1 - _binom_cdf(k - 1, n, p) >= alpha / 2)
    upper = 1.0 if k == n else solve(lambda p: _binom_cdf(k, n, p) <= alpha / 2)
    return [lower, upper]


def _rr(c):
    fa, fg, ua, ug = c
    if fa == 0 or ua == 0 or ug == 0: return None
    return (fg / fa) / (ug / ua)


def bootstrap_rr(per_creator, n_boot, seed=SEED):
    """Creator-level bootstrap. Creators with identical (flagged, flagged_grad, unflagged, unflagged_grad)
    are pooled into types; resampling N creators with replacement = a multinomial draw over types."""
    types = sorted(Counter(per_creator).items())
    n = sum(w for _, w in types)
    rng, vals = random.Random(seed), []
    for _ in range(n_boot):
        left, mass, tot = n, n, [0, 0, 0, 0]
        for t, w in types:
            if left == 0: break
            k = left if w == mass else _binomial(rng, left, w / mass)
            left -= k; mass -= w
            if k:
                for i in range(4): tot[i] += k * t[i]
        r = _rr(tot)
        if r is not None: vals.append(r)
    if len(vals) < n_boot * 0.9: return None
    vals.sort()
    return [vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]]


# ---------- data ----------
def _jsonl(path):
    out = []
    for line in path.open(encoding="utf-8"):
        line = line.strip()
        if line:
            try: out.append(json.loads(line))
            except ValueError: pass
    return out


def load(data_dir, as_of=None):
    """Reads only daily files dated on or before the as-of day; later files are not opened at all."""
    root = Path(data_dir)
    inputs, skipped = {}, 0
    last_day = None if as_of is None else __import__("time").strftime("%Y-%m-%d", __import__("time").gmtime(as_of))
    calls = []
    for f in sorted((root / "calls").glob("*.jsonl")):
        if last_day and f.stem > last_day: skipped += 1; continue
        rel = f"calls/{f.name}"; inputs[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
        for r in _jsonl(f): r["_file"] = rel; calls.append(r)
    grads = {}
    for f in sorted((root / "graduations").glob("*.jsonl")):
        if last_day and f.stem > last_day: skipped += 1; continue
        inputs[f"graduations/{f.name}"] = hashlib.sha256(f.read_bytes()).hexdigest()
        for g in _jsonl(f):
            m, t = g.get("mint"), int(g.get("ts") or 0)
            if m and t and (m not in grads or t < grads[m]): grads[m] = t
    extra = {}
    for name in ("gaps.json", "receipts.json"):
        p = root / name
        if p.exists():
            inputs[name] = hashlib.sha256(p.read_bytes()).hexdigest()
            extra[name] = json.loads(p.read_text())
    after = 0
    if as_of is not None:
        after = sum(1 for c in calls if int(c.get("T") or 0) > as_of) + sum(1 for t in grads.values() if t > as_of)
    return {"events_after_as_of_dropped": after, "calls": calls, "grads": grads, "gaps": [tuple(g) for g in extra.get("gaps.json", [])],
            "receipts": extra.get("receipts.json", {}), "inputs": inputs, "skipped_after_as_of": skipped}


# ---------- one evaluation ----------
def evaluate(data, pop, flag, hours, start, as_of, n_boot, seed=SEED):
    win = hours * H
    grads, gaps, receipts = data["grads"], data["gaps"], data["receipts"]
    first, views = {}, Counter()
    for r in sorted((c for c in data["calls"] if c.get("pop") == pop),
                    key=lambda c: (int(c["T"]), c["mint"])):
        views[r["mint"]] += 1
        first.setdefault(r["mint"], r)
    funnel = Counter({k: 0 for k in FUNNEL_KEYS})
    rows, failed, misses = [], [], []
    for m, r in sorted(first.items()):
        T = int(r["T"])
        if not (start is None or T >= start) or T > as_of: continue
        funnel["in_period"] += 1
        if T + win > as_of: funnel["pending"] += 1; continue
        if any(a < T + win and b > T for a, b in gaps): funnel["excluded_archive_gap"] += 1; continue
        g_ts = grads.get(m)
        if pop == "served" and g_ts is not None and g_ts <= T:
            funnel["excluded_graduated_before_served"] += 1; continue
        grad = g_ts is not None and T < g_ts <= T + win
        fval = (r.get("flags") or {}).get(flag)
        if r.get("check") == "failed" or fval is None:
            funnel["excluded_failed_check"] += 1; failed.append((r.get("creator") or m, grad)); continue
        rec = receipts.get(r["_file"])
        timely = bool(rec and int(rec.get("stamped_at", 1 << 62)) <= T + RECEIPT_GRACE)
        rows.append((r.get("creator") or m, bool(fval), grad, timely))
        if fval and grad: misses.append({"mint": m, "T": T, "graduated_at": g_ts, "creator": r.get("creator")})
    funnel["resolved_scored"] = len(rows)
    funnel["repeat_views"] = sum(v - 1 for m, v in views.items() if m in first and v > 1)

    def table(rs):
        fa = sum(1 for _, f, _, _ in rs if f); fg = sum(1 for _, f, g, _ in rs if f and g)
        ua = len(rs) - fa; ug = sum(1 for _, f, g, _ in rs if not f and g)
        return fa, fg, ua, ug

    def summary(rs, boot):
        fa, fg, ua, ug = table(rs)
        n, grads_n = fa + ua, fg + ug
        out = {"n": n, "flagged": fa, "flagged_graduated": fg, "unflagged": ua, "unflagged_graduated": ug,
               "coverage": _r(fa / n, 4) if n else None, "coverage_ci": _rl(wilson(fa, n), 4),
               "graduates_wrongly_flagged": [fg, grads_n], "graduates_wrongly_flagged_ci": _rl(wilson(fg, grads_n), 4)}
        enough_groups = fa >= MIN_GROUP and ua >= MIN_GROUP
        enough_events = min(fg, ug) >= MIN_EVENTS
        out["p_grad_flagged_exact_ci"] = _rl(clopper_pearson(fg, fa), 4)
        out["p_grad_unflagged_exact_ci"] = _rl(clopper_pearson(ug, ua), 4)
        if enough_groups and enough_events:
            out["rr"] = _r(_rr((fa, fg, ua, ug)), 3)
            if boot:
                per = defaultdict(lambda: [0, 0, 0, 0])
                for c, f, g, _ in rs:
                    v = per[c]
                    if f: v[0] += 1; v[1] += g
                    else: v[2] += 1; v[3] += g
                out["rr_ci"] = _rl(bootstrap_rr([tuple(v) for v in per.values()], n_boot, seed), 3)
        else:
            out["rr"] = None
            out["rr_note"] = "not enough data" if not enough_groups else "not enough events"
        return out

    main = summary(rows, True)
    worst = rows + [(c, g, g, False) for c, g in failed]        # flagged if it graduated
    best = rows + [(c, not g, g, False) for c, g in failed]     # flagged if it did not
    sens = {"failed_check_worst": _pick(summary(worst, False)), "failed_check_best": _pick(summary(best, False)),
            "timely_receipts_only": _pick(summary([x for x in rows if x[3]], False))}
    return {"population": pop, "flag": flag, "hours": hours, "funnel": {k: funnel[k] for k in FUNNEL_KEYS},
            "main": main, "sensitivity": sens, "misses": sorted(misses, key=lambda x: (x["T"], x["mint"]))}


def _pick(s):
    return {k: s[k] for k in ("n", "coverage", "graduates_wrongly_flagged", "rr") if k in s}


def _r(x, d):
    return None if x is None else round(x, d)


def _rl(v, d):
    return None if v is None else [round(x, d) for x in v]


def compute(data_dir, as_of, code_commit="unknown", spec_path=None, prereg_path=None, n_boot=10_000, seed=SEED):
    data = load(data_dir, as_of)
    res = {"as_of": as_of, "confirmatory": [], "exploratory": []}
    for kind, specs in (("confirmatory", CONFIRMATORY), ("exploratory", EXPLORATORY)):
        for pop, flag, hours in specs:
            for wname, span in WINDOWS.items():
                e = evaluate(data, pop, flag, hours, None if span is None else as_of - span, as_of, n_boot, seed)
                e["window"] = wname
                res[kind].append(e)
    body = json.dumps(res, sort_keys=True, separators=(",", ":"))
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest() if p and Path(p).exists() else None
    res["manifest"] = {"inputs": dict(sorted(data["inputs"].items())),
                       "files_after_as_of_not_read": data["skipped_after_as_of"],
                       "events_after_as_of_dropped": data["events_after_as_of_dropped"], "code_commit": code_commit,
                       "spec_sha256": sha(spec_path), "prereg_sha256": sha(prereg_path), "seed": seed,
                       "n_boot": n_boot, "python": platform.python_version(),
                       "reproducibility": "point estimates on any Python; bootstrap CIs byte-exact on the same Python minor version", "output_sha256": hashlib.sha256(body.encode()).hexdigest()}
    return res
