"""Winner / control-loser catalog for REVERSE-TRACE (v1.6).

Discovery: pump.fun tokens that graduated to PumpSwap, found as transactions of the pump.fun
migration account (Helius getTransactionsForAddress, cheap). Prices: GeckoTerminal daily candles of
the token's top pool. Early trades are later read from the MINT address (bonding-curve buys include it),
so PoolSnapshot.pool_address = mint.

Definitions (config winner_definition / loser_control_definition), measured from graduation:
  peak_multiple        = max daily high in first 7 days / first candle open
  day7_peak_retention  = close of day 7 / that peak
  peak_liquidity_usd   ~ reserve_now * sqrt(peak / price_now)   (constant-product approximation)
  volume_24h_usd       = max daily volume in first 7 days
  loser: drawdown from peak >= max_drawdown_from_peak by day 7, graduated within pool_age_window_hours
         of some winner, initial liquidity within max_initial_liquidity_ratio of that winner.
"""
import json, math, random, time
from dataclasses import asdict
from src.schemas import PoolSnapshot

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
DEFAULT_MIGRATION_ACCOUNT = "39azUYFWPz3VHgKCf3VChUwbpURdCHRxjWVowf5jUJjg"   # verified live 2026-12-11 (pump.fun MigrateV2)

def _mints_in_tx(tx):
    meta = tx.get("meta") or {}
    ms = set()
    for b in (meta.get("postTokenBalances") or []) + (meta.get("preTokenBalances") or []):
        m = b.get("mint") if isinstance(b, dict) else None
        if isinstance(m, str) and m != WSOL: ms.add(m)
    return ms

def discover_graduations(helius, since_ts, until_ts, account=DEFAULT_MIGRATION_ACCOUNT, max_tx=20000):
    """-> {mint: graduation_ts}. Only mints ending in 'pump' (pump.fun) are kept."""
    out = {}
    for tx in helius._gtfa_pages(account, since_ts, until_ts, "asc", max_tx):
        ts = int(tx.get("blockTime") or 0)
        logs = (tx.get("meta") or {}).get("logMessages") or []
        if not any("Instruction: Migrate" in l for l in logs): continue   # verified live 2026-12-11: MigrateV2
        for m in _mints_in_tx(tx):
            if m.endswith("pump") and m not in out: out[m] = ts
    return out

def token_created_ts(helius, mint, look=10):
    """Time of the pump.fun Create/CreateV2 tx. Live check 2026-12-12: for ~9% of mints the earliest tx on the
    address was months older than the token (unrelated transfers to the vanity address), which put the early
    window in the past. Returns None when the creation tx is not within the first `look` txs (or outside the
    provider's history), so the token is skipped instead of mis-dated."""
    for tx in helius._gtfa_pages(mint, None, None, "asc", look):
        logs = (tx.get("meta") or {}).get("logMessages") or []
        if any(l.endswith("Instruction: Create") or l.endswith("Instruction: CreateV2") for l in logs):
            return int(tx.get("blockTime") or 0) or None
    return None

