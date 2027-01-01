#!/bin/bash
# Updates only the web page (src/web) from a fixed commit and restarts only its service. The archive and the bot are not touched.
# Usage: bash update_web.sh COMMIT     Undo: bash update_web.sh undo
set -u
DIR="${APP_DIR:-/root/annwn}"; SVC="${WEB_SERVICE:-annwn-web}"; W="$DIR/src/web"; OLD="$DIR/../web.before-dark"
OLD_SHA=506a3b24160cf45fda48ad678827b84f14aa9b7c79d3bb31a2bfbeb3fddc5415
FILES="server.py icon.png bg.jpg og.jpg emblem.webp sg.woff2 jbm.woff2 FONTS-LICENSE.txt"
page_ok() {
  sleep 3; systemctl is-active --quiet "$SVC" || return 1
  local pid port; pid=$(systemctl show -p MainPID --value "$SVC"); port=$(ss -ltnp | grep "pid=$pid," | grep -o '127.0.0.1:[0-9]*' | head -1)
  [ -n "$port" ] && curl -fsS -m 10 "http://$port/" | grep -q "SIGNAL"
}
undo() { cp "$OLD"/* "$W"/ && systemctl restart "$SVC"; page_ok && echo "OLD PAGE IS BACK" || echo "CHECK $SVC"; }
[ "${1:-}" = undo ] && { undo; exit; }
C="${1:?commit}"; T=$(mktemp -d); cd "$T" || exit 1
for f in $FILES; do curl -fsS -m 60 -o "$f" "https://raw.githubusercontent.com/antEx808/signal/$C/src/web/$f" || { echo "DOWNLOAD FAILED: $f. Nothing changed"; exit 1; }; done
curl -fsS -m 60 -o sums "https://raw.githubusercontent.com/antEx808/signal/$C/deploy/web.sha256" && sha256sum -c --quiet sums || { echo "FILES DIFFER. Nothing changed"; exit 1; }
python3 -m py_compile server.py || { echo "BAD CODE. Nothing changed"; exit 1; }
if [ "$(sha256sum < "$W/server.py" | cut -c1-64)" != "$OLD_SHA" ] && ! cmp -s server.py "$W/server.py"; then echo "THE SERVER HAS ITS OWN VERSION. Nothing changed"; exit 1; fi
[ -d "$OLD" ] || { mkdir -p "$OLD" && cp "$W"/*.py "$W"/icon.png "$OLD"/; } || exit 1
cp $FILES "$W"/ && systemctl restart "$SVC"
if page_ok; then echo DONE; else echo "PAGE DID NOT START, going back"; undo; fi
