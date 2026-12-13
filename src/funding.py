"""Funding chain of a token creator — the code behind Flag B.

Rules: research/PREREG_flags_2026-12.md (v1.2.1, registered 2026-12-13 23:47 UTC). The card and the Flag B
collector both call `funder_facts`; the collector passes as_of = T (token creation), the card as_of = now.

Definitions (from the registered rules):
  fresh        first transaction < 24 h before as_of
  funder       sender of the earliest plain SOL transfer (System Program `transfer`) into the wallet, <= as_of
  single-use   in the 48 h before as_of, besides the next wallet down the chain, sent SOL to at most one other wallet
  chain        from the creator, step to its funder while that funder is fresh and single-use, at most 3 steps;
               top wallet = last wallet reached; chain length = steps taken
  source       funder of the top wallet; if it sent SOL to > 200 wallets in 48 h it is an exchange/service
Flag B = chain >= 2  OR  top wallet has no funder  OR  serial source (recipients launched >= 5 tokens before
as_of, none graduated before as_of).
"""
import json, threading, time
from pathlib import Path

HIGH_VOLUME = 200          # source paying more wallets than this in 48 h = exchange/service
FRESH_H = 24
MAX_HOPS = 3
SERIAL_MIN_TOKENS = 5
FIRST_TX_SCAN = 20         # earliest transactions of a wallet scanned for its first plain SOL transfer
H48 = 48 * 3600


def sol_transfers(tx):
    """(source, destination, lamports) for every System Program SOL transfer in a jsonParsed tx (outer + inner)."""
    meta = tx.get("meta") or {}
    if meta.get("err") is not None: return
    msg = (tx.get("transaction") or {}).get("message") or {}
    ixs = [x for x in msg.get("instructions") or [] if isinstance(x, dict)]
    for grp in meta.get("innerInstructions") or []:
        if isinstance(grp, dict): ixs += [x for x in grp.get("instructions") or [] if isinstance(x, dict)]
    for ix in ixs:
        p = ix.get("parsed")
        if not isinstance(p, dict) or p.get("type") != "transfer": continue
        if ix.get("program") not in (None, "system"): continue          # SPL token transfers are not SOL
        info = p.get("info") or {}
        if "lamports" not in info: continue
        lam = int(float(info.get("lamports") or 0))
        if lam > 0 and isinstance(info.get("source"), str) and isinstance(info.get("destination"), str):
            yield info["source"], info["destination"], lam


def first_funder(h, wallet, as_of):
    """Sender of the earliest plain SOL transfer into `wallet` with block time <= as_of, else None."""
    for tx in h._gtfa_pages(wallet, None, as_of, "asc", FIRST_TX_SCAN):
        for src, dst, _ in sol_transfers(tx):
            if dst == wallet and src != wallet: return src
    return None


def first_ts(h, wallet):
    tx = next(iter(h._gtfa_pages(wallet, None, None, "asc", 1)), None)
    return int(tx.get("blockTime") or 0) if tx else None


def funded_wallets(h, funder, since, until, cap=500):
    """Wallets that received SOL from `funder` in [since, until]. -> (set, truncated)."""
    out, n = set(), 0
    for tx in h._gtfa_pages(funder, since, until, "desc", cap):
        n += 1
        for src, dst, _ in sol_transfers(tx):
            if src == funder and dst != funder: out.add(dst)
    return out, n >= cap


class CreatorIndex:
    """creator -> {mint: launch ts}, and {mint: graduation ts}, read from our archive (incrementally)."""

    def __init__(self, root, days=7, clock=time.time):
        self.root, self.days, self.clock = Path(root), days, clock
        self.by_creator, self.grads, self.offsets = {}, {}, {}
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
            end = data.rfind(b"\n") + 1                 # whole lines only; a half-written last line waits
            self.offsets[str(f)] = off + end
            for line in data[:end].splitlines():
                try: rows.append(json.loads(line))
                except ValueError: pass
        return rows

    def refresh(self):
        with self.lock:
            for r in self._read_new("creations"):
                c, m = r.get("creator"), r.get("mint")
                if c and m: self.by_creator.setdefault(c, {})[m] = int(r.get("ts") or 0)
            for r in self._read_new("graduations"):
                if r.get("mint"): self.grads.setdefault(r["mint"], int(r.get("ts") or 0))
        return self

    def tokens_of(self, wallet, before=None, since=None):
        """{mint: ts} launched by `wallet`, optionally with since <= ts < before."""
        d = self.by_creator.get(wallet, {})
        if before is None and since is None: return d
        return {m: t for m, t in d.items() if (since is None or t >= since) and (before is None or t < before)}

    def graduated(self, mint, before=None):
        t = self.grads.get(mint)
        return t is not None and (before is None or t < before)

    def __len__(self):
        return sum(len(v) for v in self.by_creator.values())


def funder_facts(h, index, creator, as_of, launched=None):
    """Funding chain of `creator` using only data with block time <= as_of.

    Returns None when the creator wallet is not fresh at `launched` (or unknown): free RPC history does not reach
    its real first funding. Otherwise a dict with the chain, the three Flag B conditions and diagnostics.
    """
    t0 = launched or as_of
    first_c = first_ts(h, creator)
    if first_c is None or t0 - first_c >= FRESH_H * 3600: return None
    w, chain, oldest, source, child = creator, 0, None, None, None
    while True:
        f = first_funder(h, w, as_of)
        if not f: break                                              # top wallet w has no funder
        wallets, truncated = funded_wallets(h, f, as_of - H48, as_of)
        busy = truncated or len(wallets) > HIGH_VOLUME
        fts = first_ts(h, f)
        fresh = fts is not None and as_of - fts < FRESH_H * 3600
        single_use = not busy and len(wallets - {w}) <= 1
        if fresh and single_use and chain < MAX_HOPS:
            chain += 1
            age = max(0, (t0 - fts) // 60)                           # minutes before launch
            oldest = age if oldest is None else max(oldest, age)
            w = f
            continue
        source = {"wallet": f, "busy": busy, "recipients": wallets}
        break
    out = {"chain": chain, "chain_age_min": oldest, "top_has_funder": source is not None,
           "origin": "hidden" if source is None else ("busy" if source["busy"] else "hub"),
           "funder_busy": bool(source and source["busy"] and chain == 0)}
    sib_tokens, sib_grad, sib_creators = 0, 0, 0
    if source and not source["busy"]:
        for r in source["recipients"]:
            toks = index.tokens_of(r, before=t0)
            if not toks: continue
            sib_creators += 1 if r != creator else 0
            sib_tokens += len(toks)
            sib_grad += sum(1 for m in toks if index.graduated(m, before=t0))
    out.update(sib_creators=sib_creators, sib_tokens=sib_tokens, sib_grad=sib_grad)
    c1, c2 = chain >= 2, source is None
    c3 = bool(source and not source["busy"] and sib_tokens >= SERIAL_MIN_TOKENS and sib_grad == 0)
    out.update(cond_chain=c1, cond_hidden=c2, cond_serial=c3, flag_b=c1 or c2 or c3)
    return out
