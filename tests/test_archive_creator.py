"""v1.10: creator exclusion and the own archive collector."""
import json
from pathlib import Path
from types import SimpleNamespace
from src.adapters.helius_rpc import HeliusRpcClient
from src.adapters.protocol import FundingInfo
from src.archive.collector import Archive
from src.catalog.build_catalog import DEFAULT_MIGRATION_ACCOUNT
from src.catalog.graduation_catalog import PUMP_MINT_AUTHORITY
from src.config import load_config
from src.schemas import Trade

CFG = load_config()

def create_tx(mint, creator, ts, sig):
    return {"blockTime": ts, "transaction": {"signatures": [sig], "message": {"accountKeys": [
        {"pubkey": creator, "signer": True}, {"pubkey": mint, "signer": True}, {"pubkey": PUMP_MINT_AUTHORITY}]}},
        "meta": {"logMessages": ["Program log: Instruction: CreateV2"], "postTokenBalances": []}}

def migrate_tx(mint, ts, sig):
    return {"blockTime": ts, "transaction": {"signatures": [sig], "message": {"accountKeys": []}},
            "meta": {"logMessages": ["Program log: Instruction: MigrateV2"], "postTokenBalances": [{"mint": mint, "owner": "x"}]}}

def test_creator_of():
    assert HeliusRpcClient.creator_of([migrate_tx("Apump", 1, "s"), create_tx("Apump", "Dev", 2, "c")]) == "Dev"
    ata = {"meta": {"logMessages": ["Program log: Instruction: CreateIdempotent"]}, "transaction": {"message": {"accountKeys": [{"pubkey": "U"}]}}}
    assert HeliusRpcClient.creator_of([ata]) is None

# ---------------- pipeline ----------------
class FakeTx:
    def __init__(self, trades, creators): self.trades, self.creators = trades, creators
    def get_pool_early_trades(self, pool, max_tx, max_win): return self.trades[pool.token_mint]
    def pool_creator(self, pool): return self.creators.get(pool.token_mint)
    def get_wallet_window_trades(self, w, a, b): return []
    def get_wallet_funding_info(self, w, d): return FundingInfo(None, None, None)

# ---------------- archive ----------------
class FakeHelius:
    def __init__(self): self.txs, self.early_calls = {}, []
    def _gtfa_pages(self, account, since=None, until=None, sort="asc", limit=1000, full=True):
        out = [t for t in self.txs.get(account, []) if (since is None or t["blockTime"] >= since) and (until is None or t["blockTime"] <= until)]
        return sorted(out, key=lambda t: t["blockTime"])[:limit]
    creator_of = staticmethod(HeliusRpcClient.creator_of)
    def get_pool_early_trades(self, pool, max_tx, max_win):
        self.early_calls.append(pool.token_mint)
        return [Trade("sig" * 10, "Buyer", pool.token_mint, pool.created_ts + 5, "buy", -0.5, 1e6, price_at_entry=3e-8)]
    def pool_creator(self, pool): return None

def test_archive_cycle_and_restart(tmp_path):
    now = {"t": 100_000}
    h = FakeHelius()
    h.txs[PUMP_MINT_AUTHORITY] = [create_tx("Wpump", "DevW", 95_000, "c1"), create_tx("Lpump", "DevL", 95_030, "c2"),
                                  create_tx("Gpump", "DevG", 95_010, "c3")]
    h.txs[DEFAULT_MIGRATION_ACCOUNT] = [migrate_tx("Wpump", 95_200, "m1"), migrate_tx("Gpump", 95_100, "m2")]
    cfg = dict(CFG, early_buyer_definition=dict(CFG["early_buyer_definition"], max_window_hours=0.1))
    arc = Archive(tmp_path, h, cfg, clock=lambda: now["t"], log=lambda m: None)
    r = arc.cycle()
    assert r["creations"] == 3 and r["graduations"] == 2
    # early window (0.1 h + 30 min) complete for tokens created at ~95 000 -> 2 winners + 1 control (Lpump)
    assert r["early"] == 2
    rows = arc.read("early")
    assert {(x["mint"], x["is_winner"]) for x in rows} == {("Wpump", True), ("Gpump", True), ("Lpump", False)}
    assert {x["mint"]: x["creator"] for x in rows}["Wpump"] == "DevW"
    assert rows[0]["trades"][0][1] == "Buyer"
    # restart: same data -> nothing duplicated, watermarks persisted
    arc2 = Archive(tmp_path, h, cfg, clock=lambda: now["t"] + 600, log=lambda m: None)
    assert arc2.cycle() == {"creations": 0, "graduations": 0, "early": 0}
    assert len(arc2.read("creations")) == 3 and len(arc2.read("graduations")) == 2
    # a new creation after the watermark is picked up exactly once
    h.txs[PUMP_MINT_AUTHORITY].append(create_tx("Npump", "DevN", 100_550, "c4"))
    arc3 = Archive(tmp_path, h, cfg, clock=lambda: now["t"] + 1200, log=lambda m: None)
    assert arc3.cycle()["creations"] == 1 and arc3.cycle()["creations"] == 0

def test_archive_waits_for_early_window(tmp_path):
    h = FakeHelius()
    h.txs[PUMP_MINT_AUTHORITY] = [create_tx("Wpump", "DevW", 99_900, "c1")]
    h.txs[DEFAULT_MIGRATION_ACCOUNT] = [migrate_tx("Wpump", 99_950, "m1")]
    arc = Archive(tmp_path, h, CFG, clock=lambda: 100_000, log=lambda m: None)
    assert arc.cycle()["early"] == 0 and h.early_calls == []     # 6 h window not over yet

def test_archive_limit_hit_resumes_without_duplicates(tmp_path):
    h = FakeHelius()
    h.txs[PUMP_MINT_AUTHORITY] = [create_tx(f"M{i}pump", "D", 99_000 + i // 2, f"c{i}") for i in range(10)]  # 2 per second
    cfg = dict(CFG, archive=dict(CFG["archive"], max_creations_per_cycle=3))
    arc = Archive(tmp_path, h, cfg, clock=lambda: 100_000, log=lambda m: None)
    got = 0
    for _ in range(6): got += arc.collect_creations()
    mints = [c["mint"] for c in arc.read("creations")]
    assert got == 10 and len(set(mints)) == 10
