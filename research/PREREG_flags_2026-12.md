# Pre-registration: do SIGNAL's warning flags separate dead launches from the rest?

Status: **draft, written before any outcome data for the test period exists.**
Committed to this repository before the test period starts; the commit time is the registration time.
Nothing below may be changed after that commit. Any later change is a new, separately dated document.

## Question

pump.fun tokens rarely graduate (≈2–3%). SIGNAL shows two warnings on its token card.
Do tokens carrying a warning graduate much less often than tokens without it, and how many graduates would a
trader skip by ignoring warned tokens?

## Flags (exactly as the card computes them)

**Flag A — serial creator.** At the moment the token is created, its creator had launched **≥ 3 other tokens in
the previous 48 hours and none of them graduated** (card group `serial_fail`). Computed only from data dated
before the token's creation (our archive), so there is no look-ahead.

**Flag B — hidden funding.** Computed only for tokens whose creator had **≤ 2 other tokens** in the previous 48 h
and whose wallet is younger than 24 h at launch (the cases where the card runs the funding check).
Flag B is on when the card would show ⚠️ on the 🔗 line:
- SOL reached the creator through **≥ 2 single-use fresh wallets**, or
- the original source is **hidden** (no plain SOL transfer visible into the top fresh wallet), or
- the source wallet also funded creators with **≥ 5 tokens and 0 graduated**.

## Data

- Population: every pump.fun creation in our archive (`archive/creations`), created
  **2026-12-15 00:00 UTC – 2026-12-28 23:59 UTC** (14 days).
- Outcome: **graduated within 48 h of creation** (`archive/graduations`, MigrateV2 by the pump.fun migration account).
  Outcomes are read on 2026-12-31 or later.
- Flag B needs live RPC calls, so it is collected on a **random sample of up to 300 eligible tokens per day**,
  checked 10–30 minutes after creation by the archive collector, and stored with the time it was computed.
  The sample is drawn with a fixed seed from tokens that meet the Flag B eligibility rule.
- Data-quality gate: if the archive has a gap longer than 2 hours inside the period, the period is extended by
  the same number of days, and the gap is reported.

## Measures

For each flag, within its own population:
- `rate_flagged`, `rate_unflagged` — share that graduated within 48 h.
- **Relative rate** `RR = rate_flagged / rate_unflagged`, with a 95% bootstrap interval resampled **by creator**
  (2,000 resamples, seed 7), because one creator's tokens are not independent.
- **Coverage** — share of all tokens in the population that carry the flag.
- **Missed graduates** — share of all graduates in the population that carry the flag.

## Pass rules (decided now)

A flag **passes** when all three hold:
1. **Primary:** the upper end of the 95% interval of RR is **below 0.5**: flagged tokens graduate at most half as often.
2. Coverage **≥ 20%**: the flag removes a meaningful share of launches.
3. Missed graduates **≤ 20%**: ignoring flagged tokens skips at most one graduate in five.

Flag A and Flag B are judged separately. A combined filter (A or B) is reported but is not a pass/fail test.

## What we publish either way

The numbers above for both flags, the pass/fail verdict, the data gaps, and this document's commit link.
If a flag fails, the card keeps showing it only as plain fact (e.g. "377 other tokens, none graduated") and drops
any wording that implies risk, and we say so publicly.

## Known limits

- "Graduated" is not "profitable": a graduated token can still dump. This test is about filtering dead launches.
- Free RPC history is about 2 days, so Flag B only sees fresh wallets; that is why it is limited to fresh creators.
- The earlier 1-day observation (serial creators graduate ~0.9% vs ~2.6% on average) motivated Flag A and is
  **not** part of this test's data.
