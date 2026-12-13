import json, time
from src.funding import CreatorIndex
from src.study.flag_b import FlagBCollector, score
from src.study.flags_report import rr_stats, run, archive_gaps
from tests.test_funding import Chain, tx, other

H0 = 1_765_000_800 // 3600 * 3600          # an hour start


def write(root, kind, rows):
    d = root / kind; d.mkdir(parents=True, exist_ok=True)
    by = {}
    for r in rows: by.setdefault(time.strftime("%Y-%m-%d", time.gmtime(r["ts"])), []).append(r)
    for day, rs in by.items():
        with open(d / f"{day}.jsonl", "a") as f: f.write("".join(json.dumps(r) + "\n" for r in rs))


def test_sample_picks_lowest_scores_among_eligible(tmp_path):
    # 6 creations in the hour: one serial creator (ineligible by prior launches), one old wallet, four fresh
    rows = [{"mint": f"m{i}pump", "creator": f"C{i}", "ts": H0 + 60 * i} for i in range(6)]
    rows += [{"mint": f"p{j}pump", "creator": "C0", "ts": H0 - 3600 - j} for j in range(3)]   # C0 has 3 prior
    write(tmp_path, "creations", rows)
    txs = [other(f"C{i}", H0 - 300) for i in range(6) if i != 1] + [other("C1", H0 - 5 * 86400)]
    h = Chain(txs)
    col = FlagBCollector(tmp_path, h, CreatorIndex(tmp_path, clock=lambda: H0).refresh(), per_hour=2,
                         since=H0, clock=lambda: H0 + 3600 + 700, log=lambda m: None)
    col.cycle()
    got = [json.loads(l) for l in (tmp_path / "flagb").glob("2*.jsonl").__next__().open()]
    order = sorted((f"m{i}pump" for i in range(6)), key=score)
    eligible = [m for m in order if m not in ("m0pump", "m1pump")]
    assert [r["mint"] for r in got] == eligible[:2]
    assert all(r["ok"] and r["result"]["cond_hidden"] and r["result"]["flag_b"] for r in got)
    hours = [json.loads(l) for l in (tmp_path / "flagb" / "hours.jsonl").open()]
    assert hours[0]["selected"] == 2 and hours[0]["done"]


def test_failed_check_retried_then_counted(tmp_path):
    write(tmp_path, "creations", [{"mint": "x1pump", "creator": "C", "ts": H0 + 10}])
    class Boom:
        def _gtfa_pages(self, *a): raise TimeoutError("rpc down")
    now = {"t": H0 + 3600 + 700}
    col = FlagBCollector(tmp_path, Boom(), CreatorIndex(tmp_path, clock=lambda: H0).refresh(), since=H0,
                         clock=lambda: now["t"], log=lambda m: None)
    col.cycle(); col.cycle()
    assert not (tmp_path / "flagb" / "hours.jsonl").exists()          # still retrying
    col.cycle()
    rows = [json.loads(l) for l in next((tmp_path / "flagb").glob("2*.jsonl")).open()]
    assert rows[0]["ok"] is False and rows[0]["attempts"] == 3


def test_rr_stats_and_rules():
    rows = [(f"c{i}", i < 300, i < 3) for i in range(1000)] + [(f"u{i}", False, i < 21) for i in range(700)]
    s = rr_stats(rows, n_boot=500)
    assert s["n_flagged"] == 300 and abs(s["coverage"] - 300 / 1700) < 1e-9
    assert s["rules"]["coverage_ge_20pct"] is False and s["pass"] is False and "coverage_ge_20pct" in s["binding"]


def test_report_flag_a_no_lookahead(tmp_path):
    base = H0
    rows = [{"mint": f"old{i}pump", "creator": "S", "ts": base - 3600 * (i + 1)} for i in range(3)]
    rows += [{"mint": "testpump", "creator": "S", "ts": base}, {"mint": "nicepump", "creator": "N", "ts": base + 5}]
    rows += [{"mint": f"fill{i}pump", "creator": f"F{i}", "ts": base + 1800 * i} for i in range(1, 100)]
    write(tmp_path, "creations", rows)
    write(tmp_path, "graduations", [{"mint": "old0pump", "ts": base + 100}, {"mint": "nicepump", "ts": base + 1000}])
    r = run(tmp_path, base, base + 3600, n_boot=200)
    # old0 graduated AFTER T -> must not clear Flag A for testpump
    assert r["flag_a"]["n_flagged"] == 1 and r["flag_a"]["grad_unflagged"] == 1


def test_archive_gaps():
    cr = [{"ts": 0}, {"ts": 3600}, {"ts": 3600 * 5}]
    assert archive_gaps(cr, 0, 3600 * 5) == [(3600, 18000), (18000, 3600 * 5 + 48 * 3600)]
