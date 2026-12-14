# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private report instead:
**Security → Report a vulnerability** on https://github.com/antEx808/signal.

Include what you found, how to reproduce it, and its impact. You will get an acknowledgement within **7 days**.
This is a one-person project with no budget, so there is **no bug bounty**, but valid reports are credited in the
fix commit if you wish.

## In scope

- The code in this repository.
- The live services built from it: https://signalcheck.duckdns.org (web page and `/api/check`) and the Telegram bot @signal_check_sol_bot.
- Leaks of secrets (API keys, bot tokens) in this repository or its history.

## Out of scope

- Denial of service by sheer traffic volume, and rate-limit bypass that only lets you run more free checks.
- Third-party services we depend on (Solana RPC providers, Telegram, DuckDNS, Let's Encrypt, GitHub).
- Findings that need a compromised device or account of the user.
- Disagreements with a card's content: that is data quality, not security. Please open a normal issue.

## Supported versions

Only the latest commit on `main` is supported.
