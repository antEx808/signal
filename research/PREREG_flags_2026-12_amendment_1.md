# Amendment 1 to PREREG_flags_2026-12

**Date:** 2026-12-14 (UTC)
**Applies to:** version 1.2.1, registered in commit `ccefdd03af8a4ea84edcda6786f16980199845c3` (2026-12-13 23:47:07 UTC)
**Status:** registered when this file is merged into `main`, before the test period starts (2026-12-15 00:00 UTC).

## Reason

The pilot (Flag B collector started 2026-12-13 23:58 UTC on archive data from 2026-12-13 12:00 UTC) showed that the
registered definition of *funder* (sender of the earliest plain System Program `transfer`) misses common funding
paths: closing a wrapped-SOL token account onto the wallet, withdrawing a stake account to it, and program payouts.
In these cases the paying wallet is visible as the transaction's fee payer, but it is not the sender of a plain
`transfer`, so the registered rule classified the origin as "hidden" (14 of the first 22 sampled tokens).
Two inspected examples: 0.576 SOL arrived by wrapped-SOL account closure paid by another wallet; 0.75 SOL arrived
by stake withdrawal paid by another wallet. The code matched the registered rules; the rules did not match the
intended meaning ("its SOL arrived only by other means: swaps, program payouts, bridges").

## Change

Two definitions of Flag B are replaced. Nothing else changes.

**Funder of a wallet (new).** Consider the wallet's transactions with block time ≤ T in which the wallet's
**native SOL balance increased** (`postBalances[i] > preBalances[i]` for the wallet's account index; token balances,
including wrapped-SOL token accounts, are not native SOL). Take the earliest by block time; ties in block time are
broken by the transaction's first signature, ascending. The funder is that transaction's **fee payer**. If the fee
payer is the wallet itself, the wallet has no funder. The wallet's full visible history up to T is searched.

**Flag B condition 2 — Hidden origin (new).** The top wallet has **no transaction with block time ≤ T in which its
native SOL balance increased**, so no funder can be identified from its visible history.

Unchanged, stated for clarity: "sent SOL to" in the *single-use* and *source* definitions and in condition 3 still
means plain System Program `transfer` instructions; chain, single-use, source, exchange threshold, condition 1,
condition 3, eligibility, look-ahead rule, sampling plan, power calculation, pass rules and read date are unchanged.

## Effect

Condition 2 now fires only when no balance-increasing transaction exists before T, not when the funding transaction
is non-standard. Its pilot rate is expected to drop substantially; this is the intended behaviour.

## Pilot data

Rows computed before the code implementing this amendment was deployed (old funder definition) are kept, marked
by their computation time, reported separately, and are not test data. The code change is in the same merge as this
file; its deployment time is reported.

## Known limit added

"Sent SOL to" (plain transfers) and "funder" (any native balance increase) are now defined asymmetrically on
purpose: counting every balance increase as "sent" would make any wallet that bought a token look as if it paid the
bonding curve and fee accounts, breaking the single-use test.
