from pathlib import Path
from src.catalog.build_catalog import classify, discover_graduations, to_snapshots
CFG = {"winner_definition": {"min_peak_multiple": 3.0, "min_day7_peak_retention": 0.4, "min_peak_liquidity_usd": 50000.0, "min_24h_volume_usd": 100000.0},
       "loser_control_definition": {"max_drawdown_from_peak": 0.8, "pool_age_window_hours": 2.0, "max_initial_liquidity_ratio": 2.0}}   # v1.6 rule (kept as a library function)

def row(mint, ts, mult, ret, liq=1e5, vol=2e5, il=2e4):
    return {"mint": mint, "grad_ts": ts, "created_ts": ts - 3000, "m": {"peak_mult": mult, "ret7": ret, "peak_liq": liq, "vol": vol,
            "init_liq": il, "peak": 1.0, "day7": ret, "open0": 1 / mult}}

def test_classify():
    rows = [row("Wpump", 1000, 5, 0.5), row("Lpump", 2000, 2, 0.1), row("Farpump", 100000, 2, 0.1),
            row("Smallpump", 1500, 5, 0.5, liq=1e3), row("Midpump", 1200, 2, 0.5)]
    w, l = classify(rows, CFG)
    assert [r["mint"] for r in w] == ["Wpump"]
    assert [r["mint"] for r in l] == ["Lpump"]          # far in time, mid drawdown and low-liq winner excluded
    s = to_snapshots(w, l)
    assert s[0]["is_winner"] and s[1]["is_control_loser"] and s[0]["pool_address"] == "Wpump"

def test_discover_parses_mints():
    class H:
        def _gtfa_pages(self, *a, **k):
            yield {"blockTime": 5, "meta": {"logMessages": ["Program log: Instruction: MigrateV2"], "postTokenBalances": [{"mint": "So11111111111111111111111111111111111111112"}, {"mint": "AAApump"}]}}
            yield {"blockTime": 6, "meta": {"logMessages": ["Program log: Instruction: MigrateV2"], "postTokenBalances": [{"mint": "AAApump"}, {"mint": "USDCnotpumpfun"}]}}
    assert discover_graduations(H(), 0, 10) == {"AAApump": 5}

def test_discover_skips_non_migration():
    class H:
        def _gtfa_pages(self, *a, **k):
            yield {"blockTime": 5, "meta": {"logMessages": ["Program log: Instruction: Transfer"], "postTokenBalances": [{"mint": "BBBpump"}]}}
    assert discover_graduations(H(), 0, 10) == {}


def test_graduation_catalog_with_fakes(tmp_path):
    import json
    from src.catalog import graduation_catalog as G
    class H:
        sol_price_provider = staticmethod(lambda ts: 50.0)
        def _gtfa_pages(self, addr, since, until, sort, n, full=True):
            if addr == G.DEFAULT_MIGRATION_ACCOUNT:
                if until < 1000: yield {"blockTime": 500, "meta": {"logMessages": ["Instruction: MigrateV2"], "postTokenBalances": [{"mint": "WINpump"}]}}
                else: yield {"blockTime": 1500, "meta": {"logMessages": ["Instruction: MigrateV2"], "postTokenBalances": [{"mint": "LATEpump"}]}}
            elif addr == G.PUMP_MINT_AUTHORITY:
                for m in ["LATEpump", "LOSEpump"]:
                    yield {"blockTime": 100, "transaction": {"message": {"accountKeys": [{"pubkey": "payer", "signer": True}, {"pubkey": m, "signer": True}]}}, "meta": {}}
            else:
                yield {"blockTime": 10, "meta": {"logMessages": ["Instruction: Transfer"]}}     # unrelated older tx
                yield {"blockTime": 90, "meta": {"logMessages": ["Program log: Instruction: CreateV2"]}}
    cfg = {"loser_control_definition": {"creation_window_sec": 60, "losers_per_winner": 1}}
    out = tmp_path / "p.json"
    r = G.build_graduation_catalog(H(), cfg, 0, 999, 2000, str(out), sample=10, log=lambda m: None)
    s = json.loads(out.read_text())
    assert r["winners"] == 1 and r["losers"] == 1
    assert s[1]["token_mint"] == "LOSEpump"                 # LATEpump graduated later -> never a loser
    assert abs(s[0]["peak_price"] - G.GRAD_PRICE_SOL * 50.0) < 1e-12 and s[1]["peak_price"] is None


def test_created_ts_skips_unrelated_older_tx():
    from src.catalog.build_catalog import token_created_ts
    class H:
        def _gtfa_pages(self, *a, **k):
            yield {"blockTime": 5, "meta": {"logMessages": ["Instruction: Transfer"]}}
            yield {"blockTime": 77, "meta": {"logMessages": ["Program log: Instruction: CreateV2"]}}
    assert token_created_ts(H(), "M") == 77
    class N:
        def _gtfa_pages(self, *a, **k):
            yield {"blockTime": 5, "meta": {"logMessages": ["Instruction: Buy"]}}
    assert token_created_ts(N(), "M") is None
