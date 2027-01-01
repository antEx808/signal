"""Independent recount of the SIGNAL flag test (prereg v1.2.1 + amendment 1), written 31.12.2026 before the result was seen.
It shares no code with signal/src/study/flags_report.py: SQL tables, one pass per creator, and a formula interval (cluster-robust, log RR)
instead of the bootstrap. Usage: python3 signal_check.py ARCHIVE_DIR [flags_report.json]   Memory ~60 MB; writes only its own temp file.
«Not registered» lines (before and during the holidays, days) describe the data; they are not verdicts."""
import calendar, glob, json, math, os, sqlite3, sys, time
from collections import defaultdict, deque

H, H48 = 3600, 48 * 3600
U = lambda s: calendar.timegm(time.strptime(s, "%Y-%m-%d"))
S, E, AMEND = U("2026-12-15"), U("2026-12-29"), U("2026-12-14") + H
iso = lambda t: time.strftime("%m-%d %H:%M", time.gmtime(t)) if t else "-"


def lines(folder):
    for p in sorted(glob.glob(os.path.join(folder, "*.jsonl"))):
        with open(p, encoding="utf-8") as f:
            for x in f:
                try: yield json.loads(x)
                except ValueError: BAD[0] += 1


BAD = [0]


class Tally:
    """Counts per creator -> rates, RR and a cluster-robust 95% interval (linearised log RR, clusters = creators)."""
    def __init__(self): self.by = defaultdict(lambda: [0, 0, 0, 0])
    def add(self, creator, flag, grad):
        b = self.by[creator]; b[0 if flag else 2] += 1; b[1 if flag else 3] += grad
    def out(self):
        nf, gf, nu, gu = (sum(b[i] for b in self.by.values()) for i in range(4))
        d = {"n": nf + nu, "n_flagged": nf, "grad_flagged": gf, "grad_unflagged": gu, "creators": len(self.by)}
        if nf and nu: d.update(rate_flagged=gf / nf, rate_unflagged=gu / nu, coverage=nf / (nf + nu))
        if gf + gu: d["missed"] = gf / (gf + gu)
        if gf and gu and nu:
            pf, pu, k = gf / nf, gu / nu, len(self.by)
            v = sum(((b[1] - pf * b[0]) / gf - (b[3] - pu * b[2]) / gu) ** 2 for b in self.by.values()) * k / max(k - 1, 1)
            d["rr"], w = pf / pu, 1.96 * math.sqrt(v)
            d["ci_formula"] = [d["rr"] * math.exp(-w), d["rr"] * math.exp(w)]
        return d


def show(name, d):
    p = lambda k: f"{100 * d[k]:.2f}%" if d.get(k) is not None else "-"
    ci = d.get("ci_formula"); print(f"{name}: n {d['n']} flagged {d['n_flagged']} ({p('coverage')}) grad {d['grad_flagged']}={p('rate_flagged')} vs {d['grad_unflagged']}={p('rate_unflagged')}"
          f" RR {d['rr']:.3f} [{ci[0]:.3f}-{ci[1]:.3f}] missed {p('missed')}" if ci else f"{name}: {d}")


