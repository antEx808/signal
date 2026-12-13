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
