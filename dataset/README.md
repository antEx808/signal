# SIGNAL open dataset (draft, schema 1.0.0)

Daily files of pump.fun launches and graduations, the flags SIGNAL computed for them, and the accuracy
numbers rebuilt from those files. Everything the accuracy page shows can be recomputed from this folder.

**Not investment advice.** Facts about public on-chain events and about our own flags; nothing here says what to buy.

## Layout of one snapshot
```
dataset.json                 manifest: schema_version, as_of, code_commit, license, sha256 of every file
calls/YYYY-MM-DD.jsonl       one row per evaluated launch          (schema/call.schema.json)
graduations/YYYY-MM-DD.jsonl one row per graduation                (schema/graduation.schema.json)
gaps.json                    archive gaps [[start, end], ...]      (UTC seconds; may be empty)
receipts.json                OpenTimestamps batch time per daily file
accuracy.json                numbers shown on the page             (python -m src.cli accuracy)
corrections.json             append-only list of corrections       (schema/correction.schema.json)
```
Daily files are named by the UTC day of the event's **block time**. All times are UTC seconds from Solana block times.

## Rows
`calls/*.jsonl`
| field | type | meaning |
|---|---|---|
| pop | "full" \| "sample" \| "served" | population (see methodology §2) |
| mint | string | token mint address |
| creator | string | creator wallet (public on-chain address) |
| T | integer | evaluation time: launch block time (full, sample) or time the card was served (served) |
| flags | object | {"A": bool\|null, "B": bool\|null}; null = not evaluated |
| check | "ok" \| "failed" | whether the flag computation succeeded |

`graduations/*.jsonl`: `{"mint": string, "ts": integer}` — block time of the MigrateV2 transaction.

## Versions, snapshots, corrections
- `schema_version` follows semver: new optional field = minor; renamed/removed field = major (new folder `v2/`).
- A snapshot is identified by `as_of`, `code_commit` and the sha256 values in `dataset.json`; published snapshots are
  never rewritten. A correction publishes a **new** snapshot and appends to `corrections.json`
  (date, version, what, why, affected files, new output sha256).

## API (static files, same content as above)
| endpoint | file |
|---|---|
| `/v1/dataset.json` | manifest of the latest snapshot |
| `/v1/accuracy.json` | accuracy numbers |
| `/v1/accuracy/{flag}/{window}.json` | one evaluation (confirmatory or exploratory), incl. funnel, sensitivity, misses |
| `/v1/calls/YYYY-MM-DD.jsonl`, `/v1/graduations/YYYY-MM-DD.jsonl` | daily inputs |
| `/v1/corrections.json` | corrections log |
Read-only, no key, cached; the accuracy page is rendered from the same files.

## License and citation
- Data: **CC BY 4.0** (proposed). Code: MIT.
- Source: public Solana blockchain data, collected via Shyft RPC.
- Cite as: `SIGNAL open dataset, snapshot <as_of>, output_sha256 <first 12 hex>`.

## Privacy
Only public on-chain facts. Served-card rows carry no user identifiers (no Telegram ids, no IPs).
