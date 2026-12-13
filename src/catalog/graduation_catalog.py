"""v1.7 catalog: winner = pump.fun token that graduated (MigrateV2) in the window;
control loser = pump.fun token created within +-loser_window_sec of a winner's creation that has NOT
graduated by catalog time. Early trades are read from the mint (bonding curve), so pool_address = mint.
Winner peak_price = graduation price (median of the last bonding-curve trades before MigrateV2), used as
the exit price for delay_retention. Losers have no exit price (delay_retention measured on winners only)."""
import json, random, statistics
from dataclasses import asdict
from src.catalog.build_catalog import discover_graduations, token_created_ts, DEFAULT_MIGRATION_ACCOUNT
from src.schemas import PoolSnapshot

PUMP_MINT_AUTHORITY = "TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM"   # verified live 2026-12-11 (CreateV2)

def _created_mint(tx):
    keys = ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []
    for k in keys:
        if isinstance(k, dict) and k.get("signer") and str(k.get("pubkey", "")).endswith("pump"):
            return k["pubkey"]
    for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
        m = b.get("mint")
        if isinstance(m, str) and m.endswith("pump"): return m
    return None

def creations_near(helius, ts, window_sec=60, limit=40):
    """-> [(mint, created_ts)] of pump.fun creations in [ts-window, ts+window]."""
    out = []
    for tx in helius._gtfa_pages(PUMP_MINT_AUTHORITY, ts - window_sec, ts + window_sec, "asc", limit):
        m = _created_mint(tx)
        if m: out.append((m, int(tx.get("blockTime") or 0)))
    return out

# pump.fun bonding curve: virtual reserves 30 SOL / 1.073e9 tokens, completes at 85 real SOL ->
# final price 115 / (30*1.073e9/115) = 4.108e-7 SOL per token. Live check 2026-12-11: half of 30 sampled
# graduations had trade-derived prices clustered at 2.4e-5 USD (= 4.11e-7 SOL x $58); the rest were
# distorted by router/bot transactions, non-SOL quote pools and instant creator buy-outs.
GRAD_PRICE_SOL = 115.0 / (30.0 * 1.073e9 / 115.0)

def graduation_price(helius, mint, grad_ts):
    sp = helius.sol_price_provider(grad_ts) if helius.sol_price_provider else None
    return GRAD_PRICE_SOL * sp if sp else None

def build_graduation_catalog(helius, cfg, since_ts, until_ts, now_ts, out_path, sample=400, seed=0, log=print):
    lc = cfg["loser_control_definition"]
    w_sec, k = int(lc["creation_window_sec"]), int(lc["losers_per_winner"])
    rnd = random.Random(seed)
    grads_window = discover_graduations(helius, since_ts, until_ts)
    log(f"graduations in window: {len(grads_window)}")
    grads_all = dict(grads_window)
    grads_all.update(discover_graduations(helius, until_ts, now_ts))       # losers must not have graduated by now
    log(f"graduations up to now (for loser exclusion): {len(grads_all)}")
    winners = sorted(grads_window); rnd.shuffle(winners); winners = winners[:sample]
    snaps, used = [], set(grads_all)
    for i, mint in enumerate(winners, 1):
        try:
            ct = token_created_ts(helius, mint)
            if not ct: continue
            gp = graduation_price(helius, mint, grads_window[mint])
            snaps.append(asdict(PoolSnapshot(mint, mint, ct, True, False, 0.0, 0.0, 0.0, 0.0, 0.0, peak_price=gp)))
            near = [(m, t) for m, t in creations_near(helius, ct, w_sec) if m not in used]
            rnd.shuffle(near)
            for m, t in near[:k]:
                used.add(m)
                snaps.append(asdict(PoolSnapshot(m, m, t, False, True, 0.0, 0.0, 0.0, 0.0, 0.0, peak_price=None)))
        except Exception as e:
            log(f"  skip {mint[:8]}: {e}")
        if i % 25 == 0: log(f"  winners processed {i}/{len(winners)}, catalog size {len(snaps)}")
    json.dump(snaps, open(out_path, "w"), indent=1)
    nw = sum(s["is_winner"] for s in snaps)
    log(f"winners={nw} losers={len(snaps) - nw} -> {out_path}")
    return {"graduations": len(grads_window), "winners": nw, "losers": len(snaps) - nw,
            "winners_with_grad_price": sum(1 for s in snaps if s["is_winner"] and s["peak_price"])}
