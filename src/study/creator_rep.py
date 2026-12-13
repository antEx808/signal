"""Creator-reputation study (pre-registered 2026-12-12, before looking at any outcome).

Question: do tokens of creators who already had a graduated token graduate more often than average?

Data (free source keeps ~2 days): every pump.fun creation (mint, ts, creator = fee payer of the Create tx) in
[now-2.0 d, now] and every graduation (MigrateV2) up to now.
Test tokens: created in [start + 1.0 d, now - 6 h] (first day only builds history; 6 h so most outcomes are known).
Reputation of a test token = only what was known at its creation time: the creator's earlier tokens created
since `start`, and how many of them had graduated BEFORE this token's creation.
Groups: new (no earlier token) | proven (>=1 earlier graduation) | serial_fail (>=3 earlier, 0 graduated) | other.
Primary result: graduation rate of `proven` / rate of all test tokens; 95% CI by bootstrap over CREATORS
(one creator launching many tokens counts as one cluster). Pass = CI lower bound > 2.
Secondary: same for graduations slower than 60 s after creation (instant ones are the creator's own buy-out and
cannot be bought before graduation), share of instant graduations per group.
A pass here is one day of data only: it must be repeated on the own archive before anything is built on it."""
import json, random
from collections import defaultdict

PREREG = {"test_from_days_after_start": 1.0, "test_until_hours_before_now": 6.0, "instant_sec": 60,
          "pass_rule": "bootstrap-by-creator 95% CI lower bound of rate(proven)/rate(all) > 2",
          "decided": "2026-12-12, before fetching outcomes"}


def groups_for(creations, grads, start, test_from, test_until):
    """creations: [{mint, ts, creator}] ; grads: {mint: grad_ts}. -> list of test rows."""
    by_creator = defaultdict(list)
    for c in sorted(creations, key=lambda c: c["ts"]):
        if c.get("creator") and c["ts"] >= start: by_creator[c["creator"]].append(c)
    rows = []
    for cr, toks in by_creator.items():
        for i, c in enumerate(toks):
            if not (test_from <= c["ts"] <= test_until): continue
            prior = toks[:i]
            n = len(prior)
            g = sum(1 for p in prior if p["mint"] in grads and grads[p["mint"]] < c["ts"])
            grp = "new" if n == 0 else "proven" if g >= 1 else "serial_fail" if n >= 3 else "other"
            gt = grads.get(c["mint"])
            rows.append({"mint": c["mint"], "creator": cr, "group": grp, "prior_n": n, "prior_g": g,
                         "y": gt is not None, "secs_to_grad": (gt - c["ts"]) if gt is not None else None})
    return rows


def _rate(rows, slow=False, instant=60):
    if not rows: return None
    return sum(1 for r in rows if r["y"] and (not slow or r["secs_to_grad"] > instant)) / len(rows)


def summarize(rows, instant=60, resamples=2000, seed=0):
    rnd = random.Random(seed)
    out = {"n_test": len(rows), "base_rate": _rate(rows), "base_rate_slow": _rate(rows, True, instant), "groups": {}}
    for grp in ("new", "proven", "serial_fail", "other"):
        rs = [r for r in rows if r["group"] == grp]
        d = {"n": len(rs), "creators": len({r["creator"] for r in rs}), "graduated": sum(r["y"] for r in rs),
             "rate": _rate(rs), "rate_slow": _rate(rs, True, instant)}
        grads = [r for r in rs if r["y"]]
        d["instant_share_of_grads"] = (sum(1 for r in grads if r["secs_to_grad"] <= instant) / len(grads)) if grads else None
        if rs and out["base_rate"] and grp in ("proven", "serial_fail"):   # CI only where it is used
            by_c = defaultdict(list)
            for r in rs: by_c[r["creator"]].append(r)
            cs = list(by_c)
            ratios, ratios_slow = [], []
            for _ in range(resamples):
                smp = [r for c in (rnd.choice(cs) for _ in cs) for r in by_c[c]]
                ratios.append(_rate(smp) / out["base_rate"])
                if out["base_rate_slow"]: ratios_slow.append(_rate(smp, True, instant) / out["base_rate_slow"])
            ratios.sort(); ratios_slow.sort()
            q = lambda a, p: a[min(len(a) - 1, int(p * len(a)))] if a else None
            d["lift"] = d["rate"] / out["base_rate"]
            d["lift_ci95"] = [q(ratios, 0.025), q(ratios, 0.975)]
            if out["base_rate_slow"]:
                d["lift_slow"] = d["rate_slow"] / out["base_rate_slow"]
                d["lift_slow_ci95"] = [q(ratios_slow, 0.025), q(ratios_slow, 0.975)]
        out["groups"][grp] = d
    p = out["groups"]["proven"]
    out["primary_pass"] = bool(p.get("lift_ci95") and p["lift_ci95"][0] > 2)
    return out


def fetch(helius, start, end, log=print):
    """Creations and graduations from the provider (same parsers as the archive)."""
    from src.catalog.build_catalog import discover_graduations
    from src.catalog.graduation_catalog import PUMP_MINT_AUTHORITY, _created_mint
    creations, n = [], 0
    for tx in helius._gtfa_pages(PUMP_MINT_AUTHORITY, start, end, "asc", 400000):
        n += 1
        if n % 10000 == 0: log(f"  creation txs read: {n}, creations: {len(creations)}")
        logs = (tx.get("meta") or {}).get("logMessages") or []
        if not any(l.rstrip().endswith(("Instruction: Create", "Instruction: CreateV2")) for l in logs): continue
        m = _created_mint(tx)
        if m: creations.append({"mint": m, "ts": int(tx.get("blockTime") or 0), "creator": helius.creator_of([tx])})
    log(f"creations: {len(creations)}")
    grads = discover_graduations(helius, start, end)
    log(f"graduations: {len(grads)}")
    return creations, grads


def run(helius, now, out_path, log=print):
    start = now - 2 * 86400
    test_from = start + int(PREREG["test_from_days_after_start"] * 86400)
    test_until = now - int(PREREG["test_until_hours_before_now"] * 3600)
    log("pre-registered: " + json.dumps(PREREG, ensure_ascii=False))
    creations, grads = fetch(helius, start, now, log)
    rows = groups_for(creations, grads, start, test_from, test_until)
    res = summarize(rows, PREREG["instant_sec"])
    res.update({"prereg": PREREG, "window": {"start": start, "test_from": test_from, "test_until": test_until, "now": now},
                "n_creations": len(creations), "n_graduations": len(grads),
                "creations_without_creator": sum(1 for c in creations if not c.get("creator"))})
    json.dump(res, open(out_path, "w"), indent=1)
    return res
