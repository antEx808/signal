"""Analysis of the registered flag test (research/PREREG_flags_2026-12.md v1.2.1).

Flag A on every archived creation in [start, end); Flag B on the collector's sample (archive/flagb).
Outcome: graduated within 48 h of T. RR with a 95% bootstrap interval resampled by creator
(10,000 resamples, seed 7), coverage, missed graduates, binding rule, data-quality counts.
"""
import json, random
from collections import defaultdict
from pathlib import Path

H48 = 48 * 3600
GAP = 2 * 3600


def _read(d):
    out = []
    for p in sorted(Path(d).glob("*.jsonl")):
        for line in p.open(encoding="utf-8"):
            try: out.append(json.loads(line))
            except ValueError: pass
    return out


def archive_gaps(creations, start, end):
    """Intervals longer than 2 h without any archived creation (data-quality gate)."""
    ts = sorted(int(r["ts"]) for r in creations if start - GAP <= int(r.get("ts") or 0) < end + H48 + GAP)
    pts = [start] + ts + [end + H48]
    return [(a, b) for a, b in zip(pts, pts[1:]) if b - a > GAP]


def rr_stats(rows, n_boot=10_000, seed=7):
    """rows: (creator, flagged, graduated). -> dict with rates, RR, CI, coverage, missed."""
    nf = sum(1 for _, f, _ in rows if f); nu = len(rows) - nf
    gf = sum(1 for _, f, g in rows if f and g); gu = sum(1 for _, f, g in rows if not f and g)
    out = {"n": len(rows), "n_flagged": nf, "grad_flagged": gf, "grad_unflagged": gu,
           "rate_flagged": gf / nf if nf else None, "rate_unflagged": gu / nu if nu else None,
           "coverage": nf / len(rows) if rows else None, "missed": gf / (gf + gu) if gf + gu else None}
    out["rr"] = (out["rate_flagged"] / out["rate_unflagged"]) if nf and nu and gu else None
    by = defaultdict(lambda: [0, 0, 0, 0])                 # creator -> nf, gf, nu, gu
    for c, f, g in rows:
        b = by[c]
        if f: b[0] += 1; b[1] += g
        else: b[2] += 1; b[3] += g
    cl = list(by.values()); rng = random.Random(seed); rrs = []
    for _ in range(n_boot if cl else 0):
        s = [cl[rng.randrange(len(cl))] for _ in cl]
        a, b, c, d = (sum(x[i] for x in s) for i in range(4))
        if a and c and d: rrs.append((b / a) / (d / c))
    rrs.sort()
    out["rr_ci"] = (rrs[int(0.025 * len(rrs))], rrs[int(0.975 * len(rrs)) - 1]) if len(rrs) >= 100 else None
    rules = {"primary_rr_upper_lt_0.5": bool(out["rr_ci"] and out["rr_ci"][1] < 0.5),
             "coverage_ge_20pct": bool(out["coverage"] is not None and out["coverage"] >= 0.20),
             "missed_le_20pct": bool(out["missed"] is not None and out["missed"] <= 0.20)}
    out["rules"] = rules; out["pass"] = all(rules.values())
    out["binding"] = [k for k, v in rules.items() if not v] or None
    return out


def run(archive_dir, start, end, n_boot=10_000):
    root = Path(archive_dir)
    creations = _read(root / "creations")
    grads = {}
    for g in _read(root / "graduations"): grads.setdefault(g["mint"], int(g.get("ts") or 0))
    gaps = archive_gaps(creations, start, end)
    in_gap = lambda t: any(a < t + H48 and b > t for a, b in gaps)   # outcome window overlaps a gap

    # The archive can repeat a mint; every mint counts once, at its FIRST appearance.
    first = {}
    for r in creations:
        m, t = r.get("mint"), int(r.get("ts") or 0)
        if m and r.get("creator") and (m not in first or t < int(first[m]["ts"])): first[m] = r
    by_creator = defaultdict(list)
    for m, r in first.items(): by_creator[r["creator"]].append((int(r["ts"]), m))
    pop = sorted((r for r in first.values() if start <= int(r["ts"]) < end), key=lambda r: int(r["ts"]))
    dup_creation_rows = sum(1 for r in creations if r.get("mint") and r.get("creator")) - len(first)

    def graduated48(m, t): return m in grads and t <= grads[m] <= t + H48

    rows_a, excl_gap = [], 0
    for r in pop:
        t, c, m = int(r["ts"]), r.get("creator"), r["mint"]
        if in_gap(t): excl_gap += 1; continue
        prior = [(pt, pm) for pt, pm in by_creator.get(c, []) if t - H48 <= pt < t and pm != m]
        flag = len(prior) >= 3 and not any(pm in grads and grads[pm] < t for _, pm in prior)
        rows_a.append((c, flag, graduated48(m, t)))

    sample, seen_b, dup_sample_rows = [], set(), 0
    for r in sorted((r for r in _read(root / "flagb") if "mint" in r and start <= int(r.get("T") or 0) < end),
                    key=lambda r: int(r.get("computed_at") or 0)):
        if r["mint"] in seen_b: dup_sample_rows += 1; continue      # first computation counts
        if first.get(r["mint"]) and int(first[r["mint"]]["ts"]) != int(r["T"]): dup_sample_rows += 1; continue
        seen_b.add(r["mint"]); sample.append(r)
    rows_b, failed, excl_gap_b = [], 0, 0
    for r in sample:
        if not r.get("ok"): failed += 1; continue
        if in_gap(int(r["T"])): excl_gap_b += 1; continue
        rows_b.append((r["creator"], bool(r["result"]["flag_b"]), graduated48(r["mint"], int(r["T"]))))
    conds = defaultdict(int)
    for r in sample:
        if r.get("ok"):
            for k in ("cond_chain", "cond_hidden", "cond_serial"): conds[k] += bool(r["result"].get(k))
    hours = [h for h in _read(root / "flagb") if "creations" in h and start <= int(h.get("hour") or 0) < end]
    return {"window": [start, end], "gaps": gaps,
            "dedup": {"duplicate_creation_rows": dup_creation_rows, "duplicate_sample_rows": dup_sample_rows},
            "flag_a": {**rr_stats(rows_a, n_boot), "excluded_gap": excl_gap},
            "flag_b": {**rr_stats(rows_b, n_boot), "failed": failed, "excluded_gap": excl_gap_b, "conditions": dict(conds),
                       "hours": len(hours), "hours_skipped": sum(1 for h in hours if h.get("skipped")),
                       "median_delay_s": sorted(r["delay_s"] for r in sample)[len(sample) // 2] if sample else None}}
