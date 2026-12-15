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
    fr.add_argument("--dir", default="archive"); fr.add_argument("--start", required=True); fr.add_argument("--end", required=True)
    fr.add_argument("--boot", type=int, default=10_000); fr.add_argument("--out", default="flags_report.json")
    ac = sub.add_parser("accuracy", help="accuracy page numbers rebuilt from public files (spec v0.3)")
    ac.add_argument("--data", required=True); ac.add_argument("--as-of", required=True, help="UTC, e.g. 2027-01-01T00")
    ac.add_argument("--boot", type=int, default=10_000); ac.add_argument("--commit", default=None, help="default: git HEAD of this checkout")
    ac.add_argument("--out", default="accuracy.json"); ac.add_argument("--html", help="also write the page here")
    ac.add_argument("--demo", action="store_true", help="stamp the page DEMO (synthetic data)")
    dx = sub.add_parser("dataset", help="open dataset: export from the archive, or validate a folder")
    dx.add_argument("action", choices=["export", "validate"]); dx.add_argument("--out", required=True)
    dx.add_argument("--archive", default="archive"); dx.add_argument("--start"); dx.add_argument("--as-of")
    dx.add_argument("--commit", default="unknown")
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
        r = fr_run(a.dir, utc(a.start), utc(a.end), a.boot)
        Path(a.out).write_text(json.dumps(r, indent=1, default=str))
        for k in ("flag_a", "flag_b"):
            x = r[k]
            print(k, "n", x["n"], "flagged", x["n_flagged"], "rate_f", x["rate_flagged"], "rate_u", x["rate_unflagged"],
                  "RR", x["rr"], "CI", x["rr_ci"], "coverage", x["coverage"], "missed", x["missed"], "PASS" if x["pass"] else "FAIL", x["binding"])
        print("gaps", r["gaps"], "| flag_b failed", r["flag_b"]["failed"], "conditions", r["flag_b"]["conditions"],
              "hours", r["flag_b"]["hours"], "skipped", r["flag_b"]["hours_skipped"], "median delay s", r["flag_b"]["median_delay_s"])
        return 0
    if a.cmd == "accuracy":
        import calendar, json
        from pathlib import Path
        from src.study.accuracy import compute
        as_of = calendar.timegm(time.strptime(a.as_of, "%Y-%m-%dT%H" if "T" in a.as_of else "%Y-%m-%d"))
        here = Path(__file__).resolve().parents[1] / "research"
        if not a.commit:
            import subprocess
            q = lambda *c: subprocess.run(["git", *c], cwd=here.parent, capture_output=True, text=True).stdout.strip()
            a.commit = q("rev-parse", "HEAD") or "unknown"
            if q("status", "--porcelain", "--untracked-files=no"): a.commit += "+uncommitted"
        r = compute(a.data, as_of, code_commit=a.commit, spec_path=here / "ACCURACY_PAGE_SPEC.md",
                    prereg_path=here / "PREREG_flags_2026-12.md", n_boot=a.boot)
        Path(a.out).write_text(json.dumps(r, indent=1, sort_keys=True))
        for e in r["confirmatory"]:
            m = e["main"]
            print(f'{e["population"]:6} flag {e["flag"]} {e["hours"]}h {e["window"]:>3}: n={m["n"]} coverage={m["coverage"]} '
                  f'wrongly_flagged_graduates={m["graduates_wrongly_flagged"]} RR={m["rr"]} CI={m.get("rr_ci")} {m.get("rr_note", "")}')
        print("manifest output_sha256", r["manifest"]["output_sha256"])
        if a.html:
            from src.web.accuracy_page import render
            Path(a.html).write_text(render(r, demo=a.demo)); print("page", a.html)
        return 0
    if a.cmd == "dataset":
        import calendar, json
        from src.study import dataset as ds
        if a.action == "export":
            utc = lambda x: calendar.timegm(time.strptime(x, "%Y-%m-%dT%H" if "T" in x else "%Y-%m-%d"))
            if not (a.start and a.as_of): sys.exit("export needs --start and --as-of")
            m = ds.export(a.archive, a.out, utc(a.start), utc(a.as_of), a.commit)
            print("files", len(m["files"]), "schema", m["schema_version"])
        v = ds.validate(a.out)
        print("rows", v["rows"], "errors", len(v["errors"]))
        for e in v["errors"][:20]: print(" ", e)
        return 1 if v["errors"] else 0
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
