import time
from collections import deque
from dataclasses import dataclass, replace
import json
from typing import Any, Callable, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from src.adapters.base import DiskCache, RateLimiter
from src.adapters.protocol import FundingInfo
from src.schemas import Trade

WSOL_MINT = "So11111111111111111111111111111111111111112"
LAMPORTS_PER_SOL = 1_000_000_000.0

def _default_rpc_call(rpc_url, method, params, timeout_sec=15.0):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
    req = Request(rpc_url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=timeout_sec) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
        if isinstance(payload, dict):
            if "error" in payload: raise RuntimeError(f"RPC error for {method}: {payload['error']}")
            if "result" in payload: return payload["result"]
        raise RuntimeError(f"Unexpected RPC response for {method}: {payload!r}")

def extract_first_sol_funder(tx_data, target_wallet):
    if not isinstance(tx_data, dict): return None
    meta = tx_data.get("meta")
    if not isinstance(meta, dict) or meta.get("err") is not None: return None
    msg = (tx_data.get("transaction") or {}).get("message") or {}
    all_ix = []
    if isinstance(msg.get("instructions"), list): all_ix.extend(x for x in msg["instructions"] if isinstance(x, dict))
    if isinstance(meta.get("innerInstructions"), list):
        for grp in meta["innerInstructions"]:
            if isinstance(grp, dict) and isinstance(grp.get("instructions"), list): all_ix.extend(x for x in grp["instructions"] if isinstance(x, dict))
    for ix in all_ix:
        parsed = ix.get("parsed")
        if not isinstance(parsed, dict): continue
        t = parsed.get("type"); info = parsed.get("info") or {}
        if t == "transfer" and info.get("destination") == target_wallet:
            if float(info.get("lamports") or 0) > 0:
                src = info.get("source")
                if isinstance(src, str) and src != target_wallet: return src
        if t == "transferChecked" and info.get("destination") == target_wallet:
            if info.get("mint") == WSOL_MINT:
                src = info.get("source") or info.get("authority")
                if isinstance(src, str) and src != target_wallet: return src
    return None

