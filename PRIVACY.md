# Privacy

**Short version: SIGNAL has no accounts, no cookies, no analytics and no request logs. We do not store who you are or what you checked.**

Last updated: 2026-12-31

## Website and API (scan.zone808.app)

- **What we receive:** the token address you submit and, like any website, your IP address.
- **IP address:** kept **in server memory only, for 10 seconds**, to enforce the limit of one check per 10 seconds. It is never written to disk and is deleted from memory once those 10 seconds pass.
- **Token address:** used to run the check. The result is cached in memory for 60 seconds so repeated checks of the same token are fast. The cache holds token addresses and results, not who asked.
- **No request logs:** the web server's access logging is turned off. When a check fails, the service log records only the first 8 characters of the token address and the type of error, with no IP address and no user information.
- **No cookies, no trackers, no third-party scripts.**
- **No sale or sharing of data.** We do not sell, rent or share your data with anyone. Because we do not store personal data, there is nothing stored about you to access, correct or delete.

## Telegram bot (@signal_check_sol_bot)

- **What we receive:** the messages you send to the bot (or that mention it in a group), your Telegram chat ID and your Telegram language setting, which picks the card language.
- **Chat ID:** kept **in memory only, for 10 seconds**, to enforce the rate limit. Never written to disk.
- **Messages:** read to find a token address, then discarded. We do not store them.
- In groups the bot only sees commands addressed to it (Telegram privacy mode is on), not the rest of the conversation.
- Telegram itself handles your messages under [Telegram's privacy policy](https://telegram.org/privacy).

## Blockchain data

SIGNAL reads **public** Solana blockchain data (transactions, wallet addresses, balances) and keeps its own archive of pump.fun token launches and graduations. This data is public by nature and is not linked to you.

## Hosting

The service runs on a rented server in the United States, operated by an individual developer. HTTPS certificates come from Let's Encrypt; DNS for the domain is run by Cloudflare, page traffic does not go through it.

## Contact

Questions: open an issue at https://github.com/antEx808/signal/issues. Security reports: see [SECURITY.md](https://github.com/antEx808/signal/blob/main/SECURITY.md).
