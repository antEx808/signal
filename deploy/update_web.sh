#!/bin/bash
# Updates only the web page (src/web) from a fixed commit and restarts only its service. The archive and the bot are not touched.
# Usage: bash update_web.sh COMMIT     Undo: bash update_web.sh undo
set -u
DIR="${APP_DIR:-/root/annwn}"; SVC="${WEB_SERVICE:-annwn-web}"; W="$DIR/src/web"; OLD="$DIR/../web.before-dark"
# server.py versions this script may replace
KNOWN="506a3b24160cf45fda48ad678827b84f14aa9b7c79d3bb31a2bfbeb3fddc5415 3da66c25b4c34102bf7451db78aa2cc121776bfd39b0e805091081cad2dc9a7d 1fa29bac5986e444cd8f2b6fcac2b4975f42c332e6242510fc8196e7e31af035 fe0cfdb741048a4449035ebcab48366baa95691d978ab2e6222250905c63fbcc"
FILES="server.py icon.png bg.jpg og.jpg emblem.webp sg.woff2 jbm.woff2 FONTS-LICENSE.txt"
# Right after a start the main page waits for the first read of the chain, so the check asks a page that needs no data, for up to 90 s.
page_ok() {
  local i port
  for i in $(seq 1 30); do
    sleep 3
    for port in $(ss -ltnH 2>/dev/null | awk '{print $4}' | grep -oE '(127\.0\.0\.1|0\.0\.0\.0|\*):[0-9]+$' | grep -oE '[0-9]+$' | sort -u); do
      curl -fsS -m 5 "http://127.0.0.1:$port/privacy" 2>/dev/null | grep -q "$1" && return 0
    done
  done
  systemctl status "$SVC" --no-pager -n 5 | tail -7 | cut -c1-160; return 1
}
undo() { cp "$OLD"/* "$W"/ && systemctl restart "$SVC"; page_ok "SIGNAL check" && echo "OLD PAGE IS BACK" || echo "CHECK $SVC"; }
[ "${1:-}" = undo ] && { undo; exit; }
C="${1:?commit}"; T=$(mktemp -d); cd "$T" || exit 1
for f in $FILES; do curl -fsS -m 60 -o "$f" "https://raw.githubusercontent.com/antEx808/signal/$C/src/web/$f" || { echo "DOWNLOAD FAILED: $f. Nothing changed"; exit 1; }; done
curl -fsS -m 60 -o sums "https://raw.githubusercontent.com/antEx808/signal/$C/deploy/web.sha256" && sha256sum -c --quiet sums || { echo "FILES DIFFER. Nothing changed"; exit 1; }
python3 -m py_compile server.py || { echo "BAD CODE. Nothing changed"; exit 1; }
if ! grep -q "$(sha256sum < "$W/server.py" | cut -c1-64)" <<<"$KNOWN" && ! cmp -s server.py "$W/server.py"; then echo "THE SERVER HAS ITS OWN VERSION. Nothing changed"; exit 1; fi
[ -d "$OLD" ] || { mkdir -p "$OLD" && cp "$W"/*.py "$W"/icon.png "$OLD"/; } || exit 1
cp $FILES "$W"/ && systemctl restart "$SVC"
echo "waiting for the page, up to 90 s"
if page_ok "emblem.webp"; then echo DONE; else echo "PAGE DID NOT START, going back"; undo; fi
