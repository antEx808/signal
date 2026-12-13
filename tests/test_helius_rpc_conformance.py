import copy, json
from pathlib import Path
import pytest
from src.adapters.helius_rpc import HeliusRpcClient, _default_rpc_call
from src.adapters.protocol import TxHistoryAdapter
from src.schemas import PoolSnapshot

FIX = Path(__file__).parent / "fixtures"

def _load(name):
    p = FIX / name
    assert p.exists(), f"missing fixture {p}"
    return json.loads(p.read_text())

class FixtureRpc:
    def __init__(self, sigs=None, txs=None, health="ok", error_methods=None):
        self.sigs = sigs or {}
        self.txs = txs or {}
        self.health = health
        self.error_methods = error_methods or set()
        self.get_tx_calls = 0

    def __call__(self, _url, method, params):
        if method in self.error_methods: raise RuntimeError(f"RPC error for {method}: simulated")
        if method == "getHealth": return self.health
        if method == "getSignaturesForAddress": return self.sigs.get(params[0], [])
        if method == "getTransaction":
            self.get_tx_calls += 1
            return self.txs.get(params[0])
        return None

def test_satisfies_protocol():
    client = HeliusRpcClient(rpc_url="http://x", rpc_call=FixtureRpc())
    assert isinstance(client, TxHistoryAdapter)

def test_rpc_error_raises(monkeypatch):
    def fake_open(_req, timeout=15.0):
        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps({"jsonrpc": "2.0", "error": {"code": -32005}, "id": 1}).encode()
        return R()
    monkeypatch.setattr("src.adapters.helius_rpc.urlopen", fake_open)
    with pytest.raises(RuntimeError, match="RPC error"):
        _default_rpc_call("http://x", "m", ["p"])

def test_healthcheck_false_on_error():
    rpc = FixtureRpc(health={"code": -32601})
    assert HeliusRpcClient(rpc_url="http://x", rpc_call=rpc).healthcheck() is False

def test_parse_buy():
    tx = _load("helius_tx_buy.json")
    client = HeliusRpcClient(rpc_url="http://x", rpc_call=FixtureRpc(), sol_price_provider=lambda _: 150.0)
    t = client._extract_trade(tx, "BuyerWallet1111111111111111111111111111111", "Pool1", tx["blockTime"], "TokenMint111111111111111111111111111111111")
    assert t is not None and t.side == "buy" and t.sol_delta < 0.0
    assert t.token_delta == pytest.approx(5000.0)
    assert t.price_at_entry == pytest.approx((1.01 / 5000.0) * 150.0)

def test_parse_sell():
    tx = _load("helius_tx_sell.json")
    client = HeliusRpcClient(rpc_url="http://x", rpc_call=FixtureRpc(), sol_price_provider=lambda _: 150.0)
    t = client._extract_trade(tx, "BuyerWallet1111111111111111111111111111111", "Pool1", tx["blockTime"], "TokenMint111111111111111111111111111111111")
    assert t.side == "sell" and t.sol_delta > 0.0 and t.token_delta == pytest.approx(-5000.0)

def test_pool_early_prefilters_by_blocktime():
    buy = _load("helius_tx_buy.json")
    pool = PoolSnapshot("PF", "TokenMint111111111111111111111111111111111", 1700000000, True, False, 3.0, 0.5, 80000.0, 150000.0, 10000.0, peak_price=0.04)
    sigs = [
        {"signature": "old", "blockTime": 1699990000, "err": None},
        {"signature": "in_win", "blockTime": 1700000100, "err": None},
        {"signature": "late", "blockTime": 1700090000, "err": None},
    ]
    rpc = FixtureRpc(sigs={"PF": sigs}, txs={"in_win": buy})
    client = HeliusRpcClient(rpc_url="http://x", rpc_call=rpc, sol_price_provider=lambda _: 150.0)
    trades = client.get_pool_early_trades(pool, max_tx=100, max_window_sec=600)
    assert len(trades) == 1 and rpc.get_tx_calls == 1

def test_funding_bfs_2_hops():
    fx = _load("helius_funding_chain.json")
    rpc = FixtureRpc(sigs=fx["sigs_by_address"], txs=fx["txs_by_signature"])
    info = HeliusRpcClient(rpc_url="http://x", rpc_call=rpc).get_wallet_funding_info("BuyerW", {"DeployerAddr"}, max_hops=2)
    assert info.first_funder == "FunderHop1" and info.deployer_hops == 2
