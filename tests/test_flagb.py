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
    r = run(tmp_path, base, base + 3600, n_boot=200, amendment_at=0)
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
    r = run(tmp_path, base, base + 3600 * 3, n_boot=100, amendment_at=0)
    assert r["flag_a"]["n_flagged"] == 0
    assert r["flag_b"]["n"] == 1 and r["dedup"]["duplicate_sample_rows"] == 2
    assert r["dedup"]["duplicate_creation_rows"] == 3


def test_index_keeps_earliest_ts(tmp_path):
    write(tmp_path, "creations", [{"mint": "zpump", "creator": "Z", "ts": H0 + 500},
                                  {"mint": "zpump", "creator": "Z", "ts": H0 + 5}])
    idx = CreatorIndex(tmp_path, clock=lambda: H0).refresh()
    assert idx.tokens_of("Z") == {"zpump": H0 + 5}


def test_report_extends_period_by_gaps_and_sets_read_date(tmp_path):
    from src.study.flags_report import extended_end, READ_BUFFER
    base = H0
    # creations every 30 min, except a 5-hour hole: the period is extended by the hole minus nothing (sum of gaps > 2 h)
    ts = [base + 1800 * i for i in range(0, 20)] + [base + 1800 * 19 + 5 * 3600 + 1800 * i for i in range(0, 40)]
    rows = [{"mint": f"m{i}pump", "creator": f"C{i}", "ts": t} for i, t in enumerate(ts)]
    end = base + 24 * 3600
    ext, extra = extended_end(rows, base, end)
    assert extra == 5 * 3600 and ext == end + 5 * 3600
    write(tmp_path, "creations", rows)
    write(tmp_path, "graduations", [])
    r = run(tmp_path, base, end, n_boot=50, amendment_at=0, now=ext + READ_BUFFER - 1)
    assert r["read_date"] == ext + READ_BUFFER and r["read_early"] is True and r["extension_s"] == 5 * 3600


def test_report_flag_b_exclusions_in_order_and_a_or_b(tmp_path):
    from src.study.flags_report import outage_hours
    base = H0
    rows = [{"mint": f"x{i}pump", "creator": f"X{i}", "ts": base + 600 * i} for i in range(0, 6 * 60)]   # 60 h, no archive gaps
    write(tmp_path, "creations", rows)
    write(tmp_path, "graduations", [])
    res = lambda f: {"flag_b": f, "cond_chain": f, "cond_hidden": False, "cond_serial": False}
    sample = []
    # hour 0: computed before the amendment -> pre-amendment, not test data
    sample.append({"mint": "x0pump", "T": base, "creator": "X0", "hour": base, "ok": True, "computed_at": base + 10, "result": res(True)})
    # hour 1: one failed check of two -> 50% failed: a data-quality hour
    sample.append({"mint": "x6pump", "T": base + 3600, "creator": "X6", "hour": base + 3600, "ok": False, "computed_at": base + 9000, "result": None})
    sample.append({"mint": "x7pump", "T": base + 4200, "creator": "X7", "hour": base + 3600, "ok": True, "computed_at": base + 9000, "result": res(False)})
    write(tmp_path, "flagb", [{**s_, "ts": s_["T"], "delay_s": 60} for s_ in sample])
    r = run(tmp_path, base, base + 6 * 3600, n_boot=50, amendment_at=base + 1000)
    b = r["flag_b"]
    assert b["pre_amendment_rows"] == 1 and b["failed"] == 1 and b["n"] == 1
    assert b["hours_failed_over_5pct"] == [base + 3600]
    assert r["a_or_b"]["tested"] is False and r["a_or_b"]["n"] == 1
    # outage: 6 consecutive skipped hours form an outage, 5 do not
    hrs = [{"hour": base + 3600 * k, "skipped": "outside_rpc_window"} for k in range(6)]
    assert outage_hours(hrs, []) == {base + 3600 * k for k in range(6)}
    assert outage_hours(hrs[:5], []) == set()