def prefilter_current(gecko, mints, log=print):
    """Current fdv / reserve for many tokens, 30 per GeckoTerminal call -> {mint: {fdv, reserve, price}}."""
    out = {}
    for i in range(0, len(mints), 30):
        chunk = mints[i:i + 30]
        try:
            d = gecko._get("/networks/solana/tokens/multi/" + ",".join(chunk))
        except Exception as e:
            log(f"  prefilter chunk {i}: {e}"); continue
        for it in d.get("data") or []:
            a = it.get("attributes") or {}
            f = lambda k: float(a.get(k) or 0)
            out[a.get("address")] = {"fdv": f("fdv_usd"), "reserve": f("total_reserve_in_usd"), "price": f("price_usd")}
        if (i // 30) % 50 == 49: log(f"  prefilter {i + 30}/{len(mints)}")
    return out

def pool_metrics(gecko, mint, grad_ts, current=None):
    """Hourly candles (robust to single dust trades): base = median close of first 3 hours after graduation,
    peak = max hourly close in 7 days, day7 = last close <= grad+7d, vol = max rolling 24h volume."""
    d = gecko._get(f"/networks/solana/tokens/{mint}/pools?page=1")
    items = d.get("data") or []
    if not items: return None
    pool = items[0]["attributes"]["address"]
    c = gecko._get(f"/networks/solana/pools/{pool}/ohlcv/hour?aggregate=1&limit=1000&currency=usd&token={mint}")
    lst = sorted(((c.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or [])
    w = [x for x in lst if grad_ts - 3600 <= x[0] <= grad_ts + 7 * 86400]
    if len(w) < 3: return None
    closes = [float(x[4]) for x in w]
    base = sorted(closes[:3])[1]
    if base <= 0: return None
    peak = max(closes); day7 = closes[-1]
    vols = [float(x[5]) for x in w]; ts = [x[0] for x in w]
    vol24, j = 0.0, 0
    for i in range(len(w)):
        while ts[i] - ts[j] >= 86400: j += 1
        vol24 = max(vol24, sum(vols[j:i + 1]))
    cur = current or {}
    reserve_now, price_now = cur.get("reserve", 0.0), cur.get("price", 0.0)
    k = (lambda p: reserve_now * math.sqrt(p / price_now)) if reserve_now > 0 and price_now > 0 else (lambda p: 0.0)
    return {"pool": pool, "open0": base, "peak": peak, "day7": day7, "vol": vol24, "peak_mult": peak / base,
            "ret7": day7 / peak, "peak_liq": k(peak), "init_liq": k(base), "hours": len(w)}

def classify(rows, cfg):
    w, l = cfg["winner_definition"], cfg["loser_control_definition"]
    winners = [r for r in rows if r["m"]["peak_mult"] >= w["min_peak_multiple"] and r["m"]["ret7"] >= w["min_day7_peak_retention"]
               and r["m"]["peak_liq"] >= w["min_peak_liquidity_usd"] and r["m"]["vol"] >= w["min_24h_volume_usd"]]
    win_set = {r["mint"] for r in winners}
    win_ts = [(r["grad_ts"], r["m"]["init_liq"]) for r in winners]
    hw = float(l["pool_age_window_hours"]) * 3600; ratio = float(l["max_initial_liquidity_ratio"])
    losers = []
    for r in rows:
        if r["mint"] in win_set: continue
        if 1 - r["m"]["ret7"] < float(l["max_drawdown_from_peak"]): continue
        for ts, il in win_ts:
            if abs(r["grad_ts"] - ts) <= hw and il > 0 and r["m"]["init_liq"] > 0 and max(il, r["m"]["init_liq"]) / min(il, r["m"]["init_liq"]) <= ratio:
                losers.append(r); break
    return winners, losers

def to_snapshots(winners, losers):
    out = []
    for r, win in [(x, True) for x in winners] + [(x, False) for x in losers]:
        m = r["m"]
        out.append(asdict(PoolSnapshot(pool_address=r["mint"], token_mint=r["mint"], created_ts=int(r["created_ts"]),
            is_winner=win, is_control_loser=not win, peak_multiple=m["peak_mult"], day7_peak_retention=m["ret7"],
            peak_liquidity_usd=m["peak_liq"], volume_24h_usd=m["vol"], initial_liquidity_usd=m["init_liq"],
            peak_price=m["peak"], day7_price=m["day7"])))
    return out

def build_sol_csv(gecko, path):
    """Hourly SOL/USD closes (~41 days) from the top SOL pool, written as ts,price_usd (ts = candle end)."""
    # Top "SOL" pools by reserve can be odd pairs with tiny trading (live check 2026-12-11: 41 hourly candles);
    # use the SOL/USDC pool with the highest 24h volume instead.
    d = gecko._get(f"/networks/solana/tokens/{WSOL}/pools?page=1")
    usdc = [p for p in d["data"] if USDC in (p["relationships"]["base_token"]["data"]["id"] + p["relationships"]["quote_token"]["data"]["id"])]
    if not usdc: raise RuntimeError("no SOL/USDC pool found")
    pool = max(usdc, key=lambda p: float((p["attributes"].get("volume_usd") or {}).get("h24") or 0))["attributes"]["address"]
    c = gecko._get(f"/networks/solana/pools/{pool}/ohlcv/hour?aggregate=1&limit=1000&currency=usd&token={WSOL}")
    lst = sorted(c["data"]["attributes"]["ohlcv_list"])
    with open(path, "w", encoding="utf-8") as f:
        f.write("ts,price_usd\n")
        for x in lst: f.write(f"{int(x[0]) + 3600},{float(x[4])}\n")
    return len(lst), (lst[-1][4] if lst else None)

def build_catalog(helius, gecko, cfg, since_ts, until_ts, out_path, sample=600, seed=0, log=print,
                  account=DEFAULT_MIGRATION_ACCOUNT, alive_fdv_usd=50000.0, losers_per_winner=2):
    """1) all graduations in window  2) cheap current-state prefilter  3) hourly metrics for tokens still
    alive (possible winners)  4) metrics for dead tokens graduated within the loser time window of a winner.
    Prefilter can only DROP true winners that died after day 7 (lower recall); it never creates winners."""
    rnd = random.Random(seed)
    grads = discover_graduations(helius, since_ts, until_ts, account)
    log(f"graduations found: {len(grads)}")
    cur = prefilter_current(gecko, sorted(grads), log)
    alive = [m for m in grads if cur.get(m, {}).get("fdv", 0) >= alive_fdv_usd]
    rnd.shuffle(alive); alive = alive[:sample]
    log(f"still alive (fdv >= {alive_fdv_usd:.0f}): {len(alive)} -> hourly metrics")
    rows = {}
    def add(mint):
        if mint in rows: return
        try:
            m = pool_metrics(gecko, mint, grads[mint], cur.get(mint))
            if m is None: return
            ct = token_created_ts(helius, mint)
            if ct: rows[mint] = {"mint": mint, "grad_ts": grads[mint], "created_ts": ct, "m": m}
        except Exception as e:
            log(f"  skip {mint[:8]}: {e}")
    for i, mint in enumerate(alive, 1):
        add(mint)
        if i % 25 == 0: log(f"  alive priced {i}/{len(alive)}")
    winners, _ = classify(list(rows.values()), cfg)
    log(f"winners so far: {len(winners)}")
    hw = float(cfg["loser_control_definition"]["pool_age_window_hours"]) * 3600
    dead = [m for m in grads if m not in rows]
    for wi, w in enumerate(winners, 1):
        near = [m for m in dead if abs(grads[m] - w["grad_ts"]) <= hw]
        rnd.shuffle(near)
        got = 0
        for m in near[:losers_per_winner * 3]:
            add(m)
            if m in rows: got += 1
            if got >= losers_per_winner: break
        if wi % 10 == 0: log(f"  loser candidates for winner {wi}/{len(winners)}")
    winners, losers = classify(list(rows.values()), cfg)
    snaps = to_snapshots(winners, losers)
    json.dump(snaps, open(out_path, "w"), indent=1)
    json.dump(list(rows.values()), open(out_path + ".metrics.json", "w"))
    log(f"winners={len(winners)} losers={len(losers)} -> {out_path}")
    return {"graduations": len(grads), "alive": len(alive), "priced": len(rows), "winners": len(winners), "losers": len(losers)}