@dataclass
class HeliusRpcClient:
    name: str = "helius_rpc"
    rpc_url: str = ""
    rpc_call: Callable = _default_rpc_call
    sol_price_provider: Optional[Callable] = None
    cache: Optional[DiskCache] = None
    rate_limiter: Optional[RateLimiter] = None
    use_gtfa: bool = False        # True = Helius getTransactionsForAddress (~0.1 credit/tx instead of 1)
    gtfa_page_size: int = 100
    sleep_fn: Callable = time.sleep

    def __post_init__(self):
        self.truncated_wallets = set()

    def healthcheck(self):
        try: return self.rpc_call(self.rpc_url, "getHealth", []) == "ok"
        except Exception: return False

    def _call_rpc(self, method, params, cache_ns="rpc", cache_key=None):
        def _do_fetch():
            # Live check 2026-12-11: Helius Free answered HTTP 429 at ~8 req/s on getTransactionsForAddress.
            # Server run 2026-12-12 died on 429 after 5 retries (~30 s) while another job used the same account:
            # now 10 retries with up to 60 s pauses (~6 min total) before giving up.
            for attempt in range(11):
                if self.rate_limiter is not None: self.rate_limiter.acquire()
                try:
                    return self.rpc_call(self.rpc_url, method, params)
                except HTTPError as e:
                    if (e.code == 429 or e.code >= 500) and attempt < 10:
                        self.sleep_fn(min(60.0, 1.0 * 2 ** attempt)); continue
                    raise
                except (TimeoutError, URLError, ConnectionError) as e:   # live run 2026-12-11: read timeout killed a run
                    if attempt < 10:
                        self.sleep_fn(min(60.0, 2.0 * 2 ** attempt)); continue
                    raise
        if self.cache is None or cache_key is None: return _do_fetch()
        return self.cache.get_or_fetch(namespace=cache_ns, key=cache_key, fetcher=_do_fetch, cache_none=True)

    def get_signatures_for_address(self, address, limit=100, before=None):
        opts = {"limit": limit}
        if before is not None: opts["before"] = before
        res = self._call_rpc("getSignaturesForAddress", [address, opts], cache_ns="sigs", cache_key=f"{address}:{limit}:{before or ''}")
        return res if isinstance(res, list) else []

    def get_transaction(self, signature):
        res = self._call_rpc("getTransaction", [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}], cache_ns="tx", cache_key=signature)
        return res if isinstance(res, dict) else None

    @staticmethod
    def _extract_account_keys(tx):
        msg = (tx.get("transaction") or {}).get("message") or {}
        keys = []
        for k in msg.get("accountKeys") or []:
            if isinstance(k, str): keys.append(k)
            elif isinstance(k, dict) and "pubkey" in k: keys.append(str(k["pubkey"]))
        return keys

    def _extract_trade(self, tx, wallet, pool_address, block_ts, target_mint=None):
        if not isinstance(tx, dict): return None
        meta = tx.get("meta")
        if not isinstance(meta, dict) or meta.get("err") is not None: return None
        account_keys = self._extract_account_keys(tx)
        if wallet not in account_keys: return None
        w_idx = account_keys.index(wallet)
        pre_b = meta.get("preBalances") or []; post_b = meta.get("postBalances") or []
        sol_delta = 0.0
        if w_idx < len(pre_b) and w_idx < len(post_b): sol_delta = (float(post_b[w_idx]) - float(pre_b[w_idx])) / LAMPORTS_PER_SOL
        pre_tok, post_tok = {}, {}
        for b in meta.get("preTokenBalances") or []:
            if isinstance(b, dict) and b.get("owner") == wallet:
                m = b.get("mint"); ai = b.get("accountIndex"); amt = ((b.get("uiTokenAmount") or {}).get("uiAmount"))
                if isinstance(m, str) and isinstance(ai, int) and amt is not None: pre_tok[(m, ai)] = float(amt)
        for b in meta.get("postTokenBalances") or []:
            if isinstance(b, dict) and b.get("owner") == wallet:
                m = b.get("mint"); ai = b.get("accountIndex"); amt = ((b.get("uiTokenAmount") or {}).get("uiAmount"))
                if isinstance(m, str) and isinstance(ai, int) and amt is not None: post_tok[(m, ai)] = float(amt)
        deltas = {}
        for m, ai in set(pre_tok) | set(post_tok):
            d = post_tok.get((m, ai), 0.0) - pre_tok.get((m, ai), 0.0)
            if m == WSOL_MINT: sol_delta += d; continue
            if target_mint is not None and m != target_mint: continue
            if abs(d) > 0.0: deltas[m] = deltas.get(m, 0.0) + d
        if not deltas: return None
        chosen, token_delta = max(deltas.items(), key=lambda kv: abs(kv[1]))
        if token_delta > 0.0 and sol_delta < 0.0: side = "buy"
        elif token_delta < 0.0 and sol_delta > 0.0: side = "sell"
        else: return None
        price_usd = None
        if abs(token_delta) > 0.0 and abs(sol_delta) > 0.0 and self.sol_price_provider is not None:
            sol_usd = self.sol_price_provider(block_ts)
            if sol_usd is not None and sol_usd > 0.0: price_usd = (abs(sol_delta) / abs(token_delta)) * float(sol_usd)
        sigs = (tx.get("transaction") or {}).get("signatures") or []
        sig = str(sigs[0]) if sigs else f"{pool_address}:{block_ts}:{wallet}"
        return Trade(tx_signature=sig, wallet=wallet, token_mint=chosen, ts=block_ts, side=side, sol_delta=sol_delta, token_delta=token_delta, price_at_entry=price_usd, price_at_30s=None, hold_minutes=None)

    # ---- Helius getTransactionsForAddress (UNVERIFIED against live API; shape taken from Helius docs) ----
    def _gtfa_pages(self, address, since_ts=None, until_ts=None, sort="asc", max_items=1000, full=True):
        """Yield transactions (full) in pages. blockTime filter is inclusive. Not cached (live data)."""
        token, got = None, 0
        while got < max_items:
            opts = {"transactionDetails": "full" if full else "signatures", "sortOrder": sort,
                    "limit": min(self.gtfa_page_size, max_items - got), "encoding": "jsonParsed",
                    "maxSupportedTransactionVersion": 1, "filters": {"status": "succeeded"}}
            bt = {}
            if since_ts is not None: bt["gte"] = int(since_ts)
            if until_ts is not None: bt["lte"] = int(until_ts)
            if bt: opts["filters"]["blockTime"] = bt
            if token: opts["paginationToken"] = token
            res = self._call_rpc("getTransactionsForAddress", [address, opts])
            data = (res or {}).get("data") if isinstance(res, dict) else None
            if not data: return
            for tx in data:
                got += 1
                yield tx
                if got >= max_items: return
            token = res.get("paginationToken")
            if not token: return

    def count_wallet_txs(self, wallet, since_ts, until_ts, cap):
        """Number of txs in the window, counted with signatures-only pages of 1000 (cheap), stopping at cap."""
        old, self.gtfa_page_size = self.gtfa_page_size, 1000
        try:
            return sum(1 for _ in self._gtfa_pages(wallet, since_ts, until_ts, "asc", cap, full=False))
        finally:
            self.gtfa_page_size = old

    def get_new_wallet_trades(self, wallet, last_signature=None):
        """Live detection (standard RPC, 1 credit per call): signatures newer than last_signature, then
        getTransaction only for those. Returns (trades_oldest_first, newest_signature_seen)."""
        opts = {"limit": 50 if last_signature else 1}
        if last_signature: opts["until"] = last_signature
        if self.rate_limiter is not None: self.rate_limiter.acquire()
        sigs = self.rpc_call(self.rpc_url, "getSignaturesForAddress", [wallet, opts])   # never cached
        sigs = [x for x in (sigs if isinstance(sigs, list) else []) if isinstance(x, dict) and isinstance(x.get("signature"), str)]
        if not sigs: return [], last_signature
        newest = sigs[0]["signature"]
        if last_signature is None: return [], newest        # first run: baseline only
        trades = []
        for item in reversed(sigs):
            if item.get("err") is not None: continue
            if self.rate_limiter is not None: self.rate_limiter.acquire()
            tx = self.rpc_call(self.rpc_url, "getTransaction", [item["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}])
            if not isinstance(tx, dict): continue
            ts = int(tx.get("blockTime") or item.get("blockTime") or 0)
            t = self._extract_trade(tx, wallet, "wallet_live", ts)
            if t is not None: trades.append(t)
        return trades, newest

    def get_pool_early_trades(self, pool, max_tx, max_window_sec):
        if self.use_gtfa: return self._pool_early_gtfa(pool, max_tx, max_window_sec)
        sigs = self.get_signatures_for_address(pool.pool_address, limit=max_tx)
        max_ts = pool.created_ts + max_window_sec; trades = []
        for item in sigs:
            if not isinstance(item, dict) or item.get("err") is not None: continue
            sig = item.get("signature")
            if not isinstance(sig, str): continue
            st = item.get("blockTime")
            if st is not None:
                st_i = int(st)
                if st_i < pool.created_ts or st_i > max_ts: continue
            tx = self.get_transaction(sig)
            if not isinstance(tx, dict): continue
            ts = int(tx.get("blockTime") or item.get("blockTime") or 0)
            if ts < pool.created_ts or ts > max_ts: continue
            keys = self._extract_account_keys(tx)
            if not keys: continue
            p = self._extract_trade(tx=tx, wallet=keys[0], pool_address=pool.pool_address, block_ts=ts, target_mint=pool.token_mint)
            if p is not None: trades.append(p)
        trades.sort(key=lambda t: t.ts)
        return trades[:max_tx]

    def get_wallet_window_trades(self, wallet, since_ts, until_ts):
        if self.use_gtfa: return self._wallet_window_gtfa(wallet, since_ts, until_ts)
        sigs = self.get_signatures_for_address(wallet, limit=1000); trades = []
        for item in sigs:
            if not isinstance(item, dict) or item.get("err") is not None: continue
            sig = item.get("signature")
            if not isinstance(sig, str): continue
            tx = self.get_transaction(sig)
            if not isinstance(tx, dict): continue
            ts = int(tx.get("blockTime") or item.get("blockTime") or 0)
            if ts < since_ts or ts > until_ts: continue
            p = self._extract_trade(tx=tx, wallet=wallet, pool_address="wallet_window", block_ts=ts, target_mint=None)
            if p is not None: trades.append(p)
        trades.sort(key=lambda t: t.ts)
        return trades

    @staticmethod
    def _token_owners_delta(tx, mint):
        meta = tx.get("meta") or {}
        d = {}
        for sign, key in ((-1, "preTokenBalances"), (1, "postTokenBalances")):
            for b in meta.get(key) or []:
                if isinstance(b, dict) and b.get("mint") == mint and b.get("owner"):
                    amt = (b.get("uiTokenAmount") or {}).get("uiAmount")
                    if amt is not None: d[b["owner"]] = d.get(b["owner"], 0.0) + sign * float(amt)
        return {o: v for o, v in d.items() if abs(v) > 0}

    # pump.fun bonding curve: virtual tokens = real + offset, k = 30 SOL * 1.073e9, price = k / virtual^2 (SOL).
    # Two live versions (checked 2026-12-12): old "Create" curve starts with 793.1M real tokens (offset 279.9M);
    # new "CreateV2" curve starts with 1000M (offset 73M). Both migrate at virtual 279.9M (new: 206.9M real left),
    # i.e. the same graduation price 4.108e-7 SOL.
    CURVE_K = 30.0 * 1.073e9
    CURVE_VIRTUAL0 = 1.073e9
    CURVE_REAL0_OLD = 793.1e6
    CURVE_REAL0_NEW = 1000e6
    CURVE_REAL_MAX = CURVE_REAL0_NEW            # a curve never holds more than this

    def _curve_offset(self, txs, mint, curve):
        """Old or new curve: any curve balance above 793.1M, or a CreateV2 creation tx -> new; 'Create' -> old.
        Unknown -> new (all sampled creations in Dec 2026 were CreateV2)."""
        for tx in txs:
            for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
                if b.get("mint") == mint and b.get("owner") in curve and float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0) > self.CURVE_REAL0_OLD * 1.001:
                    return self.CURVE_VIRTUAL0 - self.CURVE_REAL0_NEW
        for tx in txs[:1]:
            logs = (tx.get("meta") or {}).get("logMessages") or []
            if any(l.endswith("Instruction: Create") for l in logs): return self.CURVE_VIRTUAL0 - self.CURVE_REAL0_OLD
        return self.CURVE_VIRTUAL0 - self.CURVE_REAL0_NEW

    def _curve_price_usd(self, tx, mint, curve, ts, offset=None):
        """Exact curve price after this tx from the curve's remaining tokens (immune to routers, fees, multi-buys)."""
        if not curve or self.sol_price_provider is None: return None
        off = offset if offset is not None else getattr(self, "_offsets", {}).get(mint, self.CURVE_VIRTUAL0 - self.CURVE_REAL0_NEW)
        for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
            if isinstance(b, dict) and b.get("mint") == mint and b.get("owner") in curve:
                real = (b.get("uiTokenAmount") or {}).get("uiAmount")
                if real is None or not (0 <= float(real) <= self.CURVE_VIRTUAL0 - off + 1e6): return None
                sp = self.sol_price_provider(ts)
                if not sp: return None
                v = float(real) + off
                return self.CURVE_K / (v * v) * float(sp)
        return None

    @staticmethod
    def _signers(txs):
        out = set()
        for tx in txs:
            for k in ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []:
                if isinstance(k, dict) and k.get("signer"): out.add(str(k.get("pubkey")))
        return out

    def _pool_early_gtfa(self, pool, max_tx, max_window_sec):
        """Bonding-curve trades read from the mint. The buyer is the owner whose token balance changed, not the
        signer: live check 2026-12-11 found 135 of 241 curve buys relayed (signer != token receiver), which the
        signer-only rule dropped. The curve itself is the owner present in most transactions and is excluded."""
        txs = [tx for tx in self._gtfa_pages(pool.pool_address, pool.created_ts, pool.created_ts + max_window_sec, "asc", max_tx)
               if int(tx.get("blockTime") or 0)]
        from collections import Counter
        seen = Counter(o for tx in txs for o in self._token_owners_delta(tx, pool.token_mint))
        bal = {}
        for tx in txs:
            for b in ((tx.get("meta") or {}).get("preTokenBalances") or []) + ((tx.get("meta") or {}).get("postTokenBalances") or []):
                if isinstance(b, dict) and b.get("mint") == pool.token_mint and b.get("owner"):
                    bal[b["owner"]] = max(bal.get(b["owner"], 0.0), float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0))
        # Live check 2026-12-12: in ~1/3 of tokens a holder with ~1B tokens (Mayhem-style agent) trades in most txs;
        # the curve can never hold more than 793.1M, so such owners are not the curve.
        # Live check 2026-12-12: wash-trading bots appear in as many txs as the curve; the curve is a program
        # account and never signs, so signers are excluded.
        signers = self._signers(txs)
        cands = [o for o in seen if bal.get(o, 0.0) <= self.CURVE_REAL_MAX * 1.001 and o not in signers]
        top = sorted(cands, key=lambda o: (seen[o], bal.get(o, 0.0)), reverse=True)[:1]
        curve = {o for o in top if seen[o] >= max(3, 0.5 * len(txs))}   # single most frequent counterparty
        # v1.10: the creator (fee payer of the Create/CreateV2 tx) buys in the creation tx and is always "first";
        # (creators are tracked separately so their own launch buys can be told apart from other early buyers)
        if not hasattr(self, "_creators"): self._creators = {}
        cr = self.creator_of(txs)
        if cr: self._creators[pool.token_mint] = cr
        if not hasattr(self, "_offsets"): self._offsets = {}
        if curve: self._offsets[pool.token_mint] = self._curve_offset(txs, pool.token_mint, curve)
        trades = []
        for tx in txs:
            ts = int(tx["blockTime"])
            for owner in self._token_owners_delta(tx, pool.token_mint):
                if owner in curve: continue
                t = self._extract_trade(tx, owner, pool.pool_address, ts, pool.token_mint)
                if t is None:
                    t = self._relayed_trade(tx, owner, pool, ts, curve)
                if t is not None:
                    # live check 2026-12-11: SOL-flow prices fell outside the curve's possible range for some
                    # txs; the curve-state price is exact. No curve price -> None (never the noisy estimate).
                    t = replace(t, price_at_entry=self._curve_price_usd(tx, pool.token_mint, curve, ts))
                    trades.append(t)
        trades.sort(key=lambda t: t.ts)
        return trades[:max_tx]

    @staticmethod
    def creator_of(txs):
        """Fee payer of the pump.fun Create/CreateV2 tx among txs, else None."""
        for tx in txs:
            logs = (tx.get("meta") or {}).get("logMessages") or []
            if any(l.rstrip().endswith(("Instruction: Create", "Instruction: CreateV2")) for l in logs):
                keys = ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []
                if keys:
                    k = keys[0]
                    return str(k.get("pubkey")) if isinstance(k, dict) else str(k)
        return None

    def pool_creator(self, pool):
        return getattr(self, "_creators", {}).get(pool.token_mint)

    def get_price_after(self, pool, ts, delay_sec=30, tolerance_sec=120, n=10):
        """USD price of the first curve trade in [ts+delay, ts+delay+tolerance]. One cheap call per buy.
        Live run 2026-12-11: the first 300 curve txs often span only seconds, so +30 s was outside the fetched set
        and no later price was found."""
        if not self.use_gtfa: return None
        txs = list(self._gtfa_pages(pool.pool_address, ts + delay_sec, ts + delay_sec + tolerance_sec, "asc", n))
        if not txs: return None
        from collections import Counter
        seen = Counter(o for tx in txs for o in self._token_owners_delta(tx, pool.token_mint))
        bal = {}
        for tx in txs:
            for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
                if isinstance(b, dict) and b.get("mint") == pool.token_mint and b.get("owner"):
                    bal[b["owner"]] = max(bal.get(b["owner"], 0.0), float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0))
        signers = self._signers(txs)
        ok = [o for o, _ in seen.most_common() if bal.get(o, 0.0) <= self.CURVE_REAL_MAX * 1.001 and o not in signers]
        curve = {ok[0]} if ok else set()
        for tx in txs:
            p = self._curve_price_usd(tx, pool.token_mint, curve, int(tx.get("blockTime") or 0))
            if p: return p
        return None

    def _relayed_trade(self, tx, owner, pool, ts, curve):
        """Owner got/lost tokens but its own SOL did not move (paid by a relayer): SOL amount = the curve's SOL change."""
        deltas = self._token_owners_delta(tx, pool.token_mint)
        tok = deltas.get(owner, 0.0)
        if not curve or tok == 0: return None
        keys = self._extract_account_keys(tx); meta = tx.get("meta") or {}
        pre, post = meta.get("preBalances") or [], meta.get("postBalances") or []
        curve_sol = sum((post[i] - pre[i]) / LAMPORTS_PER_SOL for i, k in enumerate(keys) if k in curve and i < len(pre) and i < len(post))
        receivers = [o for o, v in deltas.items() if o not in curve and v * tok > 0]
        tot = sum(abs(deltas[o]) for o in receivers) or abs(tok)
        sol = -curve_sol * abs(tok) / tot          # buyer pays what the curve receives
        if tok > 0 and sol < 0: side = "buy"
        elif tok < 0 and sol > 0: side = "sell"
        else: return None
        price = None
        if self.sol_price_provider is not None:
            sp = self.sol_price_provider(ts)
            if sp: price = abs(sol) / abs(tok) * float(sp)
        sigs = (tx.get("transaction") or {}).get("signatures") or []
        sig = (str(sigs[0]) if sigs else f"{pool.pool_address}:{ts}") + f":{owner[:8]}"
        return Trade(tx_signature=sig, wallet=owner, token_mint=pool.token_mint, ts=ts, side=side, sol_delta=sol,
                     token_delta=tok, price_at_entry=price, price_at_30s=None, hold_minutes=None)

    def _wallet_window_gtfa(self, wallet, since_ts, until_ts, max_items=2000):
        trades, n = [], 0
        for tx in self._gtfa_pages(wallet, since_ts, until_ts, "asc", max_items):
            n += 1
            ts = int(tx.get("blockTime") or 0)
            t = self._extract_trade(tx, wallet, "wallet_window", ts) if ts else None
            if t is not None: trades.append(t)
        if n >= max_items:
            # Live check 2026-12-11: such wallets (>2000 tx in 30 d) were bots / market makers.
            # History is truncated (oldest part only), so they are flagged instead of scored on partial data.
            self.truncated_wallets.add(wallet)
        trades.sort(key=lambda t: t.ts)
        return trades

    def _find_first_funder(self, address, limit=50):
        if self.use_gtfa:
            for tx in self._gtfa_pages(address, None, None, "asc", limit):
                funder = extract_first_sol_funder(tx, address)
                if funder is not None:
                    raw = tx.get("blockTime")
                    return funder, (int(raw) if raw is not None else None)
            return None, None
        sigs = self.get_signatures_for_address(address, limit=limit)
        for item in reversed(sigs):
            if not isinstance(item, dict) or item.get("err") is not None: continue
            sig = item.get("signature")
            if not isinstance(sig, str): continue
            tx = self.get_transaction(sig)
            funder = extract_first_sol_funder(tx or {}, address)
            if funder is not None:
                raw_ts = (tx or {}).get("blockTime") or item.get("blockTime")
                return funder, (int(raw_ts) if raw_ts is not None else None)
        return None, None

    def get_wallet_funding_info(self, wallet, deployer_addresses, max_hops=2):
        first_funder, first_ts = self._find_first_funder(wallet, limit=50)
        if first_funder is None or not deployer_addresses or max_hops < 1:
            return FundingInfo(first_funder, first_ts, None)
        queue = deque([(first_funder, 1)]); visited = {wallet, first_funder}
        while queue:
            addr, hop = queue.popleft()
            if addr in deployer_addresses: return FundingInfo(first_funder, first_ts, hop)
            if hop >= max_hops: continue
            up, _ = self._find_first_funder(addr, limit=30)
            if up is not None and up not in visited:
                visited.add(up); queue.append((up, hop + 1))
        return FundingInfo(first_funder, first_ts, None)
