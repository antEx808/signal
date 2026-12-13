from collections import deque
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Callable, Protocol, TypeVar

T = TypeVar("T")
_MISSING = object()

class DataAdapter(Protocol):
    name: str
    def healthcheck(self) -> bool: ...

@dataclass
class RateLimiter:
    max_calls: int
    period_sec: float
    clock: Callable = time.monotonic
    sleep_fn: Callable = time.sleep

    def __post_init__(self):
        self._timestamps = deque()

    def acquire(self):
        waited = 0.0
        now = self.clock()
        while self._timestamps and now - self._timestamps[0] >= self.period_sec:
            self._timestamps.popleft()
        if len(self._timestamps) < self.max_calls:
            self._timestamps.append(now)
            return waited
        earliest = self._timestamps[0]
        s = max(0.0, self.period_sec - (now - earliest))
        if s > 0.0:
            self.sleep_fn(s); waited += s
        now = self.clock()
        while self._timestamps and now - self._timestamps[0] >= self.period_sec:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.max_calls:
            raise RuntimeError("RateLimiter: clock did not advance after sleep_fn")
        self._timestamps.append(now)
        return waited

class DiskCache:
    def __init__(self, cache_dir, default_ttl_sec=3600.0, negative_ttl_sec=300.0, clock=time.time):
        self.cache_dir = Path(cache_dir)
        self.default_ttl_sec = default_ttl_sec
        self.negative_ttl_sec = negative_ttl_sec
        self.clock = clock
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _key_path(self, namespace, key):
        d = hashlib.sha256(f"{namespace}:{key}".encode("utf-8")).hexdigest()
        return self.cache_dir / f"{d}.json"

    def get(self, namespace, key, ttl_sec=None, *, allow_cached_none=True):
        p = self._key_path(namespace, key)
        if not p.exists(): return _MISSING
        try: payload = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): return _MISSING
        if "value" not in payload: return _MISSING
        v = payload["value"]
        if v is None and not allow_cached_none: return _MISSING
        eff = ((self.negative_ttl_sec if v is None else self.default_ttl_sec) if ttl_sec is None else ttl_sec)
        if self.clock() - float(payload.get("saved_at", 0.0)) > eff: return _MISSING
        return v

    def set(self, namespace, key, value):
        p = self._key_path(namespace, key)
        p.write_text(json.dumps({"saved_at": self.clock(), "value": value}, ensure_ascii=False), encoding="utf-8")

    def get_or_fetch(self, namespace, key, fetcher, ttl_sec=None, rate_limiter=None, *, cache_none=True):
        c = self.get(namespace, key, ttl_sec=ttl_sec, allow_cached_none=cache_none)
        if c is not _MISSING: return c
        if rate_limiter is not None: rate_limiter.acquire()
        v = fetcher()
        if v is not None or cache_none: self.set(namespace, key, v)
        return v
