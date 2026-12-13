"""Flag B / funding chain — checked against the registered rules (research/PREREG_flags_2026-12.md v1.2.1)."""
import json, time
from src.bot.telegram_bot import render_card
from src.funding import CreatorIndex, funded_wallets, funder_facts, sol_transfers, first_funder

T = 1_000_000


def tx(src, dst, ts, lam=1_000_000, program="system"):
    return {"blockTime": ts, "meta": {"err": None, "innerInstructions": []},
            "transaction": {"message": {"accountKeys": [src], "instructions": [
                {"program": program, "parsed": {"type": "transfer", "info": {"source": src, "destination": dst, "lamports": lam}}}]}}}


def other(wallet, ts):
    """A tx touching `wallet` that is not a plain SOL transfer (swap etc.)."""
    return {"blockTime": ts, "meta": {"err": None}, "transaction": {"message": {"accountKeys": [wallet], "instructions": []}}}


class Chain:
    """Fake RPC: txs per wallet; honours since/until/sort/cap like getTransactionsForAddress."""
    def __init__(self, txs):
        self.by = {}
        for t in txs:
            ws = {k for k in (t["transaction"]["message"]["accountKeys"])}
            for ix in t["transaction"]["message"]["instructions"]:
                info = ix["parsed"]["info"]; ws |= {info["source"], info["destination"]}
            for w in ws: self.by.setdefault(w, []).append(t)
    def _gtfa_pages(self, a, since, until, sort, cap):
        xs = [t for t in self.by.get(a, []) if (since is None or t["blockTime"] >= since) and (until is None or t["blockTime"] <= until)]
        xs.sort(key=lambda t: t["blockTime"], reverse=(sort == "desc"))
        return iter(xs[:cap])


