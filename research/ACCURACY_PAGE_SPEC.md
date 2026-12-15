# SIGNAL accuracy page — specification (draft v0.4, 2026-12-14)

Status: design for review. No code deployed. The page will only show data produced
after this spec is fixed; any later change is a new version, old versions stay public.

## 1. What is being measured
SIGNAL does not predict prices. Its flags are **risk claims about a launch**:
"tokens like this one rarely graduate". The page measures whether that claim holds.

- **Unit:** one pump.fun launch (mint). Times are UTC, taken from Solana block times (`blockTime`), never from our clocks.
- **T (systematic sample):** block time of the mint's first Create/CreateV2 transaction; flags computed as of T.
- **T (served cards):** the moment the card was served; flags as shown on the card.
- **Graduation:** a MigrateV2 transaction for the mint by pump.fun's migration account, as recorded in our archive.
- **Outcome (primary, same as the pre-registration):** graduated in (T, T + 48 h]. A served card for a token that
  had already graduated at T is excluded (counted in the funnel).
- **Why not "accuracy %":** only ~1–4 % of launches graduate, so "flag everything" would score ~97 %
  accuracy. Headline metrics are therefore relative, not accuracy.

## 2. Populations (never mixed)
| Population | Source | Used for |
|---|---|---|
| **Systematic sample** (headline) | every launch for flags computable from the archive (Flag A); hourly hash sample (lowest sha256(mint), 84 eligible per UTC hour) for flags that need RPC (Flag B) | all headline numbers |
| **Served cards** | every card the bot / website / API actually returned | shown separately; biased by what users chose to check |

The **full population** for Flag A is every mint in the archive for the period (not the hash sample), with its own
completeness funnel — population vs. sample is exactly what makes the Flag A and Flag B checks different.
**Served cards are not comparable with A/B** (different population and different T): their numbers are never
an argument for or against a flag.

**Deduplication:** one row per mint per population. Systematic sample: by construction (first appearance).
Served cards: the earliest card for a mint is the call; later views are counted, not scored.

**Confirmatory vs exploratory (fixed now, before the test window closes):**
- Confirmatory, exactly as pre-registered: Flag A on the full population @ 48 h; Flag B on the hash sample @ 48 h.
- Everything else is **exploratory** and labelled so on the page: Flag A on the hash sample (like-for-like with B,
  same tokens), a 24 h window (correlated with 48 h, not an independent check), per-week breakdowns, served cards.
  No multiplicity correction; comparisons are descriptive; no "the flag works" claims from exploratory views.

## 3. States of a call (all shown, none hidden)
- `pending` — 48 h window not closed yet (not counted in metrics).
- `graduated` / `not_graduated` — resolved.
- `excluded_gap` — the archive has a gap overlapping the 48 h window (count and list shown).
- `failed_check` — the flag could not be computed (count shown; never silently dropped). The outcome is still known,
  so bounds are computed by assigning the missing flag adversarially: worst case = flagged if it graduated, not
  flagged if it did not; best case = the opposite.
- Receipt timeliness: a call's receipt is **timely** if its daily file was in an OpenTimestamps batch stamped no
  later than T + 2 h (hourly batches plus margin). Late or missing receipts are shown and **marked**, not excluded.

**Sensitivity table (one place):** main numbers (all resolved calls) · failed_check worst / best case ·
timely-receipt calls only.

**Funnel (always shown):** launches in period → in population → resolved → excluded, each reason counted
separately: archive gap; failed check; **graduated before the card was served** (served cards only); repeat view.

## 4. Metrics (per flag, per window: last 7 d, last 30 d, all time)
While the data covers less than 30 days, "30 d" and "all time" are identical; the page says so instead of
showing the same numbers twice as if they were different.
- 2×2 table: flagged / not flagged × graduated / not.
- **Coverage** = share of launches flagged, with a Wilson 95 % CI.
- **Graduates wrongly flagged** = "of N tokens that graduated, M carried the flag" (Wilson CI) — the plainest honest
  number. A flag claims "unlikely to graduate", so every flagged graduate is a miss: lower is better.
- **Relative risk** = P(graduate | flagged) / P(graduate | not flagged), with a 95 % bootstrap CI
  resampled **by creator** (10,000 draws, fixed seed).
- **Misses** = flagged launches that graduated — listed individually (mint, T, graduation time, creator) in the
  output (`misses` of each evaluation) and on the page with Solscan links.
- Weekly series of the above, to show drift.
- Data floors: proportions need ≥ 200 resolved launches in the group; **relative risk is not shown if the smaller of
  the two graduate counts (flagged / not flagged) is < 10** — the page shows "not enough events" and the 2×2 table
  with exact (Clopper–Pearson) CIs instead.

## 5. Receipts and reproducibility
- Each day's evaluated calls are written to `accuracy/YYYY-MM-DD.jsonl` (mint, T, flags, code commit,
  outcome once resolved). The file's sha256 goes into a Merkle batch anchored with OpenTimestamps
  (Bitcoin) and committed to GitHub **before** the outcome window closes.
- Header of the page: data cut-off (UTC); **primary anchor: sha256 of the pre-registration file**
  (research/PREREG_flags_2026-12.md, published before the test); this file's version + sha256; code commit;
  list of daily file hashes with their `.ots` receipts.
- `python -m src.cli accuracy --data <dir> --as-of <UTC>` rebuilds the page's numbers exactly from the public files:
  standard library only (no third-party packages), deterministic ordering, fixed bootstrap seed, fixed rounding
  (proportions 4 decimals, RR 3), and it prints a sha256 manifest of its output so anyone can compare byte for byte.
  The same files are the open dataset (milestone M3).

## 6. Versioning and corrections
- Rules change only by a new version of this file; the page shows which version produced each number.
- Errors in data or code: public changelog entry with date, what was wrong, which numbers changed.
- Served-card logs store only mint, time, card hash, code commit — no user identifiers.

## 7. Decisions (v0.2, from review)
1. Flag A is also shown on the hash sample — exploratory, same tokens as Flag B.
2. Floors: ≥ 200 resolved per group for proportions; RR only with ≥ 10 graduates in the smaller event cell.
3. 24 h window added — exploratory only, labelled as correlated with 48 h.
