from dataclasses import dataclass, field
from src.adapters.protocol import AdapterBundle, FundingInfo, TokenInsiderFlags

@dataclass
class MockAdapters:
    pools: list = field(default_factory=list)
    pool_trades: dict = field(default_factory=dict)
    wallet_trades: dict = field(default_factory=dict)
    current_prices: dict = field(default_factory=dict)
    prices: dict = field(default_factory=dict)
    funding: dict = field(default_factory=dict)
    token_flags: dict = field(default_factory=dict)

    def list_candidate_pools(self, since_ts, until_ts):
        return [p for p in self.pools if since_ts <= p.created_ts <= until_ts]

    def get_pool_early_trades(self, pool, max_tx, max_window_sec):
        trades = self.pool_trades.get(pool.pool_address, [])
        f = [t for t in trades if pool.created_ts <= t.ts <= pool.created_ts + max_window_sec]
        f.sort(key=lambda t: t.ts)
        return f[:max_tx]

    def get_wallet_window_trades(self, wallet, since_ts, until_ts):
        return [t for t in self.wallet_trades.get(wallet, []) if since_ts <= t.ts <= until_ts]

    def get_wallet_funding_info(self, wallet, deployer_addresses, max_hops=2):
        return self.funding.get(wallet, FundingInfo(None, None, None))

    def get_current_price(self, token_mint):
        return self.current_prices.get(token_mint)

    def get_price_history(self, token_mint):
        return sorted((ts, p) for (m, ts), p in self.prices.items() if m == token_mint and p is not None)

    def get_price_at(self, token_mint, ts, tolerance_sec=15):
        if (token_mint, ts) in self.prices:
            return self.prices[(token_mint, ts)]
        best_dt, best = tolerance_sec + 1, None
        for (m, p_ts), p in self.prices.items():
            if m != token_mint or p is None: continue
            dt = abs(p_ts - ts)
            if dt <= tolerance_sec and dt < best_dt:
                best_dt, best = dt, p
        return best

    def get_token_flags(self, token_mint):
        c = self.token_flags.get(token_mint)
        if c is not None: return c
        return TokenInsiderFlags(token_mint, set(), None, None, None, None, None, [])

    def has_insider_holder(self, token_mint, wallet):
        return wallet in self.get_token_flags(token_mint).insider_holders

    def as_bundle(self):
        return AdapterBundle(pool_discovery=self, tx_history=self, market_data=self, rugcheck=self)