def make_index(tmp_path, rows, grads):
    (tmp_path / "creations").mkdir(); (tmp_path / "graduations").mkdir()
    day = time.strftime("%Y-%m-%d", time.gmtime())
    (tmp_path / "creations" / f"{day}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "graduations" / f"{day}.jsonl").write_text("".join(json.dumps(g) + "\n" for g in grads))
    return CreatorIndex(tmp_path, clock=lambda: time.time()).refresh()


def test_sol_transfers_only_system_program():
    assert list(sol_transfers(tx("F", "A", 1))) == [("F", "A", 1_000_000)]
    assert list(sol_transfers(tx("F", "A", 1, program="spl-token"))) == []


def test_first_funder_is_earliest_and_respects_as_of():
    h = Chain([tx("X", "W", T - 50), tx("Y", "W", T - 100), tx("Z", "W2", T + 10)])
    assert first_funder(h, "W", T) == "Y"
    assert first_funder(h, "W2", T) is None              # only transfer is after T: look-ahead ignored


def test_index_incremental_and_time_filters(tmp_path):
    idx = make_index(tmp_path, [{"mint": "m1pump", "creator": "A", "ts": T - 100}], [])
    f = tmp_path / "creations" / (time.strftime("%Y-%m-%d", time.gmtime()) + ".jsonl")
    with open(f, "a") as fh: fh.write(json.dumps({"mint": "m2pump", "creator": "A", "ts": T + 100}) + '\n{"mint": "m3p')
    idx.refresh()
    assert set(idx.tokens_of("A")) == {"m1pump", "m2pump"} and set(idx.tokens_of("A", before=T)) == {"m1pump"}
    with open(f, "a") as fh: fh.write('ump", "creator": "B", "ts": 5}\n')
    idx.refresh()
    assert idx.tokens_of("B") == {"m3pump": 5} and len(idx) == 3


def test_two_single_use_hops_and_hidden_origin(tmp_path):
    # creator C <- H1 <- H2, H2 got SOL only by a swap: chain 2 (cond 1) and hidden (cond 2)
    idx = make_index(tmp_path, [], [])
    h = Chain([other("H2", T - 2400), tx("H2", "H1", T - 1800), tx("H1", "C", T - 600)])
    ff = funder_facts(h, idx, "C", T)
    assert ff["chain"] == 2 and ff["chain_age_min"] == 40 and ff["origin"] == "hidden"
    assert ff["cond_chain"] and ff["cond_hidden"] and not ff["cond_serial"] and ff["flag_b"]
    card = render_card({"mint": "X" * 40 + "pump", "age_min": 3, **ff}, "en", False)
    assert "⚠️ 🔗 Creator's SOL came through 2 single-use wallets created 40 min before launch, and the original source is hidden" in card


def test_hidden_at_creator_itself(tmp_path):
    # creator has no plain SOL transfer at all -> top wallet = creator, no funder -> Flag B (cond 2)
    idx = make_index(tmp_path, [], [])
    h = Chain([other("C", T - 300)])
    ff = funder_facts(h, idx, "C", T)
    assert ff["chain"] == 0 and ff["cond_hidden"] and ff["flag_b"]
    assert "⚠️ 🔗 Creator's wallet got no plain SOL transfer before launch" in render_card({"mint": "X" * 40 + "pump", "age_min": 1, **ff}, "en", False)


def test_serial_source_counts_only_before_T(tmp_path):
    rows = [{"mint": f"s{i}pump", "creator": "S1", "ts": T - 1000 - i} for i in range(5)] + \
           [{"mint": "late_pump", "creator": "S1", "ts": T + 50}]                       # after T: ignored
    hub_old = T - 3 * 86400                                                             # hub is not fresh
    txs = [other("HUB", hub_old), tx("HUB", "C", T - 600), tx("HUB", "S1", T - 5000), tx("HUB", "Z", T - 4000)]
    h = Chain(txs)
    ff = funder_facts(h, make_index(tmp_path, rows, []), "C", T)
    assert ff["chain"] == 0 and ff["origin"] == "hub" and ff["sib_creators"] == 1 and ff["sib_tokens"] == 5
    assert ff["cond_serial"] and ff["flag_b"]


def test_sibling_graduation_after_T_does_not_clear_serial(tmp_path, monkeypatch):
    rows = [{"mint": f"s{i}pump", "creator": "S1", "ts": T - 1000 - i} for i in range(5)]
    grads = [{"mint": "s0pump", "ts": T + 3600}]                                         # graduated after T
    h = Chain([other("HUB", T - 3 * 86400), tx("HUB", "C", T - 600), tx("HUB", "S1", T - 5000), tx("HUB", "Z", T - 4000)])
    ff = funder_facts(h, make_index(tmp_path, rows, grads), "C", T)
    assert ff["sib_grad"] == 0 and ff["cond_serial"]


def test_sibling_graduation_before_T_clears_serial(tmp_path):
    rows = [{"mint": f"s{i}pump", "creator": "S1", "ts": T - 1000 - i} for i in range(5)]
    grads = [{"mint": "s0pump", "ts": T - 100}]
    h = Chain([other("HUB", T - 3 * 86400), tx("HUB", "C", T - 600), tx("HUB", "S1", T - 5000), tx("HUB", "Z", T - 4000)])
    ff = funder_facts(h, make_index(tmp_path, rows, grads), "C", T)
    assert ff["sib_grad"] == 1 and not ff["cond_serial"] and not ff["flag_b"]


def test_transfers_after_T_are_ignored(tmp_path):
    # H1 looks single-use at T; it pays many wallets only after T -> still single-use, chain counts it
    idx = make_index(tmp_path, [], [])
    txs = [other("H2", T - 2400), tx("H2", "H1", T - 1800), tx("H1", "C", T - 600)] + \
          [tx("H1", f"late{i}", T + 100 + i) for i in range(10)]
    assert funder_facts(Chain(txs), idx, "C", T)["chain"] == 2


def test_busy_source_and_old_creator(tmp_path):
    idx = make_index(tmp_path, [], [])
    txs = [other("EX", T - 30 * 86400), tx("EX", "C", T - 600)] + [tx("EX", f"w{i}", T - 1000 - i) for i in range(250)]
    ff = funder_facts(Chain(txs), idx, "C", T)
    assert ff["funder_busy"] and ff["origin"] == "busy" and not ff["flag_b"]
    assert "exchange or service" in render_card({"mint": "X" * 40 + "pump", "age_min": 1, **ff}, "en", False)
    old = Chain([other("C", T - 3 * 86400), tx("F", "C", T - 600)])
    assert funder_facts(old, idx, "C", T) is None


def test_max_three_hops(tmp_path):
    idx = make_index(tmp_path, [], [])
    txs = [other("H4", T - 900), tx("H4", "H3", T - 800), tx("H3", "H2", T - 700), tx("H2", "H1", T - 600), tx("H1", "C", T - 500)]
    ff = funder_facts(Chain(txs), idx, "C", T)
    assert ff["chain"] == 3 and ff["origin"] == "hub" and ff["flag_b"]      # stops at 3; H4 is the source
