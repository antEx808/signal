import json, random
from pathlib import Path

import pytest

from src.study import accuracy as acc

H = 3600
D0 = 1_800_000_000 // 86400 * 86400            # a UTC midnight
AS_OF = D0 + 20 * 86400


def day(t):
    import time
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def write_rows(root, kind, rows):
    d = root / kind; d.mkdir(parents=True, exist_ok=True)
    by = {}
    for r in rows: by.setdefault(day(r.get("T", r.get("ts"))), []).append(r)
    for k, rs in by.items():
        with open(d / f"{k}.jsonl", "a") as f: f.write("".join(json.dumps(r) + "\n" for r in rs))


def build(root, n=6000, seed=1):
    rng = random.Random(seed)
    calls, grads = [], []
    for i in range(n):
        T = D0 + rng.randrange(0, 19 * 86400)
        creator = f"c{rng.randrange(0, n // 2)}"
        A = rng.random() < 0.35
        p = 0.006 if A else 0.04
        if rng.random() < p: grads.append({"mint": f"m{i}pump", "ts": T + rng.randrange(60, 40 * H)})
        calls.append({"pop": "full", "mint": f"m{i}pump", "creator": creator, "T": T, "flags": {"A": A}, "check": "ok"})
        if i % 3 == 0:
            B = rng.random() < 0.2
            calls.append({"pop": "sample", "mint": f"m{i}pump", "creator": creator, "T": T,
                          "flags": {"A": A, "B": None if i % 300 == 0 else B},
                          "check": "failed" if i % 300 == 0 else "ok"})
    write_rows(root, "calls", calls)
    write_rows(root, "graduations", grads)
    return calls, grads


def test_stats_helpers():
    lo, hi = acc.clopper_pearson(0, 10)
    assert lo == 0 and abs(hi - (1 - 0.025 ** 0.1)) < 1e-6
    lo, hi = acc.clopper_pearson(5, 10)
    assert abs(lo - 0.1871) < 1e-3 and abs(hi - 0.8129) < 1e-3
    w = acc.wilson(5, 10)
    assert abs(w[0] - 0.2366) < 1e-3 and abs(w[1] - 0.7634) < 1e-3
    assert acc.wilson(0, 0) is None and acc.clopper_pearson(0, 0) is None


def test_grouped_bootstrap_matches_naive_resampling():
    rng = random.Random(3)
    per = []
    for _ in range(400):
        f = rng.random() < 0.4
        per.append((1, int(rng.random() < 0.05), 0, 0) if f else (0, 0, 1, int(rng.random() < 0.25)))
    fast = acc.bootstrap_rr(per, 4000, seed=11)
    r2, vals = random.Random(12), []
    for _ in range(4000):
        tot = [0, 0, 0, 0]
        for _ in range(len(per)):
            t = per[r2.randrange(len(per))]
            for i in range(4): tot[i] += t[i]
        v = acc._rr(tot)
        if v is not None: vals.append(v)
    vals.sort()
    naive = [vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]]
    assert abs(fast[0] - naive[0]) < 0.05 and abs(fast[1] - naive[1]) < 0.06


def test_full_run_funnel_floors_and_determinism(tmp_path):
    calls, grads = build(tmp_path)
    # a repeat row for the same mint and an archive gap
    write_rows(tmp_path, "calls", [dict(calls[0], T=calls[0]["T"] + 500)])
    gap = [D0 + 5 * 86400, D0 + 5 * 86400 + 6 * H]
    (tmp_path / "gaps.json").write_text(json.dumps([gap]))
    r1 = acc.compute(tmp_path, AS_OF, code_commit="abc", n_boot=300)
    r2 = acc.compute(tmp_path, AS_OF, code_commit="abc", n_boot=300)
    assert r1["manifest"]["output_sha256"] == r2["manifest"]["output_sha256"]
    full = next(e for e in r1["confirmatory"] if e["population"] == "full" and e["window"] == "all")
    f = full["funnel"]
    assert f["in_period"] == 6000 and f["repeat_views"] == 1
    assert f["excluded_archive_gap"] > 0
    assert f["pending"] + f["excluded_archive_gap"] + f["resolved_scored"] == f["in_period"]
    m = full["main"]
    assert m["n"] == f["resolved_scored"] and m["rr"] is not None and m["rr"] < 0.5
    assert m["rr_ci"][0] <= m["rr"] <= m["rr_ci"][1]
    # hand-computed RR equals the reported one
    assert abs(m["rr"] - round((m["flagged_graduated"] / m["flagged"]) / (m["unflagged_graduated"] / m["unflagged"]), 3)) < 1e-9
    samp = next(e for e in r1["confirmatory"] if e["population"] == "sample" and e["window"] == "all")
    assert samp["funnel"]["excluded_failed_check"] > 0
    s = samp["sensitivity"]
    assert s["failed_check_worst"]["n"] == s["failed_check_best"]["n"] > samp["main"]["n"]
    # small window -> floors kick in, no RR, explicit note, exact CIs present
    wk = next(e for e in r1["confirmatory"] if e["population"] == "sample" and e["window"] == "7d")
    assert wk["main"]["rr"] is None and wk["main"]["rr_note"] in ("not enough data", "not enough events")
    assert wk["main"]["p_grad_unflagged_exact_ci"] is not None
    assert set(r1["manifest"]["inputs"]) >= {"gaps.json"} and r1["manifest"]["code_commit"] == "abc"