def main(root, report=None):
    tmp = os.path.join("/tmp", f"signal_check_{os.getpid()}.db")
    db = sqlite3.connect(tmp); db.execute("PRAGMA journal_mode=OFF"); db.execute("PRAGMA synchronous=OFF"); db.execute("PRAGMA cache_size=-40000")
    try:
        db.execute("CREATE TABLE c (mint TEXT PRIMARY KEY, creator TEXT, ts INT) WITHOUT ROWID"); db.execute("CREATE TABLE g (mint TEXT PRIMARY KEY, ts INT) WITHOUT ROWID")
        up = "ON CONFLICT(mint) DO UPDATE SET {} WHERE excluded.ts < ts"
        db.executemany("INSERT INTO c VALUES (?,?,?) " + up.format("creator=excluded.creator, ts=excluded.ts"),
                       ((r["mint"], r["creator"], int(r.get("ts") or 0)) for r in lines(root + "/creations") if r.get("mint") and r.get("creator")))
        db.executemany("INSERT INTO g VALUES (?,?) " + up.format("ts=excluded.ts"), ((r["mint"], int(r.get("ts") or 0)) for r in lines(root + "/graduations") if r.get("mint")))
        db.execute("CREATE INDEX c_by_creator ON c(creator, ts)")      # speed only, added 31.12 14:55 HST: without it every sampled token read the whole table
        one = lambda q, *a: db.execute(q, a).fetchone()
        lo, hi, n = one("SELECT min(ts), max(ts), count(*) FROM c WHERE ts > 0"); glo, ghi, gn = one("SELECT min(ts), max(ts), count(*) FROM g")
        print(f"archive: launches {n} from {iso(lo)} to {iso(hi)}; graduations {gn} from {iso(glo)} to {iso(ghi)}; unreadable lines {BAD[0]}")
        print("covers 48 h before the period:", lo <= U("2026-12-13") + H, "| covers the last outcome:", ghi >= E + H48 - H and hi >= E + H48 - H)
        prev, gaps, big = None, [], (0, None)
        for (t,) in db.execute("SELECT ts FROM c WHERE ts >= ? AND ts < ? ORDER BY ts", (S, E + H48)):
            if prev is not None and t - prev > big[0]: big = (t - prev, prev)
            if prev is not None and t - prev > 2 * H: gaps.append((iso(prev), iso(t)))
            prev = t
        gg, prev = (0, None), None
        for (t,) in db.execute("SELECT ts FROM g WHERE ts >= ? AND ts < ? ORDER BY ts", (S, E + H48)):
            if prev is not None and t - prev > gg[0]: gg = (t - prev, prev)
            prev = t
        print(f"longest silence: launches {big[0] // 60} min at {iso(big[1])}, graduations {gg[0] // 60} min at {iso(gg[1])}; gaps over 2 h: {gaps or 'none'}")
        if gaps: print("STOP: a gap over 2 h changes the period, this recount does not handle it"); return
        # Flag A: one pass per creator, launches in order of time
        A, parts, days, flag_a = Tally(), {"before 24.12": Tally(), "24-28.12": Tally()}, defaultdict(Tally), {}
        want = {r["mint"] for r in lines(root + "/flagb") if r.get("mint")}
        cur, win, won = None, None, None
        q = db.execute("SELECT c.creator, c.ts, c.mint, g.ts FROM c LEFT JOIN g ON g.mint = c.mint ORDER BY c.creator, c.ts")
        def group(rows):                                       # launches of one creator; same-second launches do not count for each other
            win, won, i = deque(), deque(), 0
            while i < len(rows):
                j, t = i, rows[i][1]
                while j < len(rows) and rows[j][1] == t: j += 1
                while win and win[0] < t - H48: win.popleft()
                while won and won[0][0] < t - H48: won.popleft()
                f = len(win) >= 3 and not any(gt < t for _, gt in won)
                for c, _, m, gt in rows[i:j]:
                    if S <= t < E:
                        g = gt is not None and t <= gt <= t + H48
                        A.add(c, f, g); parts["24-28.12" if t >= U("2026-12-24") else "before 24.12"].add(c, f, g); days[time.strftime("%d", time.gmtime(t))].add(c, f, g)
                        if m in want: flag_a[m] = f
                for c, _, m, gt in rows[i:j]:
                    win.append(t)
                    if gt is not None: won.append((t, gt))
                i = j
        buf = []
        for row in q:
            if buf and row[0] != buf[0][0]: group(buf); buf = []
            buf.append(row)
        if buf: group(buf)
        # Flag B: the collector's sample, first computation of a mint, only rows whose T is the launch time
        rows = sorted((r for r in lines(root + "/flagb") if "mint" in r and S <= int(r.get("T") or 0) < E), key=lambda r: int(r.get("computed_at") or 0))
        B, AB, Bp, seen, cnt, hours = Tally(), Tally(), {"before 24.12": Tally(), "24-28.12": Tally()}, set(), defaultdict(int), defaultdict(lambda: [0, 0])
        for r in rows:
            m, T = r["mint"], int(r["T"]); first = one("SELECT ts, creator FROM c WHERE mint=?", m)
            if m in seen or (first and first[0] != T): cnt["repeat"] += 1; continue
            seen.add(m); hours[int(r["hour"])][0] += 1; hours[int(r["hour"])][1] += not r.get("ok")
            if not first: cnt["not in archive"] += 1
            elif first[1] != r["creator"]: cnt["other creator"] += 1
            if int(r.get("computed_at") or 0) < AMEND: cnt["before amendment"] += 1; continue
            if not r.get("ok"): cnt["failed"] += 1; continue
            if int(r["computed_at"]) < T: cnt["computed before launch"] += 1
            if int(r["computed_at"]) - T > 3 * H: cnt["later than 3 h"] += 1
            k = one("SELECT count(*) FROM c WHERE creator=? AND ts>=? AND ts<? AND mint<>?", r["creator"], T - H48, T, m)[0]
            if k > 2: cnt["over 2 prior launches"] += 1
            x = r["result"]; f = bool(x["flag_b"])
            if f != bool(x.get("cond_chain") or x.get("cond_hidden") or x.get("cond_serial")): cnt["flag differs from its conditions"] += 1
            for c in ("cond_chain", "cond_hidden", "cond_serial"): cnt[c] += bool(x.get(c))
            g = one("SELECT ts FROM g WHERE mint=?", m); g = bool(g and T <= g[0] <= T + H48)
            B.add(r["creator"], f, g); Bp["24-28.12" if T >= U("2026-12-24") else "before 24.12"].add(r["creator"], f, g)
            if m in flag_a: AB.add(r["creator"], f or flag_a[m], g)
        full = [h for h in range(S, E, H)]
        print("flag B rows:", dict(cnt), "| hours with rows", sum(h in hours for h in full), "of", len(full), "| fewer than 84:", sum(hours[h][0] < 84 for h in full if h in hours),
              "| more:", sum(v[0] > 84 for v in hours.values()), "| over 5% failed:", sum(f / n > .05 for n, f in hours.values() if n))
        a, b, ab = A.out(), B.out(), AB.out()
        show("FLAG A", a); show("FLAG B", b); show("A or B (not tested)", ab)
        print("-- not registered, description only --")
        for k, v in parts.items(): show("A " + k, v.out())
        for k, v in Bp.items(): show("B " + k, v.out())
        print("A by day, share flagged / RR:", " ".join(f"{d}:{100 * o['coverage']:.0f}%/{o['rr']:.2f}" for d, o in sorted((d, t.out()) for d, t in days.items()) if o.get("rr")))
        if report:
            R, bad = json.load(open(report)), 0
            for name, mine in (("flag_a", a), ("flag_b", b), ("a_or_b", ab)):
                for k in ("n", "n_flagged", "grad_flagged", "grad_unflagged"):
                    if R[name][k] != mine[k]: bad += 1; print("DIFFERENT", name, k, "report", R[name][k], "recount", mine[k])
                print(name, "bootstrap interval", [round(x, 3) for x in R[name]["rr_ci"] or []], "| formula", [round(x, 3) for x in mine.get("ci_formula") or []])
            print("COUNTS MATCH" if not bad else f"COUNTS DIFFER: {bad}", "| extension", R["extension_s"], "| verdicts:", {k: (R[k]["pass"], R[k]["binding"]) for k in ("flag_a", "flag_b")})
    finally:
        db.close(); os.path.exists(tmp) and os.remove(tmp)


if __name__ == "__main__":
    main(*sys.argv[1:3])
