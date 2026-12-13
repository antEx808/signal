# Pre-registration: do SIGNAL's warning flags separate dead launches from the rest?

Version 1.0 · status: **draft until merged into `main`**. The commit that merges this file into `main` is the
registration time. Written before any outcome data for the test period exists.

## Change protocol

- After registration this file is never edited. Any change to the rules is a **new, separately dated amendment
  file** (`PREREG_flags_2026-12_amendment_N.md`) with its reason, committed before the data it affects is read.
- A bug in the *code* found by the pilot is fixed in code; the rules stay as written. Every such fix is listed in
  the final report with its commit.
- Changes to the sampling rate are allowed only before 2026-12-15 00:00 UTC and only by amendment.

## Question

pump.fun tokens rarely graduate (≈2–3%). SIGNAL shows two warnings on its token card. At the moment a token is
created, do tokens carrying a warning graduate much less often than tokens without it, and how many future
graduates would a trader skip by ignoring warned tokens?

## Decision point

**T = the block time of the token's pump.fun Create/CreateV2 transaction.** Both flags use only information whose
block time is **≤ T**. Card facts from the first 10 minutes (early buyers, first-second buyers, creator selling)
are not part of this test.

## Flags

**Flag A — serial creator.** In the 48 h before T, the creator launched **≥ 3 other pump.fun tokens** and **none**
of them graduated **before T** (archive data only).

**Flag B — hidden funding.** Eligible tokens: the creator launched **≤ 2** other tokens in the 48 h before T, and
the creator wallet's first transaction is **< 24 h before T**. Flag B is on when, using only transactions with
block time ≤ T:
- SOL reached the creator through **≥ 2 single-use fresh wallets** (a wallet is single-use if, in the 48 h before
  T, it sent SOL to at most one other wallet; fresh if its first transaction is < 24 h before T), or
- the original source is **hidden**: the top fresh wallet has no plain SOL transfer into it, or
- the source wallet, in the 48 h before T, funded creators whose tokens launched before T number **≥ 5** with
  **0** graduated before T.

Look-ahead rule: funding transfers, sibling launches and sibling graduations dated after T are ignored.

## Data

- Population: every pump.fun creation in our archive created **2026-12-15 00:00 – 2026-12-28 23:59 UTC**.
- Outcome (single primary endpoint): **graduated within 48 h of T** (MigrateV2 by the pump.fun migration account,
  from our archive). Read on or after 2026-12-31 00:00 UTC.
- Flag A: computed for **every** token in the population.
- Flag B sample: an eligible token is selected when `int(sha256(mint)[:8], 16) % 100 < 25` (a fixed 25%
  hash-based draw that nobody can steer), up to **2,000 per UTC day** in creation order. Flag B is computed
  10–60 minutes after T by the archive collector, with the look-ahead rule above; the computation time is stored.
- Data-quality gate: an archive gap longer than 2 hours extends the period by the same number of days, and the
  gap is reported.

## Measures

For each flag, inside its own population (control = tokens of the same population without the flag):
- `rate_flagged`, `rate_unflagged`: share graduated within 48 h of T.
- **RR** = rate_flagged / rate_unflagged (lift of the flag on graduation), 95% bootstrap interval resampled **by
  creator** (2,000 resamples, seed 7).
- **Coverage**: share of tokens in the population that carry the flag.
- **Missed graduates**: share of the population's graduates that carry the flag.

## Pass rules

A flag passes when all three hold:
1. **Primary:** the upper end of the 95% interval of RR is **below 0.5**.
2. Coverage **≥ 20%**.
3. Missed graduates **≤ 20%**.

Flags A and B are judged separately. "A or B" is reported but not tested.

## Power (computed before data)

Assumptions: base graduation rate 2.5%, flag coverage 30%, simple binomial simulation (the creator-clustered
bootstrap will be somewhat wider). Probability that the primary rule passes:

| Sample (Flag B) | true RR 0.25 (4× fewer) | true RR 0.33 (3× fewer) | true RR 0.40 |
| --- | --- | --- | --- |
| ~14,000 (1,000/day) | 0.96 | 0.64 | 0.22 |
| ~28,000 (2,000/day) | 1.00 | 0.93 | 0.45 |

Hence 2,000/day. Flag A uses the full population (hundreds of thousands of tokens), so its power is not a concern.
RPC budget: ~15–25 calls per Flag B check, i.e. ~30–50 thousand calls/day (≈0.5 calls/s on average), on a free
plan with 10 requests/s and no monthly cap; the collector is limited to 1 request/s.

## Pilot (after registration, before the period)

The full pipeline runs on 2026-12-12 to 2026-12-14 archive data to find code bugs. Pilot numbers are published
with the final report and are not part of the test.

## What we publish either way

Both flags' numbers, the verdicts, data gaps, code fixes, amendments, and this file's commit link. If a flag
fails, the card keeps showing it only as plain fact (e.g. "377 other tokens, none graduated") and drops wording
that implies risk, and we say so publicly.

## Known limits

- Graduated is not profitable: a graduated token can still dump. This test is about filtering dead launches.
- Free RPC history covers about 2 days, so Flag B only works on fresh wallets, which is why it is limited to them.
- The earlier 1-day observation (serial creators ~0.9% vs ~2.6%) motivated Flag A and is not part of this data.
