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


def test_archive_repeats_never_duplicate_or_shift_T(tmp_path):
    # m0 appears in hour 0 and again (repeat) in hour 1; m1 appears twice inside hour 0
    rows = [{"mint": "m0pump", "creator": "A", "ts": H0 + 10}, {"mint": "m1pump", "creator": "B", "ts": H0 + 20},
            {"mint": "m1pump", "creator": "B", "ts": H0 + 900}, {"mint": "m0pump", "creator": "A", "ts": H0 + 3600 + 50},
            {"mint": "m2pump", "creator": "C", "ts": H0 + 3600 + 60}]
    write(tmp_path, "creations", rows)
    h = Chain([other(c, H0 - 300) for c in "ABC"])
    col = FlagBCollector(tmp_path, h, CreatorIndex(tmp_path, clock=lambda: H0).refresh(), per_hour=5,
                         since=H0, clock=lambda: H0 + 2 * 3600 + 700, log=lambda m: None)
    col.cycle()
    got = [json.loads(l) for f in (tmp_path / "flagb").glob("2*.jsonl") for l in f.open()]
    mints = [r["mint"] for r in got]
    assert sorted(mints) == ["m0pump", "m1pump", "m2pump"]            # each exactly once
    t = {r["mint"]: r["T"] for r in got}
    assert t["m0pump"] == H0 + 10 and t["m1pump"] == H0 + 20          # earliest appearance, never the repeat
    assert all("seen" not in v for v in col.state["hours"].values())   # state stays small


def test_late_archive_rows_during_retry_do_not_repeat(tmp_path):
    # hour starts with x1 failing (retry), then the archive gains a lower-score token before resume
    write(tmp_path, "creations", [{"mint": "x1pump", "creator": "C1", "ts": H0 + 10},
                                  {"mint": "x2pump", "creator": "C2", "ts": H0 + 20}])
    calls = {"n": 0}
    good = Chain([other("C1", H0 - 300), other("C2", H0 - 300), other("C3", H0 - 300)])
    class Flaky:
        def __getattr__(self, name):
            calls["n"] += 1
            if calls["n"] == 2: raise TimeoutError("blip")     # fail on the second token only once
            return getattr(good, name)
    now = {"t": H0 + 3600 + 700}
    col = FlagBCollector(tmp_path, Flaky(), CreatorIndex(tmp_path, clock=lambda: H0).refresh(), since=H0,
                         clock=lambda: now["t"], log=lambda m: None)
    col.cycle()
    # a late row lands in the same hour
    write(tmp_path, "creations", [{"mint": "x0late_pump", "creator": "C3", "ts": H0 + 30}])
    col.index.refresh(); col.cycle()
    got = [json.loads(l)["mint"] for l in next((tmp_path / "flagb").glob("2*.jsonl")).open()]
    assert len(got) == len(set(got))


def test_resume_from_old_position_state(tmp_path):
    write(tmp_path, "creations", [{"mint": f"r{i}pump", "creator": f"R{i}", "ts": H0 + i} for i in range(4)])
    order = sorted((f"r{i}pump" for i in range(4)), key=score)
    (tmp_path / "flagb").mkdir(parents=True)
    # old version wrote the first token and saved pos=1, then a restart happens
    first = order[0]
    write(tmp_path, "flagb", [{"mint": first, "T": H0, "creator": "x", "hour": H0, "ts": H0, "ok": True}])
    (tmp_path / "flagb" / "state.json").write_text(json.dumps({"since": H0, "hours": {str(H0): {
        "pos": 1, "selected": 1, "failed": 0, "inelig_prior": 0, "inelig_old": 0, "attempts": 0, "done": False}}}))
    h = Chain([other(f"R{i}", H0 - 300) for i in range(4)])
    col = FlagBCollector(tmp_path, h, CreatorIndex(tmp_path, clock=lambda: H0).refresh(), per_hour=10,
                         clock=lambda: H0 + 3600 + 700, log=lambda m: None)
    col.cycle()
    got = [json.loads(l)["mint"] for f in (tmp_path / "flagb").glob("2*.jsonl") for l in f.open()]
    assert sorted(got) == sorted(order) and len(got) == 4


