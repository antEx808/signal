"""Who funded a token creator's wallet, and what else that funder paid for.

Serial launchers use a fresh wallet per token, so "new creator" says little on its own.
The first SOL transfer into the creator's wallet names a funder; the funder's own outgoing transfers
(last 48 h, what the free RPC keeps) name its other recipients; our own archive of pump.fun creations
says which of those recipients launched tokens and how many of them graduated.
"""
import json, os, threading, time
from pathlib import Path

HIGH_VOLUME = 200          # a funder paying more wallets than this in 48 h is treated as an exchange/service


def sol_transfers(tx):
    """(source, destination, lamports) for every parsed SOL transfer in a jsonParsed tx (outer + inner)."""
    meta = tx.get("meta") or {}
    if meta.get("err") is not None: return
    msg = (tx.get("transaction") or {}).get("message") or {}
    ixs = [x for x in msg.get("instructions") or [] if isinstance(x, dict)]
    for grp in meta.get("innerInstructions") or []:
        if isinstance(grp, dict): ixs += [x for x in grp.get("instructions") or [] if isinstance(x, dict)]
    for ix in ixs:
        p = ix.get("parsed")
        if isinstance(p, dict) and p.get("type") == "transfer":
            info = p.get("info") or {}
            lam = int(float(info.get("lamports") or 0))
            if lam > 0 and isinstance(info.get("source"), str) and isinstance(info.get("destination"), str):
                yield info["source"], info["destination"], lam


def funded_wallets(h, funder, since, until, cap=500):
    """Wallets that received SOL from `funder` in [since, until]. -> (set, truncated)."""
    out, n = set(), 0
    for tx in h._gtfa_pages(funder, since, until, "desc", cap):
        n += 1
        for src, dst, _ in sol_transfers(tx):
            if src == funder and dst != funder: out.add(dst)
    return out, n >= cap


class CreatorIndex:
    """creator -> pump.fun mints, and the set of graduated mints, read from the archive (incrementally)."""

    def __init__(self, root, days=7, clock=time.time):
        self.root, self.days, self.clock = Path(root), days, clock
        self.by_creator, self.grads, self.offsets = {}, set(), {}
        self.lock = threading.Lock()

    def _read_new(self, kind):
        d = self.root / kind
        if not d.is_dir(): return []
        cut = time.strftime("%Y-%m-%d", time.gmtime(self.clock() - self.days * 86400))
        rows = []
        for f in sorted(d.glob("*.jsonl")):
            if f.stem < cut: continue
            off = self.offsets.get(str(f), 0)
            with open(f, "rb") as fh:
                fh.seek(off); data = fh.read()
            end = data.rfind(b"\n") + 1                 # only whole lines; a half-written last line waits
            self.offsets[str(f)] = off + end
            for line in data[:end].splitlines():
                try: rows.append(json.loads(line))
                except ValueError: pass
        return rows

    def refresh(self):
        with self.lock:
            for r in self._read_new("creations"):
                c, m = r.get("creator"), r.get("mint")
                if c and m: self.by_creator.setdefault(c, set()).add(m)
            for r in self._read_new("graduations"):
                if r.get("mint"): self.grads.add(r["mint"])
        return self

    def tokens_of(self, wallet):
        return self.by_creator.get(wallet, set())

    def __len__(self):
        return sum(len(v) for v in self.by_creator.values())


FRESH_H = 24              # a wallet whose first transaction is younger than this counts as fresh
MAX_HOPS = 3


def _first_ts(h, wallet):
    tx = next(iter(h._gtfa_pages(wallet, None, None, "asc", 1)), None)
    return int(tx.get("blockTime") or 0) if tx else None


def funder_facts(h, index, creator, now, launched=None):
    """Walk the funding chain up from the creator.

    Serial launchers route SOL through one-off wallets: a fresh wallet that funded only this chain.
    We climb while the funder is fresh and single-use (max MAX_HOPS), then look at where the money came from:
      hub    - a wallet that funded several wallets; its recipients that launched tokens are reported
      busy   - an exchange-like wallet (too many recipients): no link drawn
      hidden - the wallet is fresh but no plain SOL transfer into it is visible (swap, program, bridge)
      old    - the wallet is older than the RPC history: nothing more to see
    Returns None when the creator has no visible funder at all.
    """
    first_c = _first_ts(h, creator)                   # only fresh creator wallets: for older ones the RPC history
    if first_c is None or (launched or now) - first_c > FRESH_H * 3600:   # does not reach the real first funding
        return None
    w, chain, oldest = creator, 0, None
    for _ in range(MAX_HOPS + 1):
        f, _ts = h._find_first_funder(w, limit=20)
        if not f:
            if chain == 0: return None
            first = _first_ts(h, w)
            fresh = first is not None and now - first < FRESH_H * 3600
            return {"chain": chain, "chain_age_min": oldest, "origin": "hidden" if fresh else "old"}
        wallets, truncated = funded_wallets(h, f, now - 48 * 3600, now)
        if truncated or len(wallets) > HIGH_VOLUME:
            return {"chain": chain, "chain_age_min": oldest, "origin": "busy", "funder_busy": chain == 0}
        others = wallets - {w}
        first = _first_ts(h, f)
        fresh = first is not None and now - first < FRESH_H * 3600
        if len(others) <= 1 and fresh and chain < MAX_HOPS:      # a one-off hop: keep climbing
            chain += 1
            age = max(0, ((launched or now) - first) // 60)    # minutes before the token launch
            oldest = age if oldest is None else max(oldest, age)
            w = f
            continue
        sib = [x for x in wallets | {f} if x != creator and index.tokens_of(x)]
        mints = set().union(*(index.tokens_of(x) for x in sib)) if sib else set()
        return {"chain": chain, "chain_age_min": oldest, "origin": "hub", "funder_busy": False,
                "sib_creators": len(sib), "sib_tokens": len(mints),
                "sib_grad": sum(1 for m in mints if m in index.grads)}
    return {"chain": chain, "chain_age_min": oldest, "origin": "hidden"}
