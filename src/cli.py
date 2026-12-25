"""python -m src.cli <command>

Commands: web, bot, archive, creator-study.
Secrets only via environment variables: SHYFT_API_KEY (Solana RPC), TELEGRAM_BOT_TOKEN (bot).
Never put keys in files, code or chat."""
import argparse, os, sys, time
from src.adapters.base import RateLimiter
from src.adapters.helius_rpc import HeliusRpcClient
from src.config import load_config


def _rpc(rps):
    key = os.environ.get("SHYFT_API_KEY")
    if not key:
        sys.exit("Set SHYFT_API_KEY in the environment.")
    # prices are kept in SOL per token (provider = 1.0)
    return HeliusRpcClient(rpc_url=f"https://rpc.shyft.to?api_key={key}", use_gtfa=True,
                           sol_price_provider=lambda _ts: 1.0, rate_limiter=RateLimiter(rps, 1.0))


def _log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), m, flush=True)


def _index():
    """Our pump.fun archive as a creator index (SIGNAL_ARCHIVE_DIR, default ./archive)."""
    from src.funding import CreatorIndex
    d = os.environ.get("SIGNAL_ARCHIVE_DIR", "archive")
    idx = CreatorIndex(d).refresh()
    _log(f"creator index: {len(idx)} tokens from {d}")
    return idx


def main(argv=None):
    ap = argparse.ArgumentParser(prog="signal")
    sub = ap.add_subparsers(dest="cmd", required=True)
    wb = sub.add_parser("web", help="SIGNAL check web page (runs forever)")
    wb.add_argument("--port", type=int, default=8080)
    sub.add_parser("bot", help="SIGNAL check Telegram bot (runs forever)")
    ar = sub.add_parser("archive", help="archive of pump.fun creations, graduations and early trades (runs forever)")
    ar.add_argument("--dir", default="archive"); ar.add_argument("--once", action="store_true")
    ar.add_argument("--interval", type=int, default=600)
    fb = sub.add_parser("flagb", help="Flag B sample collector for the registered flag test (runs forever)")
    fb.add_argument("--dir", default="archive"); fb.add_argument("--per-hour", type=int, default=84)
    fb.add_argument("--since", help="first UTC hour to process, e.g. 2026-12-12T00"); fb.add_argument("--once", action="store_true")
    fb.add_argument("--interval", type=int, default=600)
    fr = sub.add_parser("flags-report", help="analysis of the registered flag test")
    fr.add_argument("--dir", default="archive"); fr.add_argument("--start", required=True); fr.add_argument("--end", required=True, help="EXCLUSIVE end, e.g. 2026-12-29T00 for a period ending 28.12 23:59")
    fr.add_argument("--boot", type=int, default=10_000); fr.add_argument("--out", default="flags_report.json")
    fr.add_argument("--amendment-deployed", help="UTC time the amendment-1 code was deployed, e.g. 2026-12-14T02 (default: its registration commit)")
    cs = sub.add_parser("creator-study", help="pre-registered creator-reputation study on the last 2 days")
    cs.add_argument("--out", default="creator_study.json")
    a = ap.parse_args(argv)
    cfg = load_config()

    if a.cmd == "web":
        from src.bot.telegram_bot import Checker
        from src.web.server import serve
        serve(Checker(_rpc(4), cfg, log=_log, disclaimer=False, index=_index()), a.port, log=_log); return 0
    if a.cmd == "bot":
        from src.bot.telegram_bot import Checker, TelegramBot
        tg = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not tg: sys.exit("Set TELEGRAM_BOT_TOKEN in the environment.")
        TelegramBot(tg, Checker(_rpc(4), cfg, log=_log, disclaimer=False, index=_index()), log=_log).run_forever(); return 0
    if a.cmd == "archive":
        from src.archive.collector import Archive, run_forever
        arc = Archive(a.dir, _rpc(5), cfg, log=lambda m: print(m, flush=True))
        if a.once: arc.cycle(); return 0
        run_forever(arc, a.interval); return 0
    if a.cmd in ("flagb", "flags-report"):
        import calendar, json
        from pathlib import Path
        utc = lambda x: calendar.timegm(time.strptime(x, "%Y-%m-%dT%H" if "T" in x else "%Y-%m-%d"))
    if a.cmd == "flagb":
        from src.funding import CreatorIndex
        from src.study.flag_b import FlagBCollector, run_forever as fb_forever
        col = FlagBCollector(a.dir, _rpc(1), CreatorIndex(a.dir).refresh(), per_hour=a.per_hour,
                             since=utc(a.since) if a.since else None, log=_log)
        if a.once: col.cycle(); return 0
        fb_forever(col, a.interval); return 0
    if a.cmd == "flags-report":
        from src.study.flags_report import run as fr_run
        from src.study.flags_report import AMENDMENT1_AT
        amend = utc(a.amendment_deployed) if a.amendment_deployed else AMENDMENT1_AT
        from src.study.flags_report import ReadTooEarly
        try:
            r = fr_run(a.dir, utc(a.start), utc(a.end), a.boot, amendment_at=amend)
        except ReadTooEarly as e:
            sys.exit(("The archive does not cover the end of the period yet. " if not e.covered else "Too early. ")
                     + "Registered read date: " + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(e.read_date))
                     + (f" (period extended by {e.extension // 60} min for archive gaps)" if e.extension else "")
                     + ". No outcome was read, nothing was written.")
        Path(a.out).write_text(json.dumps(r, indent=1, default=str))
        for k in ("flag_a", "flag_b"):
            x = r[k]
            print(k, "n", x["n"], "flagged", x["n_flagged"], "rate_f", x["rate_flagged"], "rate_u", x["rate_unflagged"],
                  "RR", x["rr"], "CI", x["rr_ci"], "coverage", x["coverage"], "missed", x["missed"], "PASS" if x["pass"] else "FAIL", x["binding"])
        x = r["a_or_b"]
        print("a_or_b (not tested, Flag B sample)", "n", x["n"], "flagged", x["n_flagged"], "RR", x["rr"], "CI", x["rr_ci"],
              "coverage", x["coverage"], "missed", x["missed"], "rows without Flag A", x["a_missing"])
        print("graduations:", r["graduations_source"])
        b = r["flag_b"]
        print("period end", time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(r["window"][1])), "extension min", r["extension_s"] // 60,
              "| population gaps", r["population_gaps"], "| outcome gaps", r["gaps"])
        print("flag_b failed", b["failed"], "hours >5% failed", len(b["hours_failed_over_5pct"]), "outage hours", len(b["outage_hours"]),
              "excluded outage", b["excluded_outage"], "creations in outage hours (all)", b["creations_in_outage_hours"],
              "pre-amendment rows", b["pre_amendment_rows"], "excluded gap", b["excluded_gap"])
        print("conditions", b["conditions"], "hours", b["hours"], "skipped", b["hours_skipped"], "median delay s", b["median_delay_s"])
        return 0
    if a.cmd == "creator-study":
        from src.study.creator_rep import run
        r = run(_rpc(12), int(time.time()), a.out, log=lambda m: print(m, flush=True))
        print(f"test tokens {r['n_test']}, base graduation rate {(r['base_rate'] or 0):.2%}")
        for g, d in r["groups"].items():
            print(f"{g:12s} n={d['n']:6d} creators={d['creators']:6d} graduated={d['graduated']:5d} rate={(d['rate'] or 0):.2%}")
        print("PRIMARY (proven lift CI low > 2):", "PASS" if r["primary_pass"] else "FAIL")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
