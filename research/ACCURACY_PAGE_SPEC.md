# SIGNAL accuracy page — specification (draft v0.1, 2026-12-14)

Status: design for review. No code deployed. The page will only show data produced
after this spec is fixed; any later change is a new version, old versions stay public.

## 1. What is being measured
SIGNAL does not predict prices. Its flags are **risk claims about a launch**:
"tokens like this one rarely graduate". The page measures whether that claim holds.

- **Unit:** one pump.fun launch (mint), evaluated **as of T** (block time of its Create/CreateV2 tx).
- **Outcome (primary, same as the pre-registration):** the token graduated (MigrateV2) within 48 h after T.
- **Why not "accuracy %":** only ~1–4 % of launches graduate, so "flag everything" would score ~97 %
  accuracy. Headline metrics are therefore relative, not accuracy.

## 2. Populations (never mixed)
| Population | Source | Used for |
|---|---|---|
| **Systematic sample** (headline) | every launch for flags computable from the archive (Flag A); hourly hash sample (lowest sha256(mint), 84 eligible per UTC hour) for flags that need RPC (Flag B) | all headline numbers |
| **Served cards** | every card the bot / website / API actually returned | shown separately; biased by what users chose to check |

## 3. States of a call (all shown, none hidden)
- `pending` — 48 h window not closed yet (not counted in metrics).
- `graduated` / `not_graduated` — resolved.
- `excluded_gap` — the archive has a gap overlapping the 48 h window (count and list shown).
- `failed_check` — the flag could not be computed (count shown; never silently dropped).

## 4. Metrics (per flag, per window: last 7 d, last 30 d, all time)
- 2×2 table: flagged / not flagged × graduated / not.
- **Coverage** = share of launches flagged.
- **Relative risk** = P(graduate | flagged) / P(graduate | not flagged), with a 95 % bootstrap CI
  resampled **by creator** (10,000 draws, fixed seed).
- **Misses** = flagged launches that graduated — listed individually with Solscan links.
- Weekly series of the above, to show drift.
- No metric is shown for fewer than 200 resolved launches in a cell; the page says "not enough data".

## 5. Receipts and reproducibility
- Each day's evaluated calls are written to `accuracy/YYYY-MM-DD.jsonl` (mint, T, flags, code commit,
  outcome once resolved). The file's sha256 goes into a Merkle batch anchored with OpenTimestamps
  (Bitcoin) and committed to GitHub **before** the outcome window closes.
- Header of the page: data cut-off (UTC), methodology version (this file's commit + sha256),
  code commit, list of daily file hashes with their `.ots` receipts.
- `python -m src.cli accuracy --data <dir> --as-of <UTC>` rebuilds the page's numbers exactly
  from the public files. The same files are the open dataset (milestone M3).

## 6. Versioning and corrections
- Rules change only by a new version of this file; the page shows which version produced each number.
- Errors in data or code: public changelog entry with date, what was wrong, which numbers changed.
- Served-card logs store only mint, time, card hash, code commit — no user identifiers.

## 7. Open questions for review
1. Should Flag A also be shown on the hash sample, for a like-for-like comparison with Flag B?
2. Minimum cell size: 200 resolved launches — enough?
3. Keep the 48 h window only, or add 24 h as an explicitly exploratory secondary view?
