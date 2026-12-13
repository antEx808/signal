import json
from pathlib import Path
from src.adapters.helius_rpc import HeliusRpcClient
from src.schemas import PoolSnapshot

FIX = Path(__file__).parent / "fixtures"
BUY = json.loads((FIX / "helius_tx_buy.json").read_text())
W = "BuyerWallet1111111111111111111111111111111"
MINT = "TokenMint111111111111111111111111111111111"

class GtfaRpc:
    def __init__(self, pages): self.pages, self.calls = pages, []
    def __call__(self, _u, method, params):
        self.calls.append((method, params))
        if method == "getTransactionsForAddress":
            tok = params[1].get("paginationToken")
            return self.pages[0 if tok is None else int(tok)]
        if method == "getSignaturesForAddress":
            return self.sigs
        if method == "getTransaction":
            return BUY
        return None

def test_gtfa_pagination_and_filters():
    t0 = BUY["blockTime"]
    rpc = GtfaRpc({0: {"data": [BUY], "paginationToken": "1"}, 1: {"data": [BUY], "paginationToken": None}})
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, use_gtfa=True, sol_price_provider=lambda _: 150.0)
    pool = PoolSnapshot("PF", MINT, t0 - 10, True, False, 3.0, 0.5, 1.0, 1.0, 1.0)
    trades = c.get_pool_early_trades(pool, max_tx=10, max_window_sec=600)
    assert len(trades) == 2 and len(rpc.calls) == 2
    opts = rpc.calls[0][1][1]
    assert opts["sortOrder"] == "asc" and opts["transactionDetails"] == "full"
    assert opts["filters"]["blockTime"] == {"gte": t0 - 10, "lte": t0 + 590}

def test_gtfa_max_items_respected():
    rpc = GtfaRpc({0: {"data": [BUY] * 5, "paginationToken": "1"}, 1: {"data": [BUY] * 5, "paginationToken": None}})
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, use_gtfa=True)
    assert len(list(c._gtfa_pages("A", max_items=7))) == 7

def test_live_detection_baseline_then_new():
    rpc = GtfaRpc({}); rpc.sigs = [{"signature": "newest", "err": None, "blockTime": 5}]
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, sol_price_provider=lambda _: 150.0)
    trades, last = c.get_new_wallet_trades(W, None)
    assert trades == [] and last == "newest"
    assert rpc.calls[-1][1][1] == {"limit": 1}
    rpc.sigs = [{"signature": "n2", "err": None, "blockTime": 6}, {"signature": "bad", "err": {"x": 1}}]
    trades, last = c.get_new_wallet_trades(W, "newest")
    assert last == "n2" and len(trades) == 1 and rpc.calls[-2][1][1]["until"] == "newest"

def test_truncated_wallet_flagged():
    rpc = GtfaRpc({0: {"data": [BUY] * 3, "paginationToken": "1"}, 1: {"data": [BUY] * 3, "paginationToken": None}})
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, use_gtfa=True)
    c._wallet_window_gtfa(W, 0, 10**10, max_items=4)
    assert W in c.truncated_wallets

def test_retry_on_429():
    from urllib.error import HTTPError
    n = {"c": 0}
    def rpc(url, method, params):
        n["c"] += 1
        if n["c"] < 3: raise HTTPError(url, 429, "Too Many", {}, None)
        return "ok"
    slept = []
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, sleep_fn=slept.append)
    assert c._call_rpc("getHealth", []) == "ok" and slept == [1.0, 2.0]

def test_relayed_curve_buy_attributed_to_token_receiver():
    from src.schemas import PoolSnapshot
    CURVE, BUYER, RELAY, M = "Curve111", "Buyer111", "Relay111", "Mpump"
    def tx(i, tok):
        return {"blockTime": 1000 + i, "transaction": {"signatures": [f"s{i}"], "message": {"accountKeys": [{"pubkey": RELAY, "signer": True}, {"pubkey": CURVE}, {"pubkey": BUYER}]}},
                "meta": {"err": None, "preBalances": [5_000_000_000, 10_000_000_000, 1], "postBalances": [4_999_990_000, 11_000_000_000, 1],
                         "preTokenBalances": [{"mint": M, "owner": CURVE, "accountIndex": 1, "uiTokenAmount": {"uiAmount": 7e8}}, {"mint": M, "owner": BUYER, "accountIndex": 2, "uiTokenAmount": {"uiAmount": 0.0}}],
                         "postTokenBalances": [{"mint": M, "owner": CURVE, "accountIndex": 1, "uiTokenAmount": {"uiAmount": 7e8 - tok}}, {"mint": M, "owner": BUYER, "accountIndex": 2, "uiTokenAmount": {"uiAmount": tok}}]}}
    rpc = GtfaRpc({0: {"data": [tx(i, 1_000_000.0) for i in range(4)], "paginationToken": None}})
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, use_gtfa=True, sol_price_provider=lambda _: 100.0)
    tr = c.get_pool_early_trades(PoolSnapshot(M, M, 1000, True, False, 0, 0, 0, 0, 0), 10, 600)
    assert len(tr) == 4 and all(t.wallet == BUYER and t.side == "buy" for t in tr)    # relayer ignored, curve excluded
    assert abs(tr[0].sol_delta + 1.0) < 1e-9
    v = 7e8 - 1e6 + (1.073e9 - 1000e6)       # unknown version -> new CreateV2 curve (offset 73M)
    assert abs(tr[0].price_at_entry - 30 * 1.073e9 / v**2 * 100) < 1e-15   # exact curve price, not SOL-flow estimate

