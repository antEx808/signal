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
READ_BUFFER = 72 * 3600          # prereg «Data»: outcomes are read on or after period end + 72 h
FAIL_SHARE = 0.05                # prereg: > 5% failed Flag B checks in a 1-hour window is a data-quality event
OUTAGE = 6 * 3600                # prereg: tokens created during an RPC outage longer than 6 h leave the Flag B sample
# Amendment 1 registration (commit 8dc76f7, 2026-12-14T00:13:04Z). Rows computed before the amended code ran are
# not test data. Pass the deployment time from the server log with --amendment-deployed if it was later.
AMENDMENT1_AT = 1797207184


def _read(d):
    out = []
    for p in sorted(Path(d).glob("*.jsonl")):
        for line in p.open(encoding="utf-8"):
            try: out.append(json.loads(line))
            except ValueError: pass
    return out


def archive_gaps(creations, start, end):
    """Intervals longer than 2 h without any archived creation (data-quality gate)."""
    ts = sorted(int(r["ts"]) for r in creations if start <= int(r.get("ts") or 0) < end + H48)
    pts = [start] + ts + [end + H48]           # every ts >= start, so the points are in order
    return [(a, b) for a, b in zip(pts, pts[1:]) if b - a > GAP]


def population_gaps(creations, start, end):
    """Gaps > 2 h without any archived creation inside [start, end). The tail (last creation -> end) counts only
    when the archive has a creation at or after `end`: a tail with nothing after it is not a gap but the archive
    not having reached `end` yet, and must never extend the period by itself."""
    all_ts = sorted(int(r["ts"]) for r in creations if int(r.get("ts") or 0) >= start)
    ts = [t for t in all_ts if t < end]
    pts = [start] + ts
    if all_ts and all_ts[-1] >= end:
        pts.append(end)
    return [(a, b) for a, b in zip(pts, pts[1:]) if b - a > GAP]


def extended_end(creations, start, end):
    """Prereg: an archive gap longer than 2 h extends the period by the same length. Extension = SUM of the lengths
    of all such gaps inside the (extended) period, repeated until stable (a gap inside the added time extends it
    too). Returns (extended end, extension, covered): covered=False when the archive has no creation at or after
    the extended end, i.e. the period is not fully in the archive yet."""
    ext = end
    for _ in range(50):
        total = sum(b - a for a, b in population_gaps(creations, start, ext))
        if end + total == ext:
            break
        ext = end + total
    covered = any(int(r.get("ts") or 0) >= ext for r in creations)
    return ext, ext - end, covered


class ReadTooEarly(Exception):
    """Raised before any outcome is read when the registered read date has not come yet."""
    def __init__(self, read_date, extension, covered):
        super().__init__(read_date)
        self.read_date, self.extension, self.covered = read_date, extension, covered