def test_report_dedups_creations_and_sample(tmp_path):
    base = H0
    # serial creator S: ONE prior token repeated 3 times must not make Flag A fire
    rows = [{"mint": "old0pump", "creator": "S", "ts": base - 3600 * k} for k in (3, 2, 1)]
    rows += [{"mint": "testpump", "creator": "S", "ts": base}, {"mint": "testpump", "creator": "S", "ts": base + 4000}]
    rows += [{"mint": f"fill{i}pump", "creator": f"F{i}", "ts": base + 1800 * i} for i in range(1, 100)]
    write(tmp_path, "creations", rows)
    write(tmp_path, "graduations", [{"mint": "fill1pump", "ts": base + 2000}])
    res = {"flag_b": True, "cond_chain": True, "cond_hidden": False, "cond_serial": False}
    sample = [{"mint": "testpump", "T": base, "creator": "S", "hour": base, "ok": True, "computed_at": base + 100, "result": res},
              {"mint": "testpump", "T": base, "creator": "S", "hour": base, "ok": True, "computed_at": base + 200, "result": res},
              {"mint": "testpump", "T": base + 4000, "creator": "S", "hour": base + 3600, "ok": True, "computed_at": base + 300, "result": res}]
    write(tmp_path, "flagb", [{**r, "ts": r["T"], "delay_s": 60} for r in sample])
    r = run(tmp_path, base, base + 3600 * 3, n_boot=100)
    assert r["flag_a"]["n_flagged"] == 0
    assert r["flag_b"]["n"] == 1 and r["dedup"]["duplicate_sample_rows"] == 2
    assert r["dedup"]["duplicate_creation_rows"] == 3


def test_index_keeps_earliest_ts(tmp_path):
    write(tmp_path, "creations", [{"mint": "zpump", "creator": "Z", "ts": H0 + 500},
                                  {"mint": "zpump", "creator": "Z", "ts": H0 + 5}])
    idx = CreatorIndex(tmp_path, clock=lambda: H0).refresh()
    assert idx.tokens_of("Z") == {"zpump": H0 + 5}


def test_index_prunes_old_entries_and_matches_fresh_load(tmp_path):
    day = 86400
    rows = [{"mint": f"old{i}pump", "creator": "O", "ts": H0 + i} for i in range(5)]
    rows += [{"mint": "newpump", "creator": "N", "ts": H0 + 9 * day}]
    write(tmp_path, "creations", rows)
    write(tmp_path, "graduations", [{"mint": "old0pump", "ts": H0 + 10}, {"mint": "newpump", "ts": H0 + 9 * day + 5}])
    now = {"t": H0 + 100}
    idx = CreatorIndex(tmp_path, days=7, clock=lambda: now["t"]).refresh()
    assert len(idx.tokens_of("O")) == 5 and idx.graduated("old0pump")
    now["t"] = H0 + 9 * day + 60                 # 9 days later the old launches leave the window
    idx.refresh()
    assert idx.tokens_of("O") == {} and "O" not in idx.by_creator and not idx.graduated("old0pump")
    assert idx.tokens_of("N") == {"newpump": H0 + 9 * day} and idx.graduated("newpump")
    fresh = CreatorIndex(tmp_path, days=7, clock=lambda: now["t"]).refresh()
    assert fresh.by_creator == idx.by_creator and fresh.grads == idx.grads   # restart == long run


def test_index_guards(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        CreatorIndex(tmp_path, days=2)
    write(tmp_path, "creations", [{"mint": "apump", "creator": "A", "ts": H0}])
    idx = CreatorIndex(tmp_path, clock=lambda: H0).refresh()
    got = idx.tokens_of("A"); got["bpump"] = 1
    assert idx.tokens_of("A") == {"apump": H0}          # callers get a copy
