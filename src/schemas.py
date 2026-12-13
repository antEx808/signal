from dataclasses import dataclass, field
from typing import Optional

@dataclass(frozen=True)
class PoolSnapshot:
    pool_address: str
    token_mint: str
    created_ts: int
    is_winner: bool
    is_control_loser: bool
    peak_multiple: float
    day7_peak_retention: float
    peak_liquidity_usd: float
    volume_24h_usd: float
    initial_liquidity_usd: float
    peak_price: Optional[float] = None
    day7_price: Optional[float] = None

@dataclass(frozen=True)
class Trade:
    tx_signature: str
    wallet: str
    token_mint: str
    ts: int
    side: str
    sol_delta: float
    token_delta: float
    price_at_30s: Optional[float] = None
    price_at_entry: Optional[float] = None
    hold_minutes: Optional[float] = None
