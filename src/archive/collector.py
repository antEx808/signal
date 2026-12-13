"""Own archive (v1.10). The free data source (Shyft) keeps only ~2 days of history, so the server records:
  creations/YYYY-MM-DD.jsonl   every pump.fun creation: mint, ts, creator (fee payer of the Create tx)
  graduations/YYYY-MM-DD.jsonl every graduation (MigrateV2): mint, ts
  early/YYYY-MM-DD.jsonl       early curve trades of each graduated token + 1 control token created within
                               +-creation_window_sec that had not graduated; written once the token is
                               older than max_window_hours (+30 min), i.e. its early window is complete
  state.json                   watermarks, so a restart continues where it stopped
Prices in the archive are in SOL per token (converted to USD later with sol.csv). Dates are UTC.
Secrets only via env (SHYFT_API_KEY)."""
import json, os, random, time
from datetime import datetime, timezone
from pathlib import Path
from src.catalog.build_catalog import DEFAULT_MIGRATION_ACCOUNT, _mints_in_tx, token_created_ts
from src.catalog.graduation_catalog import PUMP_MINT_AUTHORITY, _created_mint, creations_near
from src.schemas import PoolSnapshot


def _day(ts):
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")


class Archive:
    def __init__(self, root, helius, cfg, clock=time.time, log=print, seed=0):
        self.root, self.h, self.cfg, self.clock, self.log = Path(root), helius, cfg, clock, log
        self.rnd = random.Random(seed)
        for d in ("creations", "graduations", "early"): (self.root / d).mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "state.json"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        a = cfg.get("archive") or {}
        self.max_creations = int(a.get("max_creations_per_cycle", 20000))
        self.max_early = int(a.get("max_early_pools_per_cycle", 200))
        self.lag = int(a.get("lag_sec", 60))
        self.backfill = int(float(a.get("backfill_hours_on_first_run", 1.5)) * 3600)

    # ---------- storage ----------
    def _append(self, kind, ts, row):
        with open(self.root / kind / f"{_day(ts)}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row, separators=(",", ":")) + "\n")

    def _save(self):
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        os.replace(tmp, self.state_path)

    def read(self, kind, days=None):
        out = []
        for p in sorted((self.root / kind).glob("*.jsonl")):
            if days and p.stem < _day(self.clock() - days * 86400): continue
            for line in p.open(encoding="utf-8"):
                line = line.strip()
                if line:
                    try: out.append(json.loads(line))
                    except ValueError: pass      # half-written last line after a crash
        return out

    # ---------- watermark scan of one account ----------
    def _scan(self, key, account, parse, limit):
        """Txs of `account` from the watermark (inclusive) to now-lag, oldest first. parse(tx) -> rows."""
        now = int(self.clock())
        st = self.state.get(key) or {"ts": now - self.backfill, "seen": []}
        seen, rows, last_ts, n_tx = set(st["seen"]), [], st["ts"], 0
        until = now - self.lag
        if until <= last_ts: return []
        for tx in self.h._gtfa_pages(account, last_ts, until, "asc", limit):
            n_tx += 1
            ts = int(tx.get("blockTime") or 0)
            sig = (((tx.get("transaction") or {}).get("signatures")) or [""])[0]
            if not ts or sig in seen: continue
            if ts > last_ts: seen = set()            # only same-second sigs are needed for dedup
            last_ts = ts; seen.add(sig)
            rows.extend(parse(tx, ts))
        # limit not hit -> everything up to `until` was read
        if n_tx < limit and last_ts < until: last_ts, seen = until, set()
        self.state[key] = {"ts": last_ts, "seen": sorted(seen)}
        return rows

    def collect_creations(self):
        def parse(tx, ts):
            logs = (tx.get("meta") or {}).get("logMessages") or []
            if not any(l.rstrip().endswith(("Instruction: Create", "Instruction: CreateV2")) for l in logs): return []
            m = _created_mint(tx)
            if not m: return []
            return [{"mint": m, "ts": ts, "creator": self.h.creator_of([tx]),
                     "v2": any(l.rstrip().endswith("Instruction: CreateV2") for l in logs)}]
        rows = self._scan("creations", PUMP_MINT_AUTHORITY, parse, self.max_creations)
        for r in rows: self._append("creations", r["ts"], r)
        return len(rows)

    def collect_graduations(self):
        def parse(tx, ts):
            logs = (tx.get("meta") or {}).get("logMessages") or []
            if not any("Instruction: Migrate" in l for l in logs): return []
            return [{"mint": m, "ts": ts} for m in sorted(_mints_in_tx(tx)) if m.endswith("pump")]
        rows = self._scan("graduations", DEFAULT_MIGRATION_ACCOUNT, parse, 20000)
        known = set(self.state.get("grad_mints_recent", []))
        new = [r for r in rows if r["mint"] not in known]
        for r in new: self._append("graduations", r["ts"], r)
        self.state["grad_mints_recent"] = (self.state.get("grad_mints_recent", []) + [r["mint"] for r in new])[-5000:]
        return len(new)

    # ---------- early trades ----------
    def _early_row(self, mint, created_ts, is_winner, grad_ts=None, creator=None):
        ed = self.cfg["early_buyer_definition"]
        pool = PoolSnapshot(mint, mint, created_ts, is_winner, not is_winner, 0.0, 0.0, 0.0, 0.0, 0.0)
        trades = self.h.get_pool_early_trades(pool, int(ed["max_tx_per_pool"]), int(float(ed["max_window_hours"]) * 3600))
        return {"mint": mint, "created_ts": created_ts, "is_winner": is_winner, "grad_ts": grad_ts,
                "creator": creator or (self.h.pool_creator(pool) if hasattr(self.h, "pool_creator") else None),
                "trades": [[t.ts, t.wallet, t.side, round(t.sol_delta, 9), round(t.token_delta, 3),
                            t.price_at_entry, t.tx_signature[:24]] for t in trades]}

    def collect_early(self):
        """Winners whose early window is complete (created <= now - max_window - 30 min), each with one control."""
        ed, lc = self.cfg["early_buyer_definition"], self.cfg["loser_control_definition"]
        ready_before = int(self.clock()) - int(float(ed["max_window_hours"]) * 3600) - 1800
        oldest = int(self.clock()) - int(float((self.cfg.get("archive") or {}).get("history_days", 1.8)) * 86400)
        done_list = list(self.state.get("early_done", [])); done = set(done_list)
        def mark(m):
            if m not in done: done.add(m); done_list.append(m)
        grads = {g["mint"]: g["ts"] for g in self.read("graduations", days=3)}
        created = {c["mint"]: c for c in self.read("creations", days=3)}
        todo = [m for m in grads if m not in done]
        n = 0
        for mint in sorted(todo, key=lambda m: grads[m]):
            if n >= self.max_early: break
            c = created.get(mint)
            ct = c["ts"] if c else token_created_ts(self.h, mint)
            if not ct or ct < oldest:                       # outside provider history: cannot be read any more
                mark(mint); continue
            if ct > ready_before: continue                   # early window not complete yet
            try:
                row = self._early_row(mint, ct, True, grads[mint], c and c.get("creator"))
                self._append("early", ct, row); n += 1
                w = int(lc["creation_window_sec"])
                near = [(m, t) for m, t in creations_near(self.h, ct, w) if m not in grads and m not in done and m != mint]
                self.rnd.shuffle(near)
                for m, t in near[:int(lc["losers_per_winner"])]:
                    cc = created.get(m)
                    self._append("early", t, self._early_row(m, t, False, None, cc and cc.get("creator")))
                    mark(m)
                mark(mint)
            except Exception as e:                           # keep going; retried next cycle
                self.log(f"  early {mint[:8]}: {e}")
        self.state["early_done"] = done_list[-30000:]     # graduations are re-read for 3 days only
        return n

    def cycle(self):
        t0 = self.clock()
        c = self.collect_creations(); self._save()
        g = self.collect_graduations(); self._save()
        e = self.collect_early(); self._save()
        self.log(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC  creations +{c}  graduations +{g}  early pools +{e}  ({self.clock() - t0:.0f} s)")
        return {"creations": c, "graduations": g, "early": e}


def run_forever(archive, interval_sec=600, sleep=time.sleep):
    while True:
        try:
            archive.cycle()
        except Exception as e:   # network trouble etc.: log and retry next cycle, never exit
            archive.log(f"cycle error: {e}")
        sleep(interval_sec)
