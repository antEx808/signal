#!/bin/bash
# Replaces the old site address with the new one in the web page, the bot texts and the privacy page, in place. Restarts only the web page and the bot.
# The Caddy config is not touched, so old links keep working. Usage: bash move_domain.sh     Undo: bash move_domain.sh undo
set -u
DIR="${APP_DIR:-/root/annwn}"; B="${BACKUP:-/root/before-domain}"; WEB="${WEB_SERVICE:-annwn-web}"; BOT="${BOT_SERVICE:-annwn-bot}"
FILES="src/web/server.py src/bot/telegram_bot.py PRIVACY.md"
cd "$DIR" || exit 1
for f in $FILES; do [ -f "$f" ] || { echo "NO FILE $f. Nothing changed"; exit 1; }; done
start() {
  systemctl restart "$WEB" "$BOT"; echo "waiting for the page, up to 90 s"
  for i in $(seq 1 30); do sleep 3; curl -fsS -m 5 http://127.0.0.1:8080/privacy 2>/dev/null | grep -q "$1" && systemctl is-active -q "$BOT" && return 0; done; return 1
}
undo() { for f in $FILES; do cp "$B/$f" "$f"; done; start "SIGNAL check" && echo "OLD TEXTS ARE BACK" || echo "CHECK $WEB $BOT"; }
[ "${1:-}" = undo ] && { [ -d "$B" ] && undo || echo "NO BACKUP"; exit; }
[ -d "$B" ] || { mkdir -p "$B" && cp --parents $FILES "$B"/; } || exit 1
sed -i 's/signalcheck\.duckdns\.org/scan.zone808.app/g' $FILES
sed -i 's/the domain is provided by DuckDNS\./DNS for the domain is run by Cloudflare, page traffic does not go through it./; s/^Last updated: 2026-12-14/Last updated: 2026-12-31/' PRIVACY.md
for f in src/web/server.py src/bot/telegram_bot.py; do python3 -c 'import sys;compile(open(sys.argv[1]).read(),sys.argv[1],"exec")' "$f" || { echo "BAD CODE, going back"; for g in $FILES; do cp "$B/$g" "$g"; done; exit 1; }; done
if start "scan.zone808.app"; then echo "DONE, old address left in files: $(cat $FILES | grep -ci duckdns)"; else echo "DID NOT START, going back"; undo; fi