def test_served_cards_graduated_before_excluded_and_receipts(tmp_path):
    T = D0 + 86400
    rows = [{"pop": "served", "mint": "xpump", "creator": "c", "T": T, "flags": {"A": True}, "check": "ok"},
            {"pop": "served", "mint": "ypump", "creator": "d", "T": T, "flags": {"A": False}, "check": "ok"}]
    write_rows(tmp_path, "calls", rows)
    write_rows(tmp_path, "graduations", [{"mint": "xpump", "ts": T - 10}, {"mint": "ypump", "ts": T + 100}])
    f = f"calls/{day(T)}.jsonl"
    (tmp_path / "receipts.json").write_text(json.dumps({f: {"stamped_at": T + 3 * H}}))
    r = acc.compute(tmp_path, AS_OF, n_boot=50)
    e = next(x for x in r["exploratory"] if x["population"] == "served" and x["flag"] == "A" and x["window"] == "all")
    assert e["funnel"]["excluded_graduated_before_served"] == 1 and e["main"]["n"] == 1
    assert e["sensitivity"]["timely_receipts_only"]["n"] == 0        # stamped 3 h after T: late, marked


def test_misses_listed_and_funnels_uniform(tmp_path):
    T = D0 + 86400
    write_rows(tmp_path, "calls", [{"pop": "full", "mint": "mpump", "creator": "c", "T": T, "flags": {"A": True}, "check": "ok"}])
    write_rows(tmp_path, "graduations", [{"mint": "mpump", "ts": T + 3600}])
    r = acc.compute(tmp_path, AS_OF, n_boot=20)
    e = next(x for x in r["confirmatory"] if x["population"] == "full" and x["window"] == "all")
    assert e["misses"] == [{"mint": "mpump", "T": T, "graduated_at": T + 3600, "creator": "c"}]
    keys = {tuple(x["funnel"]) for x in r["confirmatory"] + r["exploratory"]}
    assert keys == {acc.FUNNEL_KEYS}
    assert r["manifest"]["python"] and "byte-exact" in r["manifest"]["reproducibility"]


def test_page_escapes_and_demo_banner(tmp_path):
    from src.web.accuracy_page import render
    T = D0 + 86400
    evil = "<script>alert(1)</script>pump"
    write_rows(tmp_path, "calls", [{"pop": "full", "mint": evil, "creator": "c", "T": T, "flags": {"A": True}, "check": "ok"}])
    write_rows(tmp_path, "graduations", [{"mint": evil, "ts": T + 60}])
    r = acc.compute(tmp_path, AS_OF, code_commit="<b>x</b>", n_boot=20)
    html = render(r, demo=True)
    assert "<script>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html
    assert "DEMO — synthetic data" in html and "<script" not in html.lower()
    assert "DEMO" not in render(r, demo=False)


def test_files_after_as_of_are_not_read(tmp_path):
    T = D0 + 86400
    write_rows(tmp_path, "calls", [{"pop": "full", "mint": "apump", "creator": "c", "T": T, "flags": {"A": False}, "check": "ok"}])
    write_rows(tmp_path, "calls", [{"pop": "full", "mint": "bpump", "creator": "c", "T": T + 30 * 86400, "flags": {"A": False}, "check": "ok"}])
    write_rows(tmp_path, "graduations", [{"mint": "bpump", "ts": T + 30 * 86400 + 60}])
    as_of = T + 5 * 86400
    r = acc.compute(tmp_path, as_of, n_boot=20)
    assert r["manifest"]["files_after_as_of_not_read"] == 2
    assert all(day(as_of) >= k.split("/")[1][:10] for k in r["manifest"]["inputs"])
