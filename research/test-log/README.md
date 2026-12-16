# Test log: daily hashes of Flag B files (test of Dec 15–28, 2026 UTC)

During the pre-registered test the server is frozen, so flag files cannot be
sealed automatically. Instead, once a day the SHA-256 of every file in
`archive/flagb/` is read on the server and published here. A flag is computed at
most ~3 h after a token's creation and its outcome is known 48 h after creation,
so a daily hash commits each day's flags before their outcomes.

What this is and is not: these are hashes committed to a public git repository.
They are not OpenTimestamps receipts; OTS sealing of daily flag files starts in
January (milestone M1). This branch is append-only: no force-push, no rewritten
history. GitHub's activity log for the repository records when each push arrived.

Scope: files `2026-12-13` and `2026-12-14` are pre-test (pilot) data. They are
hashed for completeness and are not part of the evaluation. The test covers
tokens created 2026-12-15 00:00 – 2026-12-28 23:59 UTC.

Partial files: the file of the current UTC day is still being written when it is
read. Its entry gives the hash of a prefix and the prefix length in bytes N;
check it with `head -c N <file> | sha256sum`. The full hash of that file is
published in the next day's entry.

Each entry: `<UTC time of reading>.txt` and, when the hashes were read off a
phone screen, the cropped screenshot they were transcribed from (server and
client IP addresses cropped out). Transcriptions are checked on the server with
`sha256sum -c`; the result is published as `<UTC time>.verify.txt`.
