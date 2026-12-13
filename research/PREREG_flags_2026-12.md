# Pre-registration: do SIGNAL's warning flags separate dead launches from the rest?

Version 1.2.1 · status: **draft until merged into `main`**. The commit that merges this file into `main` is the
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

**T = the block time of the first pump.fun Create/CreateV2 transaction for the mint.** The creator is the fee
payer of that transaction, whatever happens to the mint or its authorities later. Both flags use only information whose
block time is **≤ T**. Card facts from the first 10 minutes (early buyers, first-second buyers, creator selling)
are not part of this test.

## Flags

**Flag A — serial creator.** In the 48 h before T, the creator launched **≥ 3 other pump.fun tokens** and **none**
of them graduated **before T** (archive data only).

**Flag B — hidden funding.** Eligible tokens: the creator launched **≤ 2** other tokens in the 48 h before T, and
the creator wallet's first transaction is **< 24 h before T**. Only transactions with block time ≤ T are used.

Definitions:
- *Fresh*: the wallet's first transaction is < 24 h before T.
- *Funder of a wallet*: the sender of the **earliest plain SOL transfer** (System Program `transfer`, outer or
  inner instruction) into that wallet. A wallet with no such transfer has no funder.
- *Single-use* (for a wallet in the chain): in the 48 h before T, besides the next wallet down the chain, it sent
  SOL to at most one other wallet.
- *Chain*: start at the creator; step to its funder while that funder is fresh and single-use, at most 3 steps.
  The **top wallet** is the last wallet reached (the creator itself if no step is taken). The number of steps is
  the chain length.
- *Source*: the funder of the top wallet, if it has one. If the source sent SOL to more than 200 wallets in the
  48 h before T, it is treated as an exchange or service and condition 3 does not apply.

Flag B is on when any of these holds:
1. Chain length **≥ 2**.
2. **Hidden origin:** the top wallet has **no funder** (its SOL arrived only by other means: swaps,
   program payouts, bridges).
3. **Serial source:** the source, in the 48 h before T, sent SOL to wallets that launched **≥ 5** pump.fun tokens
   before T in total, **none** of which graduated before T.

Look-ahead rule: funding transfers, sibling launches and sibling graduations dated after T are ignored.

## Data

The live card computes the funding chain on request for any eligible token a user checks. The **test** uses only
the sampled tokens below, computed by the collector under the rules of this document; card results are not test data. The card and the
collector share the same chain-computation code (`src/funding.py`); the collector runs it as of T, the card as of
the moment of the request. The pilot exercises both paths.

- Population: every pump.fun creation in our archive created **2026-12-15 00:00 – 2026-12-28 23:59 UTC**.
- Outcome (single primary endpoint): **graduated within 48 h of T** (MigrateV2 by the pump.fun migration account,
  from our archive). Outcomes are read on or after **period end + 72 hours** (48 h outcome window + 24 h buffer):
  2026-12-31 23:59 UTC for the base period. Any extension of the period moves this read date by the same amount.
- Flag A: computed for **every** token in the population.
- Flag B sample, **stratified by UTC hour**: in each hour, every eligible token gets the score
  `int(sha256(mint)[:8], 16)`; the **84 lowest scores** are selected (all of them if fewer are eligible), i.e. up
  to 2,016 per day spread evenly over the day. Selection depends only on the mint address, so it is reproducible by anyone
  and not controllable by the team. Flag B is computed within 3 hours after T by the archive collector, with the
  look-ahead rule above; the computation time is stored.
- Data-quality gates:
  - An archive gap longer than 2 hours extends the period by the same length, and the gap is reported.
  - Tokens whose 48 h outcome window overlaps an archive gap longer than 2 hours are excluded; the count is reported.
  - If more than 5% of Flag B checks fail in any 1-hour window, that is a data-quality event and is reported.
    A failed check is retried up to 3 times within 24 hours of T (inside the RPC history window); if it still
    fails it is excluded and counted.
  - Tokens created during an RPC outage longer than 6 hours are excluded from the Flag B sample and counted; the
    population window is not extended for an RPC outage. No other provider is mixed in during the period.

## Measures

For each flag, inside its own population (control = tokens of the same population without the flag):
- `rate_flagged`, `rate_unflagged`: share graduated within 48 h of T.
- **RR** = rate_flagged / rate_unflagged (lift of the flag on graduation), 95% bootstrap interval resampled **by
  creator** (10,000 resamples, seed 7).
- **Coverage**: share of tokens in the population that carry the flag.
- **Missed graduates**: share of the population's graduates that carry the flag.

## Pass rules

A flag passes when all three hold:
1. **Primary:** the upper end of the 95% interval of RR is **below 0.5**.
2. Coverage **≥ 20%**.
3. Missed graduates **≤ 20%**.

Flags A and B are judged separately. "A or B" is reported but not tested.

**Flag B's verdict is conditional on its eligible population** (fresh creator wallet, ≤ 2 prior launches). It says
nothing about creators with ≥ 3 prior launches, which Flag A covers. Headlines about Flag B must state this.

The report shows, for each flag, which of the three rules was the binding one.

## Power (computed before data)

Assumptions: base graduation rate 2.5%, flag coverage 30%, simple binomial simulation (the creator-clustered
bootstrap will be somewhat wider). Probability that the primary rule passes:

| Sample (Flag B) | true RR 0.25 (4× fewer) | true RR 0.33 (3× fewer) | true RR 0.40 |
| --- | --- | --- | --- |
| ~14,000 (1,000/day) | 0.96 | 0.64 | 0.22 |
| ~28,000 (2,000/day) | 1.00 | 0.93 | 0.45 |

The creator-clustered bootstrap is wider than this simulation; we expect real power about 5–10 points lower,
i.e. ~85–90% for a true RR of 0.33 at 2,000/day. Hence 2,000/day. Flag A uses the full population (hundreds of thousands of tokens), so its power is not a concern.
RPC budget: ~15–25 calls per Flag B check, i.e. ~30–50 thousand calls/day (≈0.5 calls/s on average), on a free
plan with 10 requests/s and no monthly cap (provider's pricing page, checked 2026-12-13); the collector is
limited to 1 request/s.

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
- The earliest-transfer heuristic can be gamed by a decoy first transfer from a clean wallet. Flag B is a heuristic,
  not proof of who controls a wallet.
- The earlier 1-day observation (serial creators ~0.9% vs ~2.6%) motivated Flag A and is not part of this data.