def test_retry_on_timeout():
    n = {"c": 0}
    def rpc(url, method, params):
        n["c"] += 1
        if n["c"] < 2: raise TimeoutError("read timed out")
        return "ok"
    slept = []
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, sleep_fn=slept.append)
    assert c._call_rpc("getHealth", []) == "ok" and slept == [2.0]

def test_agent_with_1b_tokens_is_not_the_curve():
    from src.schemas import PoolSnapshot
    CURVE, AGENT, BUYER, M = "Curve111", "Agent111", "Buyer111", "Mpump"
    def tx(i):
        bal = lambda o, a, idx: {"mint": M, "owner": o, "accountIndex": idx, "uiTokenAmount": {"uiAmount": a}}
        return {"blockTime": 1000 + i, "transaction": {"signatures": [f"s{i}"], "message": {"accountKeys": [{"pubkey": BUYER, "signer": True}, {"pubkey": CURVE}, {"pubkey": AGENT}]}},
                "meta": {"err": None, "preBalances": [5_000_000_000, 10_000_000_000, 1], "postBalances": [4_000_000_000, 11_000_000_000, 1],
                         "preTokenBalances": [bal(CURVE, 7e8, 1), bal(AGENT, 1e9 + i, 2), bal(BUYER, 0.0, 0)],
                         "postTokenBalances": [bal(CURVE, 7e8 - 2e6, 1), bal(AGENT, 1e9 + i + 1e6, 2), bal(BUYER, 1e6, 0)]}}
    rpc = GtfaRpc({0: {"data": [tx(i) for i in range(4)], "paginationToken": None}})
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, use_gtfa=True, sol_price_provider=lambda _: 100.0)
    tr = c.get_pool_early_trades(PoolSnapshot(M, M, 1000, True, False, 0, 0, 0, 0, 0), 10, 600)
    assert tr and all(t.price_at_entry for t in tr if t.wallet == BUYER)      # priced from the real curve, not the agent


def test_curve_version_offsets():
    c = HeliusRpcClient(rpc_url="x")
    old_tx = {"meta": {"logMessages": ["Program log: Instruction: Create"], "postTokenBalances": [{"mint": "M", "owner": "C", "uiTokenAmount": {"uiAmount": 7e8}}]}}
    new_tx = {"meta": {"logMessages": ["Program log: Instruction: CreateV2"], "postTokenBalances": [{"mint": "M", "owner": "C", "uiTokenAmount": {"uiAmount": 9e8}}]}}
    assert abs(c._curve_offset([old_tx], "M", {"C"}) - 279.9e6) < 1
    assert abs(c._curve_offset([new_tx], "M", {"C"}) - 73e6) < 1
    # both versions migrate at the same price: old at 0 real left, new at 206.9M left
    k = c.CURVE_K
    assert abs(k / (0 + 279.9e6) ** 2 - k / (206.9e6 + 73e6) ** 2) < 1e-15

def test_signing_wash_bot_is_not_the_curve():
    from src.schemas import PoolSnapshot
    CURVE, BOT, M = "Curve111", "Bot11111", "Mpump"
    def tx(i):
        d = 1e6 if i % 2 == 0 else -1e6
        bb = lambda a: {"mint": M, "owner": BOT, "accountIndex": 0, "uiTokenAmount": {"uiAmount": a}}
        cb = lambda a: {"mint": M, "owner": CURVE, "accountIndex": 1, "uiTokenAmount": {"uiAmount": a}}
        pre_bot = 0.0 if i % 2 == 0 else 1e6
        return {"blockTime": 1000 + i, "transaction": {"signatures": [f"s{i}"], "message": {"accountKeys": [{"pubkey": BOT, "signer": True}, {"pubkey": CURVE}]}},
                "meta": {"err": None, "preBalances": [5_000_000_000, 10_000_000_000], "postBalances": [5_000_000_000 - int(d * 1000), 10_000_000_000 + int(d * 1000)],
                         "preTokenBalances": [bb(pre_bot), cb(9e8 - pre_bot)], "postTokenBalances": [bb(pre_bot + d), cb(9e8 - pre_bot - d)]}}
    rpc = GtfaRpc({0: {"data": [tx(i) for i in range(6)], "paginationToken": None}})
    c = HeliusRpcClient(rpc_url="x", rpc_call=rpc, use_gtfa=True, sol_price_provider=lambda _: 100.0)
    tr = c.get_pool_early_trades(PoolSnapshot(M, M, 1000, True, False, 0, 0, 0, 0, 0), 10, 600)
    assert tr and all(t.wallet == BOT for t in tr)     # the curve is never reported as a trader
