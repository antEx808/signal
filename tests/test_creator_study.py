from src.study.creator_rep import groups_for, summarize

def test_reputation_uses_only_past_outcomes():
    cr = [{"mint": "a1", "ts": 100, "creator": "A"}, {"mint": "a2", "ts": 200, "creator": "A"},
          {"mint": "a3", "ts": 300, "creator": "A"}, {"mint": "b1", "ts": 250, "creator": "B"}]
    grads = {"a1": 250, "a3": 310}           # a1 graduated at 250: unknown when a2 was created (200), known for a3 (300)
    rows = {r["mint"]: r for r in groups_for(cr, grads, 0, 150, 1000)}
    assert "a1" not in rows                                   # before test window: history only
    assert rows["a2"]["group"] == "other" and rows["a2"]["prior_g"] == 0
    assert rows["a3"]["group"] == "proven" and rows["a3"]["y"] and rows["a3"]["secs_to_grad"] == 10
    assert rows["b1"]["group"] == "new" and not rows["b1"]["y"]

def test_serial_fail_and_summary():
    cr = [{"mint": f"s{i}", "ts": i, "creator": "S"} for i in range(5)]
    cr += [{"mint": f"p{i}", "ts": 10 + i, "creator": f"P{i % 3}"} for i in range(30)]
    grads = {f"p{i}": 10 + i + 1 for i in range(30) if i < 6}     # early P tokens graduate 1 s after creation
    rows = groups_for(cr, grads, 0, 3, 10_000)
    assert {r["group"] for r in rows if r["creator"] == "S"} == {"serial_fail"}
    s = summarize(rows, resamples=200)
    assert s["n_test"] == len(rows) and 0 < s["base_rate"] < 1
    assert s["groups"]["proven"]["n"] > 0 and "lift_ci95" in s["groups"]["proven"]
    assert isinstance(s["primary_pass"], bool)
    assert s["groups"]["proven"]["graduated"] == 3 and s["groups"]["proven"]["instant_share_of_grads"] == 1.0
