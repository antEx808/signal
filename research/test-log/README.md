# Test log: daily hashes of Flag B files (test of Dec 15–28, 2026 UTC)

During the pre-registered test the server is frozen, so the flag files cannot be
sealed automatically. Instead, once a day the SHA-256 of every file in
`archive/flagb/` is read on the server and published here. A flag is computed at
most ~3 h after a token's creation and its outcome is known 48 h after creation,
so a daily hash commits each day's flags before their outcomes.

How to check later: hash the files from the published data snapshot. Files are
append-only, so a file that was still being written when hashed (the current UTC
day) is checked by hashing its first N lines, where N is the prefix that
reproduces the published hash.

Each entry: `<UTC time of reading>.txt` (hashes as text) and, when the hashes were
read off a phone screen, the cropped screenshot they were transcribed from.
The time of publication is the time GitHub received the push.
