import json
from src.bot.telegram_bot import render_card
from src.funding import CreatorIndex, funded_wallets, funder_facts, sol_transfers


def tx(src, dst, lam=1_000_000, ts=100):
    return {"blockTime": ts, "meta": {"err": None, "innerInstructions": []},
            "transaction": {"message": {"accountKeys": [src],
                            "instructions": [{"parsed": {"type": "transfer", "info": {"source": src, "destination": dst, "lamports": lam}}}]}}}


class H:
    def __init__(self, funder_of, outgoing):
        self.funder_of, self.outgoing = funder_of, outgoing
    def _find_first_funder(self, w, limit=20): return self.funder_of.get(w), 1
    def _gtfa_pages(self, a, since, until, sort, cap): return iter(self.outgoing.get(a, [])[:cap])


def make_index(tmp_path, rows, grads):
    (tmp_path / "creations").mkdir(); (tmp_path / "graduations").mkdir()
    import time
    day = time.strftime("%Y-%m-%d", time.gmtime())
    (tmp_path / "creations" / f"{day}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "graduations" / f"{day}.jsonl").write_text("".join(json.dumps({"mint": m, "ts": 1}) + "\n" for m in grads))
    return CreatorIndex(tmp_path).refresh()


def test_sol_transfers_and_funded_wallets():
    assert list(sol_transfers(tx("F", "A"))) == [("F", "A", 1_000_000)]
    h = H({}, {"F": [tx("F", "A"), tx("F", "B"), tx("X", "F")]})
    assert funded_wallets(h, "F", 0, 10) == ({"A", "B"}, False)


def test_index_incremental_and_half_lines(tmp_path):
    idx = make_index(tmp_path, [{"mint": "m1pump", "creator": "A"}], [])
    import time
    f = tmp_path / "creations" / (time.strftime("%Y-%m-%d", time.gmtime()) + ".jsonl")
    with open(f, "a") as fh: fh.write('{"mint": "m2pump", "creator": "A"}\n{"mint": "m3p')
    idx.refresh()
    assert idx.tokens_of("A") == {"m1pump", "m2pump"}
    with open(f, "a") as fh: fh.write('ump", "creator": "B"}\n')
    idx.refresh()
    assert idx.tokens_of("B") == {"m3pump"} and len(idx) == 3


def test_funder_facts_siblings_and_card(tmp_path):
    rows = [{"mint": f"s{i}pump", "creator": "S1" if i < 4 else "S2"} for i in range(7)] + [{"mint": "me_pump", "creator": "C"}]
    idx = make_index(tmp_path, rows, ["s6pump"])
    h = H({"C": "F"}, {"F": [tx("F", "C"), tx("F", "S1"), tx("F", "S2"), tx("F", "Nobody")]})
    ff = funder_facts(h, idx, "C", 10**6)
    assert ff == {"funder_busy": False, "sib_creators": 2, "sib_tokens": 7, "sib_grad": 1}
    base = {"mint": "X" * 40 + "pump", "age_min": 3}
    assert "also funded 2 other creators: 7 tokens, 1 graduated" in render_card({**base, **ff}, "en", False)
    ff0 = dict(ff, sib_grad=0)
    assert "⚠️ 🔗" in render_card({**base, **ff0}, "en", False)
    assert "пополнил ещё 2 создателей: 7 токенов, на биржу вышли 0" in render_card({**base, **ff0}, "ru", False)


def test_funder_busy_and_unknown(tmp_path):
    idx = make_index(tmp_path, [], [])
    busy = H({"C": "EX"}, {"EX": [tx("EX", f"w{i}") for i in range(250)]})
    assert funder_facts(busy, idx, "C", 10**6) == {"funder_busy": True}
    assert funder_facts(H({}, {}), idx, "C", 10**6) is None
    assert "exchange or service" in render_card({"mint": "X" * 40 + "pump", "age_min": 1, "funder_busy": True}, "en", False)
