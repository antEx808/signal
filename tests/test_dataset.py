import json, random, time
from pathlib import Path

from src.study import dataset as ds
from src.study.flags_report import run as report_run
from src.study import accuracy as acc
from tests.test_flagb import write

H0 = 1_800_000_000 // 3600 * 3600


def mint(i, rng):
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    return "".join(rng.choice(alphabet) for _ in range(40)) + "pump"


def archive(root, seed=4):
    rng = random.Random(seed)
    creators = ["".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ123456789") for _ in range(44)) for _ in range(60)]
    rows, grads, flagb = [], [], []
    for i in range(6000):
        t = H0 + i * 60                                   # one launch per minute for 100 h: no inner gaps
        c = creators[rng.randrange(0, 60)] if rng.random() < 0.5 else creators[0]
        m = mint(i, rng)
        rows.append({"mint": m, "creator": c, "ts": t})
        if rng.random() < 0.03: grads.append({"mint": m, "ts": t + rng.randrange(60, 40 * 3600)})
        if i % 10 == 0:
            ok = i % 200 != 0
            flagb.append({"mint": m, "T": t, "creator": c, "hour": t // 3600 * 3600, "ts": t, "ok": ok,
                          "computed_at": t + 4000, "delay_s": 4000,
                          "result": {"flag_b": rng.random() < 0.2} if ok else None})
    rows.append(dict(rows[5], ts=rows[5]["ts"] + 7200))     # archive repeat of a mint, later
    write(root, "creations", rows); write(root, "graduations", grads); write(root, "flagb", flagb)
    return rows, grads


def test_export_flag_a_matches_registered_report(tmp_path):
    arc, out = tmp_path / "arc", tmp_path / "out"
    archive(arc)
    start, as_of = H0, H0 + 6000 * 60 + 3 * 86400
    man = ds.export(arc, out, start, as_of, code_commit="abc")
    full = [json.loads(l) for f in sorted((out / "calls").glob("*.jsonl")) for l in f.open() if '"full"' in l]
    assert len(full) == 6000 and len({r["mint"] for r in full}) == 6000          # repeat not duplicated
    end = H0 + 40 * 3600                                       # outcome windows stay inside the archive
    rep = report_run(arc, start, end, n_boot=50)
    in_gap = lambda t: any(a < t + ds.H48 and b > t for a, b in rep["gaps"])   # the report's own exclusion
    kept = [r for r in full if r["T"] < end and not in_gap(r["T"])]
    assert len(kept) == rep["flag_a"]["n"] and len(kept) > 1000
    assert sum(r["flags"]["A"] for r in kept) == rep["flag_a"]["n_flagged"] > 0
    assert man["schema_version"] == "1.0.0" and man["code_commit"] == "abc"
    v = ds.validate(out)
    assert v["errors"] == [] and v["rows"] > 6000
    # the exported folder feeds the accuracy recompute directly
    r = acc.compute(out, as_of, n_boot=50)
    assert next(e for e in r["confirmatory"] if e["population"] == "full" and e["window"] == "all")["main"]["n"] > 0


def test_validate_catches_bad_rows_and_tampering(tmp_path):
    arc, out = tmp_path / "arc", tmp_path / "out"
    archive(arc)
    ds.export(arc, out, H0, H0 + 6000 * 60 + 3 * 86400)
    f = sorted((out / "calls").glob("*.jsonl"))[0]
    with f.open("a") as fh: fh.write(json.dumps({"pop": "x", "mint": "short", "creator": "c", "T": True, "flags": {}, "check": "ok", "extra": 1}) + "\n")
    errs = ds.validate(out)["errors"]
    joined = " ".join(errs)
    assert "not in" in joined and "length" in joined and "type bool" in joined and "unexpected field extra" in joined
    assert any("sha256 mismatch" in e for e in errs)


def test_golden_export_unchanged(tmp_path):
    """Any change in export output must be deliberate: regenerate tests/golden/dataset_seed4.json and explain why."""
    golden = json.loads((Path(__file__).parent / "golden" / "dataset_seed4.json").read_text())
    archive(tmp_path / "a", seed=golden["seed"])
    m = ds.export(tmp_path / "a", tmp_path / "o", H0, H0 + 6000 * 60 + 3 * 86400, code_commit="golden")
    assert m["files"] == golden["files"]


def test_schemas_use_only_supported_keywords():
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "properties":
                    for sub in v.values(): yield from walk(sub)
                else:
                    yield k; yield from walk(v)
        elif isinstance(x, list):
            for v in x: yield from walk(v)
    sch = Path(__file__).resolve().parents[1] / "dataset" / "schema"
    used = {k for f in sch.glob("*.json") for k in walk(json.loads(f.read_text()))}
    assert used <= ds.SUPPORTED_KEYWORDS, used - ds.SUPPORTED_KEYWORDS


def test_snapshot_boundary_and_manifest(tmp_path):
    archive(tmp_path / "a")
    as_of = H0 + 30 * 3600 + 1800                     # mid-day cut
    m = ds.export(tmp_path / "a", tmp_path / "o", H0, as_of)
    rows = [json.loads(l) for f in (tmp_path / "o" / "calls").glob("*.jsonl") for l in f.open()]
    assert max(r["T"] for r in rows) <= as_of and m["events_after_as_of_dropped"] > 0
    assert m["snapshot_id"].startswith(time.strftime("%Y-%m-%dT%H%MZ", time.gmtime(as_of)))
    assert ds.validate(tmp_path / "o")["errors"] == []
    bad = json.loads((tmp_path / "o" / "dataset.json").read_text()); bad["snapshot_id"] = "nope"
    (tmp_path / "o" / "dataset.json").write_text(json.dumps(bad))
    assert any("does not match" in e for e in ds.validate(tmp_path / "o")["errors"])


def test_corrections_do_not_change_snapshot_id(tmp_path):
    archive(tmp_path / "a")
    m = ds.export(tmp_path / "a", tmp_path / "o", H0, H0 + 40 * 3600)
    (tmp_path / "o" / "corrections.json").write_text('[{"date":"2027-01-05"}]')
    again = json.loads((tmp_path / "o" / "dataset.json").read_text())
    assert again["snapshot_id"] == m["snapshot_id"] and "corrections.json" not in again["files"]
    assert len(m["snapshot_id"].split("-")[-1]) == 16
    assert ds.snapshot_hash({"b": "1", "a": "2"}) == ds.snapshot_hash({"a": "2", "b": "1"})
