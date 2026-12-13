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


def funder_facts(h, index, creator, now):
    """-> dict for the card, or None when no funder is visible (wallet older than the RPC history)."""
    funder, _ts = h._find_first_funder(creator, limit=20)
    if not funder: return None
    wallets, truncated = funded_wallets(h, funder, now - 48 * 3600, now)
    if truncated or len(wallets) > HIGH_VOLUME:
        return {"funder_busy": True}
    sib = [w for w in wallets | {funder} if w != creator and index.tokens_of(w)]
    mints = set().union(*(index.tokens_of(w) for w in sib)) if sib else set()
    return {"funder_busy": False, "sib_creators": len(sib), "sib_tokens": len(mints),
            "sib_grad": sum(1 for m in mints if m in index.grads)}
