# SIGNAL open dataset (draft, schema 1.0.0)

License: data CC BY 4.0 to the extent possible, otherwise CC0 (see LICENSE-DATA, NOTICE). Code: MIT.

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
```
`corrections.json` lives **outside** every snapshot (`/v1/corrections.json`, append-only) and is not part of any
snapshot hash, so recording an error never changes a published snapshot.
Daily files are named by the UTC day of the event's **block time**. All times are UTC seconds from Solana block times.

**Snapshot boundary.** A snapshot with `as_of` never contains anything after it: files dated after the as-of day are
not opened, and inside the as-of day every event with time > as_of is dropped. The count of dropped events is
recorded as `events_after_as_of_dropped` in `dataset.json` (and in the accuracy manifest).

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
Every snapshot lives at an immutable path; `current` only points to the latest one.

| endpoint | content | caching |
|---|---|---|
| `/v1/snapshots/{snapshot_id}/dataset.json` | manifest | immutable |
| `/v1/snapshots/{snapshot_id}/accuracy.json` | accuracy numbers | immutable |
| `/v1/snapshots/{snapshot_id}/accuracy/{population}-{flag}-{hours}h-{window}.json` | one evaluation (funnel, sensitivity, misses) | immutable |
| `/v1/snapshots/{snapshot_id}/calls/YYYY-MM-DD.jsonl`, `.../graduations/YYYY-MM-DD.jsonl` | daily inputs | immutable |
| `/v1/current` | redirect to the latest snapshot | no-cache |
| `/v1/corrections.json` | append-only corrections log | no-cache |

Read-only, no key. Headers: `Content-Type: application/json` or `application/x-ndjson` (.jsonl),
`Access-Control-Allow-Origin: *`, `Cache-Control: public, max-age=31536000, immutable` for snapshots,
`no-cache` for `current` and corrections. `snapshot_id` = as-of time (`YYYY-MM-DDTHHMMZ`) + the first 16 hex of the snapshot hash. Snapshot hash = sha256 of
the `{path: sha256}` map of the snapshot's files, keys sorted, serialized as compact JSON (`,` and `:` with no spaces),
UTF-8.

## License and citation
- Data: **CC BY 4.0** (proposed). Code: MIT.
- Source: public Solana blockchain data, collected via Shyft RPC.
- Redistribution of derived data: **pending confirmation with Shyft** (asked 2026-12-14); no final snapshot is
  published before their answer.
- Cite as: `SIGNAL open dataset, snapshot <snapshot_id>, CC BY 4.0`.

## Implementation notes
- Flag A is computed in the exporter (`src/study/dataset.py`) by a separate function; the pre-registered report
  uses its original implementation (`src/study/flags_report.py`, untouched). They are equivalent by test, on a
  fixed golden sample checked in CI.
- The validator implements exactly this JSON Schema subset: `type`, `required`, `properties`,
  `additionalProperties` (false or a schema), `enum`, `minLength`, `maxLength`, `minimum`, `pattern`,
  `format: date`, `items`. A test fails if any schema uses a keyword outside this list.

## Privacy
Only public on-chain facts. Served-card rows carry no user identifiers (no Telegram ids, no IPs).
