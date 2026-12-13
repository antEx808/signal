from dataclasses import dataclass
from typing import Optional, Protocol, runtime_checkable
from src.schemas import PoolSnapshot, Trade

@dataclass(frozen=True)
class FundingInfo:
    first_funder: Optional[str]
    first_funding_ts: Optional[int]
    deployer_hops: Optional[int]

@dataclass(frozen=True)
class TokenInsiderFlags:
    token_mint: str
    insider_holders: set
    is_mint_authority_revoked: Optional[bool]
    is_freeze_authority_revoked: Optional[bool]
    lp_locked: Optional[bool]
    top_holder_pct: Optional[float]
    risk_score: Optional[float]
    reasons: list

@runtime_checkable
class PoolDiscoveryAdapter(Protocol):
    def list_candidate_pools(self, since_ts: int, until_ts: int) -> list: ...

@runtime_checkable
class TxHistoryAdapter(Protocol):
    def get_pool_early_trades(self, pool: PoolSnapshot, max_tx: int, max_window_sec: int) -> list: ...
    def get_wallet_window_trades(self, wallet: str, since_ts: int, until_ts: int) -> list: ...
    def get_wallet_funding_info(self, wallet: str, deployer_addresses: set, max_hops: int = 2) -> FundingInfo: ...

@runtime_checkable
class MarketDataAdapter(Protocol):
    def get_current_price(self, token_mint: str) -> Optional[float]: ...
    def get_price_history(self, token_mint: str) -> list: ...
    def get_price_at(self, token_mint: str, ts: int, tolerance_sec: int = 15) -> Optional[float]: ...

@runtime_checkable
class RugCheckAdapter(Protocol):
    def get_token_flags(self, token_mint: str) -> TokenInsiderFlags: ...
    def has_insider_holder(self, token_mint: str, wallet: str) -> bool: ...

@dataclass(frozen=True)
class AdapterBundle:
    pool_discovery: PoolDiscoveryAdapter
    tx_history: TxHistoryAdapter
    market_data: MarketDataAdapter
    rugcheck: RugCheckAdapter
