"""GeckoTerminal market data (keyless, ~30 calls/min). UNVERIFIED against the live API: response shapes
follow public docs; run `python -m src.cli check-prices <mint>` once before trusting it."""
import json
from dataclasses import dataclass
from typing import Callable, Optional
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from src.adapters.base import RateLimiter

BASE = "https://api.geckoterminal.com/api/v2"

def _http_get(url, timeout=15.0):
    req = Request(url, headers={"Accept": "application/json;version=20230302", "User-Agent": "signal/0.1"})
    with urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

@dataclass
class GeckoTerminalMarketData:
    http_get: Callable = _http_get
    rate_limiter: Optional[RateLimiter] = None
    name: str = "geckoterminal"
    sleep_fn: Callable = time.sleep
    max_retries: int = 4

    def __post_init__(self):
        if self.rate_limiter is None: self.rate_limiter = RateLimiter(10, 60.0)   # live test 2026-12-11: 429 even at ~15/min
        self._pool_cache = {}

    def _get(self, path):
        """Retries HTTP 429/5xx with backoff 10, 20, 40, 80 s (keyless API rate-limits aggressively)."""
        for attempt in range(self.max_retries + 1):
            self.rate_limiter.acquire()
            try:
                return self.http_get(BASE + path)
            except HTTPError as e:
                if (e.code == 429 or e.code >= 500) and attempt < self.max_retries:
                    self.sleep_fn(10 * 2 ** attempt); continue
                raise
            except (TimeoutError, URLError, ConnectionError):
                if attempt < self.max_retries:
                    self.sleep_fn(10 * 2 ** attempt); continue
                raise

    def get_current_price(self, token_mint):
        try:
            d = self._get(f"/simple/networks/solana/token_price/{token_mint}")
            v = ((d.get("data") or {}).get("attributes") or {}).get("token_prices", {}).get(token_mint)
            v = float(v) if v is not None else None
            return v if v and v > 0 else None
        except Exception:
            return None

    def _top_pool(self, mint):
        if mint not in self._pool_cache:
            d = self._get(f"/networks/solana/tokens/{mint}/pools?page=1")
            items = d.get("data") or []
            self._pool_cache[mint] = items[0]["attributes"]["address"] if items else None
        return self._pool_cache[mint]

    def get_price_history(self, token_mint):
        """1-minute candles (up to 1000 ~ 16 h), as [(ts_close, close_usd)]. A candle is only known at its end, hence ts+60."""
        try:
            pool = self._top_pool(token_mint)
            if not pool: return []
            d = self._get(f"/networks/solana/pools/{pool}/ohlcv/minute?aggregate=1&limit=1000&currency=usd")
            lst = (((d.get("data") or {}).get("attributes") or {}).get("ohlcv_list")) or []
            out = sorted((int(c[0]) + 60, float(c[4])) for c in lst if len(c) >= 5 and c[4])
            return [(t, p) for t, p in out if p > 0]
        except Exception:
            return []

    def get_price_at(self, token_mint, ts, tolerance_sec=15):
        best = None
        for t, p in self.get_price_history(token_mint):
            if abs(t - ts) <= tolerance_sec and (best is None or abs(t - ts) < abs(best[0] - ts)): best = (t, p)
        return best[1] if best else None