def outage_hours(hours, sample, start=None, end=None):
    """Hours of an RPC outage: the collector skipped the hour, wrote no summary for it at all, or every selected
    check in it failed. Runs of consecutive such hours lasting 6 h or more are outages; returns their hour starts."""
    bad = set()
    if start is not None and end is not None:
        written = {int(h["hour"]) for h in hours}
        bad.update(h0 for h0 in range(start // 3600 * 3600, end, 3600) if h0 not in written)
    per = defaultdict(lambda: [0, 0])
    for r in sample:
        per[int(r["hour"])][0] += 1
        per[int(r["hour"])][1] += not r.get("ok")
    for h in hours:
        h0 = int(h["hour"])
        if h.get("skipped") or (per[h0][0] and per[h0][0] == per[h0][1]):
            bad.add(h0)
    out, run = set(), []
    for h0 in sorted(bad) + [None]:
        if run and (h0 is None or h0 != run[-1] + 3600):
            if len(run) * 3600 >= OUTAGE:
                out.update(run)
            run = []
        if h0 is not None:
            run.append(h0)
    return out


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
    if gf + gu == 0:                                   # no graduates at all: rule 3 is undefined, no verdict
        out["pass"], out["binding"] = None, ["no_graduates_no_verdict"]
    return out


def run(archive_dir, start, end, n_boot=10_000, amendment_at=AMENDMENT1_AT, now=None):
    import time as _time
    root = Path(archive_dir)
    creations = _read(root / "creations")
    # The archive can repeat a mint; every mint counts once, at its FIRST appearance — also for gaps, so a repeated
    # row with a later timestamp can never "fill" an archive gap.
    first = {}
    for r in creations:
        m, t = r.get("mint"), int(r.get("ts") or 0)
        if m and r.get("creator") and (m not in first or t < int(first[m]["ts"])): first[m] = r
    uniq = list(first.values())
    end_registered = end
    end, extension, covered = extended_end(uniq, start, end)
    read_date = end + READ_BUFFER
    if (now if now is not None else _time.time()) < read_date or not covered:
        raise ReadTooEarly(read_date, extension, covered)      # nothing about outcomes has been read
    # Graduations: the collector writes only MigrateV2 by the pump.fun migration account (collector.py); earliest wins
    grads = {}
    for g in _read(root / "graduations"):
        t = int(g.get("ts") or 0)
        if g.get("mint") and (g["mint"] not in grads or t < grads[g["mint"]]): grads[g["mint"]] = t
    gaps = archive_gaps(uniq, start, end)
    in_gap = lambda t: any(a < t + H48 and b > t for a, b in gaps)   # outcome window overlaps a gap
    by_creator = defaultdict(list)
    for m, r in first.items(): by_creator[r["creator"]].append((int(r["ts"]), m))
    pop = sorted((r for r in first.values() if start <= int(r["ts"]) < end), key=lambda r: int(r["ts"]))
    dup_creation_rows = sum(1 for r in creations if r.get("mint") and r.get("creator")) - len(first)

    def graduated48(m, t): return m in grads and t <= grads[m] <= t + H48

    rows_a, excl_gap, flag_a_of = [], 0, {}
    for r in pop:
        t, c, m = int(r["ts"]), r.get("creator"), r["mint"]
        if in_gap(t): excl_gap += 1; continue
        prior = [(pt, pm) for pt, pm in by_creator.get(c, []) if t - H48 <= pt < t and pm != m]
        flag = len(prior) >= 3 and not any(pm in grads and grads[pm] < t for _, pm in prior)
        rows_a.append((c, flag, graduated48(m, t)))
        flag_a_of[m] = flag

    sample, seen_b, dup_sample_rows = [], set(), 0
    for r in sorted((r for r in _read(root / "flagb") if "mint" in r and start <= int(r.get("T") or 0) < end),
                    key=lambda r: int(r.get("computed_at") or 0)):
        if r["mint"] in seen_b: dup_sample_rows += 1; continue      # first computation counts
        if first.get(r["mint"]) and int(first[r["mint"]]["ts"]) != int(r["T"]): dup_sample_rows += 1; continue
        seen_b.add(r["mint"]); sample.append(r)
    hours = [h for h in _read(root / "flagb") if "creations" in h and start <= int(h.get("hour") or 0) < end]
    outage = outage_hours(hours, sample, start, end)
    # hourly failure share (data-quality event when > 5%), over the whole sample before any exclusion
    per_hour = defaultdict(lambda: [0, 0])
    for r in sample:
        per_hour[int(r["hour"])][0] += 1
        per_hour[int(r["hour"])][1] += not r.get("ok")
    fail_hours = sorted(h for h, (n, f) in per_hour.items() if n and f / n > FAIL_SHARE)
    # exclusions, each row counted once, in this order: pre-amendment, outage, failed, archive gap
    rows_b, rows_ab, failed, excl_gap_b, pre_amend, in_outage, a_missing, used = [], [], 0, 0, 0, 0, 0, []
    for r in sample:
        if int(r.get("computed_at") or 0) < amendment_at: pre_amend += 1; continue
        if int(r["hour"]) in outage: in_outage += 1; continue
        if not r.get("ok"): failed += 1; continue
        if in_gap(int(r["T"])): excl_gap_b += 1; continue
        g = graduated48(r["mint"], int(r["T"]))
        fb = bool(r["result"]["flag_b"])
        rows_b.append((r["creator"], fb, g))
        used.append(r)
        # «A or B», reported not tested: on the Flag B sample (the only population where both flags exist)
        if r["mint"] not in flag_a_of:
            a_missing += 1                      # never silently «no Flag A»
            continue
        rows_ab.append((r["creator"], fb or flag_a_of[r["mint"]], g))
    # all creations in outage hours (eligible or not — eligibility of unsampled tokens is unknown)
    creations_in_outage = sum(1 for r in pop if int(r["ts"]) // 3600 * 3600 in outage)
    conds = defaultdict(int)                    # only rows in the test (after every exclusion)
    for r in used:
        for k in ("cond_chain", "cond_hidden", "cond_serial"): conds[k] += bool(r["result"].get(k))
    return {"window": [start, end], "window_registered_end": end_registered, "extension_s": extension,
            "read_date": read_date, "graduations_source": "collector: MigrateV2 by the pump.fun migration account",
            "gaps": gaps, "population_gaps": population_gaps(uniq, start, end),
            "dedup": {"duplicate_creation_rows": dup_creation_rows, "duplicate_sample_rows": dup_sample_rows},
            "flag_a": {**rr_stats(rows_a, n_boot), "excluded_gap": excl_gap},
            "flag_b": {**rr_stats(rows_b, n_boot), "failed": failed, "excluded_gap": excl_gap_b, "conditions": dict(conds),
                       "hours": len(hours), "hours_skipped": sum(1 for h in hours if h.get("skipped")),
                       "hours_failed_over_5pct": fail_hours, "outage_hours": sorted(outage),
                       "excluded_outage": in_outage, "creations_in_outage_hours": creations_in_outage,
                       "pre_amendment_rows": pre_amend, "amendment_at": amendment_at,
                       "median_delay_s": sorted(r["delay_s"] for r in used)[len(used) // 2] if used else None},
            "a_or_b": {**rr_stats(rows_ab, n_boot), "tested": False, "pass": None, "binding": None, "a_missing": a_missing,
                       "population": "Flag B sample (fresh creators, <= 2 prior launches); flagged = Flag A or Flag B"}}
