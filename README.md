# SIGNAL

Open tools for looking at pump.fun tokens on Solana through public on-chain data.

**Live:** https://signalcheck.duckdns.org · Telegram: [@signal_check_sol_bot](https://t.me/signal_check_sol_bot)

> Information, not advice. One warning (serial creator) passed our registered test, hidden funding did not. Graduated does not mean profitable.

## What's in this repository

| Part | What it does |
|---|---|
| `src/web` | **SIGNAL check** web page: paste a token address, get a card with facts about the token |
| `src/bot` | The same card as a Telegram bot, plus the shared `Checker` that builds it |
| `src/archive` | Collector that keeps its own archive of pump.fun creations, graduations and early trades (free RPC history only goes back ~2 days) |
| `src/study` | Pre-registered research studies (creator reputation) |
| `src/catalog`, `src/adapters` | Parsing pump.fun creations and graduations from raw Solana transactions |

Wallet-selection logic (scoring and gates) is developed separately and is not part of this repository.

## What the card shows

- **Creator:** how many other tokens the same wallet launched in the last 48 hours and how many graduated.
- **Graduation:** whether the bonding curve is already filled; ⚡ flags tokens whose whole curve was bought within seconds of creation.
- **Curve:** SOL in the curve and progress to graduation.
- **Funding link:** who sent the first SOL to the creator's wallet, and how many other token creators that same wallet funded in the last 48 h (with their graduation count, from our own archive). Exchange-like funders are skipped.
- **Early buyers:** buyers in the first 10 minutes, the creator's own launch buy, first-second buyers (snipers or bundles), and whether the creator already sold.

### Where it works

- **Web:** https://signalcheck.duckdns.org
- **Telegram, private chat:** send an address to [@signal_check_sol_bot](https://t.me/signal_check_sol_bot)
- **Telegram groups:** add the bot, then `/check <address>` (the bot stays silent otherwise)
- **Inline, any chat:** type `@signal_check_sol_bot <address>` and pick the card
- **JSON API:** `GET https://signalcheck.duckdns.org/api/check?mint=<address>` → `{"mint", "facts", "card", "note"}`; one check per 10 s per client, CORS open

All of it comes from public Solana transactions. No wallet connection, no account, no request logs.

## How it works

- **Creator** = fee payer of the transaction whose program log ends with `Instruction: Create` or `Instruction: CreateV2`.
- **Graduation** = `MigrateV2` signed by the pump.fun migration account.
- Bonding-curve state is reconstructed from the curve's token balance (both the legacy `Create` and the `CreateV2` curve layouts are handled).
- History is read with `getTransactionsForAddress` (paginated, block-time filters) from a Solana RPC that supports it.

## Research so far

Every study is pre-registered: hypothesis, metric and pass/fail rule are written down before the data is pulled.

- **Creator reputation (Dec 2026, 1-day sample):** tokens from creators whose earlier tokens graduated did graduate more often (lift ≈1.7), but the pre-registered bar was not met → **FAIL**. Creators with many recent tokens and no graduations graduated ~0.9% of the time vs ~2.6% on average. Re-tested on our own archive with rules registered first (15–28 Dec 2026, launches with "…pump" addresses): 0.53% of flagged tokens graduated within 48 h vs 2.88% of the rest → **PASS**.

Negative results are published as they are.

## Run

```bash
pip install -r requirements.txt
export SHYFT_API_KEY=...          # only in the environment, never in files
python -m pytest -q
python -m src.cli web --port 8080 # SIGNAL check on 127.0.0.1:8080
python -m src.cli archive         # archive collector (runs forever)
python -m src.cli bot             # Telegram bot, needs TELEGRAM_BOT_TOKEN too
```

On the server the page runs as a systemd service bound to `127.0.0.1`, behind [Caddy](https://caddyserver.com/) for HTTPS:

```
signalcheck.duckdns.org {
	encode gzip
	reverse_proxy 127.0.0.1:8080
}
```

## License

MIT, see `LICENSE`.
