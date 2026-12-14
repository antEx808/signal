"""Flag B sample collector (registered rules: research/PREREG_flags_2026-12.md v1.2.1).

Every complete UTC hour: take the hour's pump.fun creations from our archive, order them by
score = int(sha256(mint)[:8], 16), walk that order and keep the first `per_hour` ELIGIBLE tokens
(creator had <= 2 other launches in the 48 h before T, creator wallet fresh < 24 h before T).
For each, compute the funding chain as of T with the same code the card uses (src.funding.funder_facts).

A failed check is retried (next cycles) up to 3 attempts within 24 h of T; then it is written as failed and
counted, and the walk continues. Hours older than the RPC history window are recorded as skipped.

Output (under <archive>/flagb/):
  YYYY-MM-DD.jsonl   one row per selected token (day of T)
  hours.jsonl        one summary row per processed hour
  state.json         progress
"""
import hashlib, json, os, time
from pathlib import Path
from src.funding import funder_facts

H48 = 48 * 3600
RPC_WINDOW = 44 * 3600          # free RPC keeps ~2 days; stay inside with a margin
MAX_ATTEMPTS = 3
RETRY_WITHIN = 24 * 3600
ARCHIVE_LAG = 600               # an hour is processed once it ended at least 10 min ago


def score(mint):
    return int(hashlib.sha256(mint.encode("utf-8")).hexdigest()[:8], 16)


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


class FlagBCollector:
    def __init__(self, archive_dir, helius, index, per_hour=84, since=None, clock=time.time, log=print):
        self.root, self.h, self.index = Path(archive_dir), helius, index
        self.per_hour, self.clock, self.log = per_hour, clock, log
        self.dir = self.root / "flagb"; self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        self.state.setdefault("hours", {})            # hour_start -> progress dict
        if since is not None: self.state.setdefault("since", int(since) // 3600 * 3600)

    # ---------- io ----------
    def _save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state)); os.replace(tmp, self.state_path)

    def _append(self, name, row):
        with open(self.dir / name, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, separators=(",", ":")) + "\n")

    def _creations_in(self, h0):
        """Unique mints whose FIRST archive appearance is in this hour, sorted by score.
        The archive can repeat a mint (reconnects, backfill); a repeat must neither be
        selected twice nor be evaluated at a later, wrong T."""
        first = {}
        for day in sorted({_day(h0 - H48), _day(h0 - 86400), _day(h0), _day(h0 + 3599)}):
            p = self.root / "creations" / f"{day}.jsonl"
            if not p.exists(): continue
            for line in p.open(encoding="utf-8"):
                try: r = json.loads(line)
                except ValueError: continue
                m, t = r.get("mint"), int(r.get("ts") or 0)
                if not m or not r.get("creator") or t >= h0 + 3600: continue
                if m not in first or t < int(first[m]["ts"]): first[m] = r
        rows = [r for r in first.values() if h0 <= int(r["ts"]) < h0 + 3600]
        return sorted(rows, key=lambda r: (score(r["mint"]), r["mint"]))

    def _seed_seen(self, h0):
        """For an hour started by an older version (position-based), rebuild the set of
        mints already written so a resume never repeats them."""
        seen = set()
        for day in {_day(h0), _day(h0 + 3599)}:
            p = self.dir / f"{day}.jsonl"
            if not p.exists(): continue
            for line in p.open(encoding="utf-8"):
                try: r = json.loads(line)
                except ValueError: continue
                if r.get("hour") == h0 and r.get("mint"): seen.add(r["mint"])
        return seen

    # ---------- one hour ----------
    def process_hour(self, h0):
        now = int(self.clock())
        st = self.state["hours"].setdefault(str(h0), {"pos": 0, "selected": 0, "failed": 0, "inelig_prior": 0,
                                                      "inelig_old": 0, "attempts": 0, "done": False})
        if st["done"]: return st
        if now - (h0 + 3600) > RPC_WINDOW:
            st.update(done=True, skipped="outside_rpc_window"); self._summary(h0, st, 0); return st
        if "seen" not in st: st["seen"] = sorted(self._seed_seen(h0))
        seen = set(st["seen"])
        cands = self._creations_in(h0)
        for r in cands:
            if st["selected"] >= self.per_hour: break
            T, creator, mint = int(r["ts"]), r["creator"], r["mint"]
            if mint in seen: continue
            prior = self.index.tokens_of(creator, before=T, since=T - H48)
            prior.pop(mint, None)
            if len(prior) > 2:
                st["inelig_prior"] += 1; seen.add(mint); st["pos"] += 1; continue
            try:
                ff = funder_facts(self.h, self.index, creator, T, T)
            except Exception as e:
                st["attempts"] += 1
                if st["attempts"] < MAX_ATTEMPTS and now - T < RETRY_WITHIN:
                    self.log(f"flagb {mint[:6]} attempt {st['attempts']} failed: {type(e).__name__}; retry next cycle")
                    st["seen"] = sorted(seen); self._save(); return st
                self._row(r, h0, st["selected"] + 1, None, f"{type(e).__name__}: {e}"[:200], st["attempts"])
                st["failed"] += 1; st["selected"] += 1; st["pos"] += 1; st["attempts"] = 0
                seen.add(mint); st["seen"] = sorted(seen); self._save(); continue
            if ff is None:
                st["inelig_old"] += 1; st["pos"] += 1; st["attempts"] = 0; seen.add(mint); continue
            st["selected"] += 1
            self._row(r, h0, st["selected"], ff, None, st["attempts"] + 1)
            st["pos"] += 1; st["attempts"] = 0; seen.add(mint); st["seen"] = sorted(seen); self._save()
        st["done"] = True
        st.pop("seen", None)                                   # keep state small once the hour is closed
        self._summary(h0, st, len(cands)); self._save()
        return st

    def _row(self, r, h0, rank, ff, err, attempts):
        now = int(self.clock())
        res = None
        if ff is not None:
            res = {k: v for k, v in ff.items()}
        self._append(f"{_day(int(r['ts']))}.jsonl", {
            "mint": r["mint"], "T": int(r["ts"]), "creator": r["creator"], "hour": h0, "score": score(r["mint"]),
            "rank": rank, "computed_at": now, "delay_s": now - int(r["ts"]), "attempts": attempts,
            "ok": ff is not None, "error": err, "result": res})

    def _summary(self, h0, st, n_creations):
        self._append("hours.jsonl", {"hour": h0, "creations": n_creations, **{k: v for k, v in st.items() if k not in ("attempts", "seen")},
                                     "finished_at": int(self.clock())})

    # ---------- loop ----------
    def pending_hours(self):
        now = int(self.clock())
        last = (now - ARCHIVE_LAG) // 3600 * 3600 - 3600          # last hour that ended >= ARCHIVE_LAG ago
        start = self.state.get("since") or (last - 2 * 3600)
        return [h for h in range(start, last + 1, 3600) if not self.state["hours"].get(str(h), {}).get("done")]

    def cycle(self):
        self.index.refresh()
        for h0 in self.pending_hours():
            st = self.process_hour(h0)
            if not st.get("done"): break                         # waiting for a retry: keep order, try later
        self._save()


def run_forever(col, interval_sec=600, sleep=time.sleep):
    while True:
        try: col.cycle()
        except Exception as e: col.log(f"flagb cycle error: {e}")
        sleep(interval_sec)
