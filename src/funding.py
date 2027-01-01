"""Funding chain of a token creator — the code behind Flag B.

Rules: research/PREREG_flags_2026-12.md (v1.2.1, registered 2026-12-13 23:47 UTC) + amendment 1. The card and the Flag B
collector both call `funder_facts`; the collector passes as_of = T (token creation), the card as_of = now.

Definitions (from the registered rules):
  fresh        first transaction < 24 h before as_of
  funder       (amendment 1) fee payer of the earliest tx <= as_of that raised the wallet's native SOL balance;
               none if self-paid
  single-use   in the 48 h before as_of, besides the next wallet down the chain, sent SOL to at most one other wallet
  chain        from the creator, step to its funder while that funder is fresh and single-use, at most 3 steps;
               top wallet = last wallet reached; chain length = steps taken
  source       funder of the top wallet; if it sent SOL to > 200 wallets in 48 h it is an exchange/service
Flag B = chain >= 2  OR  top wallet has no native-SOL increase before as_of (amendment 1)  OR  serial source (recipients launched >= 5 tokens before
as_of, none graduated before as_of).
"""
import calendar, json, threading, time
from pathlib import Path

HIGH_VOLUME = 200          # source paying more wallets than this in 48 h = exchange/service
FRESH_H = 24
MAX_HOPS = 3
SERIAL_MIN_TOKENS = 5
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


def _keys(tx):
    return [k.get("pubkey") if isinstance(k, dict) else k for k in ((tx.get("transaction") or {}).get("message") or {}).get("accountKeys") or []]


def native_increase(tx, wallet):
    """True when `wallet`'s native SOL balance went up in this tx (pre/postBalances; token balances ignored)."""
    meta = tx.get("meta") or {}
    if meta.get("err") is not None: return False
    keys = _keys(tx)
    if wallet not in keys: return False
    i = keys.index(wallet); pre, post = meta.get("preBalances") or [], meta.get("postBalances") or []
    return i < len(pre) and i < len(post) and post[i] > pre[i]


def funding_tx(h, wallet, as_of, cap=5000):
    """Earliest tx (block time, then first signature) with block time <= as_of that raised `wallet`'s native SOL.
    Amendment 1: the wallet's full visible history up to as_of is searched (cap only guards runaway wallets)."""
    best = None
    for tx in h._gtfa_pages(wallet, None, as_of, "asc", cap):
        bt = int(tx.get("blockTime") or 0)
        if best is not None and bt > best[0]: break
        if native_increase(tx, wallet):
            sig = ((tx.get("transaction") or {}).get("signatures") or [""])[0]
            if best is None or (bt, sig) < best[:2]: best = (bt, sig, tx)
    return best[2] if best else None


def first_funder(h, wallet, as_of):
    """Amendment 1: fee payer of the earliest native-SOL-increasing tx (<= as_of); None if self-paid or none.
    -> (funder or None, has_increase)"""
    tx = funding_tx(h, wallet, as_of)
    if tx is None: return None, False
    payer = (_keys(tx) or [None])[0]
    return (payer if payer and payer != wallet else None), True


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
    """creator -> {mint: launch ts}, and {mint: graduation ts}, read from our archive (incrementally).

    Concurrency: one writer (refresh/_prune under self.lock) and serialized readers. In production the
    web server serializes checks and refreshes with one lock, and the bot and collector are
    single-threaded. Readers don't take the lock; tokens_of() always returns a copy.
    """

    MIN_DAYS = 5    # Flag A looks back 48 h and the collector up to ~44 h: keep a wide margin

    def __init__(self, root, days=7, clock=time.time):
        if days < self.MIN_DAYS:
            raise ValueError(f"CreatorIndex days must be >= {self.MIN_DAYS} (flags look back 48 h)")
        self.root, self.days, self.clock = Path(root), days, clock
        self.by_creator, self.grads, self.offsets = {}, {}, {}
        self.lock = threading.Lock()
        self._pruned = 0.0

    def _prune(self):
        """Drop launches and graduations older than the window, so memory stays flat
        (the index used to grow by ~10-15 MB/day per process). Same horizon as the
        initial load, so a long-running process and a fresh restart see the same data.

        Invariant this relies on (true for Archive._append): every row sits in the file of its own UTC
        day, _day(ts), and a repeated mint is written with the same ts. A manual backfill that breaks
        this (a row in another day's file, or a duplicate with a different ts) would make a
        long-running process and a restart disagree. Re-check this before any backfill."""
        keep = time.strftime("%Y-%m-%d", time.gmtime(self.clock() - self.days * 86400))
        cut = calendar.timegm(time.strptime(keep, "%Y-%m-%d"))   # same whole-day horizon as the initial load
        for c in list(self.by_creator):
            d = {m: t for m, t in self.by_creator[c].items() if t >= cut}
            if d: self.by_creator[c] = d
            else: del self.by_creator[c]
        self.grads = {m: t for m, t in self.grads.items() if t >= cut}
        self.offsets = {f: o for f, o in self.offsets.items() if Path(f).stem >= keep}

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
                if c and m:                             # a mint can appear twice in the archive: keep the earliest
                    t, d = int(r.get("ts") or 0), self.by_creator.setdefault(c, {})
                    if m not in d or t < d[m]: d[m] = t
            for r in self._read_new("graduations"):
                if r.get("mint"): self.grads.setdefault(r["mint"], int(r.get("ts") or 0))
            if self.clock() - self._pruned >= 3600:
                self._prune(); self._pruned = self.clock()
        return self

    def tokens_of(self, wallet, before=None, since=None):
        """{mint: ts} launched by `wallet`, optionally with since <= ts < before."""
        d = self.by_creator.get(wallet, {})
        if before is None and since is None: return dict(d)       # a copy: callers can't mutate the index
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
    w, chain, oldest, source, has_increase = creator, 0, None, None, True
    while True:
        f, has_increase = first_funder(h, w, as_of)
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
           "origin": ("hidden" if not has_increase else "self") if source is None else ("busy" if source["busy"] else "hub"),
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
    c1, c2 = chain >= 2, source is None and not has_increase          # amendment 1: hidden = no SOL increase at all
    c3 = bool(source and not source["busy"] and sib_tokens >= SERIAL_MIN_TOKENS and sib_grad == 0)
    out.update(cond_chain=c1, cond_hidden=c2, cond_serial=c3, flag_b=c1 or c2 or c3)
    return out
