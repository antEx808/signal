# Did SIGNAL's warning flags separate dead pump.fun launches from the rest? Results

**One warning passed, one did not.** The serial-creator flag passed the test we registered before it began. The hidden-funding flag
did not: tokens that carried it graduated more often, not less. (Launches with "…pump" addresses, 15–28 December 2026.)

Registered 2026-12-13 23:47 UTC ([commit `ccefdd03`](https://github.com/antEx808/signal/commit/ccefdd03af8a4ea84edcda6786f16980199845c3), [rules](PREREG_flags_2026-12.md)), [amendment 1](PREREG_flags_2026-12_amendment_1.md) on 2026-12-14, before the period. Period: launches created
2026-12-15 00:00 – 2026-12-28 23:59 UTC. Outcome: graduated within 48 h of creation. Outcomes were first read on 2027-01-01 after
00:20 UTC; the registered read date was 2026-12-31 23:59 UTC. Code: [`aa77594`](https://github.com/antEx808/signal/commit/aa775946e562c6145d01300128358ac896ed3854).

## 1. Verdicts

| | Flag A: serial creator | Flag B: hidden funding (new creator wallets only) |
|---|---|---|
| Population | 520,695 launches (all in our archive) | 28,216 sampled launches (fresh wallet, ≤ 2 prior launches) |
| Carry the flag (coverage) | 262,539 = 50.4% | 6,783 = 24.0% |
| Graduated within 48 h, flagged | 1,395 = 0.53% | 320 = 4.72% |
| Graduated within 48 h, not flagged | 7,425 = 2.88% | 670 = 3.13% |
| RR (flagged ÷ not flagged), 95% interval by creator | 0.185 (0.163–0.208) | 1.51 (1.32–1.72) |
| Missed graduates: graduates that carried the flag. For them the warning was wrong | 15.8% | 32.3% |
| Rule 1: upper end of the interval < 0.5 | yes | **no** |
| Rule 2: coverage ≥ 20% | yes | yes |
| Rule 3: missed ≤ 20% | yes | **no** |
| **Verdict** | **PASS** | **FAIL** (rules 1 and 3) |

"A or B" (reported, not tested) equals Flag B here. Flag A was known for all 28,216 tokens of the sample and was off for every one of
them: the sample takes only creators with ≤ 2 prior launches, and Flag A needs 3 or more (both count the same 48 hours in the same archive).
"Missed graduates" is the registered name of this measure. Flag B's verdict is about its eligible population only and says nothing about
creators with ≥ 3 prior launches, which Flag A covers.

**What changes.** As registered, Flag B now shows only the plain fact and loses every word that implies risk. Flag A stays.

## 2. What the test covered

SIGNAL's collector records only launches whose token address ends in "pump". Every number here is about those launches, not about all
pump.fun launches. About 60% of pump.fun launches seen by our full indexer from December 25 to 28 UTC had addresses ending in "pump"
(share of unique mints created by the pump.fun mint authority; single days between 55% and 65%). This describes what the test covered;
it is not a base rate and does not change the test's rules.
Creators launching many tokens use other addresses more often, so the most prolific ones are under-represented here, and Flag A's result
may differ on the full set. We did not know this when we registered the test.

## 3. Data quality

- No gap over 2 h in the archive, neither in the period nor in the 48 h after it (the longest pause between two launches was under a minute), so the period was not extended; launches excluded for gaps: 0.
- Flag B: all 336 hours have samples; failed checks 0; hours with over 5% failed checks 0; outages over 6 h: none.
  8 hours have 83 rows instead of 84: 8 repeated rows of a mint with a later time were dropped (known since f8c3b82).
- Half of Flag B's checks were done within 50 minutes of the launch; none later than 3 h.
- The flag files were hashed in an [open log](https://github.com/antEx808/signal/tree/test-log/research/test-log) during the test. Before counting, 94 recorded hashes were checked on the server: all matched
  (2027-01-01 00:07:39 UTC). Counted on one snapshot, SHA-256 `22a9d0bdb2d889083a4f93b7f34425afc9da8464fcb24b027e315b617528c963`.
- A second program ([recount_flags_2026-12.py](recount_flags_2026-12.py)), written before the result was seen and sharing no code with the first, recounted everything from the same snapshot:
  every count is equal (one line, a table index for speed, was added to it after the first numbers were seen; its output on test data is
  the same with and without it). Its intervals, by a formula instead of resampling, are 0.163–0.209 and 1.32–1.72. It does not re-check the
  funding paths themselves: it takes them from the collector.

## 4. Changes during the test

- Amendment 1 (2026-12-14): funder = fee payer of the earliest native-balance increase.
- Code: `f8c3b82` (2026-12-14, before the period: archive repeats never duplicate a sample row); `2add5a2` and `aa77594` (24 December
  Hawaii time, before any outcome was read: reporting completed, rules unchanged).
- Rows computed before amendment 1 among the test data: 0.

## 5. Not registered: what we saw afterwards

These are descriptions. They prove nothing and are the reason for the next test.
- The period includes holidays. Flag A before 24 December: RR 0.19; 24–28 December: 0.17; single days 0.14–0.29. Flag B: 1.41 and 1.71.
- Flag B joined three conditions, and they behaved differently (graduated within 48 h; 3.1% without
  the flag; one token can meet more than one
  condition, and these counts still include the 8 repeated rows that the test dropped):
  - chain of two or more fresh wallets: 291 of 3,581 = 8.1%;
  - no source found: 24 of 931 = 2.6%;
  - the money came from a wallet that had already funded 5 or more launches, none of which had graduated: 8 of 2,347 = 0.34%.
- The last one looks strong, but we picked it after seeing the result. It gets its own registration and new days.

## 6. Pilot (not test data)

Same code on launches from 2026-12-12 22:00 to 2026-12-14 23:59 UTC, computed after the test. It gives no verdict.

| | Flag A | Flag B |
|---|---|---|
| Launches | 77,088 | 2,480 |
| Flagged | 38,027 = 49.3% | 412 = 16.6% |
| Graduated within 48 h, flagged / not | 247 = 0.65% / 1,092 = 2.80% | 32 = 7.8% / 86 = 4.2% |
| RR (95% interval) | 0.23 (0.19–0.28) | 1.87 (1.21–2.72) |
| Missed graduates | 18.4% | 27.1% |

Our archive was younger than 48 h during the pilot, so Flag A saw only part of some creators' history. The Flag B collector covered the
launches from 2026-12-13 12:00 UTC. 525 rows computed before amendment 1 was deployed are left out.

## 7. Limits

- Graduated is not profitable, and not graduated is not proof of bad intent. A creator can push a token off the curve with its own money.
- About 97 of 100 launches WITHOUT Flag A did not graduate either. No flag is not a good sign by itself.
- Two weeks of one month, launches with "…pump" addresses only.
- Flag B reads funding paths by rule; it does not prove who controls a wallet.

Facts, not advice. The decision and the risk are yours.
