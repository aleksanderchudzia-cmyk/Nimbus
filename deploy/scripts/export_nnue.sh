#!/bin/bash
# Pack the current best net + engine + info into exports/nimbus-export-<ts>.zip
set -u
BASE=${BASE_DIR:-/app}
TEAM=${TEAM_DIR:-$BASE/nimbus-team}
OUT="$TEAM/exports"
mkdir -p "$OUT"
NET="$TEAM/nets/champion.nnue"
[ -s "$NET" ] || NET="$TEAM/nets/cand.nnue"
if [ ! -s "$NET" ]; then
  echo "$(date -u +%FT%TZ) export: no net to export" 
  exit 1
fi
TS=$(date -u +%Y%m%d-%H%M%S)
TMP=$(mktemp -d)
cp "$NET" "$TMP/nimbus.nnue"
cp "$TEAM/champion/nimbus.exe" "$TMP/nimbus.exe" 2>/dev/null || true
{
  echo "Nimbus export $TS"
  echo "net: $(basename "$NET") ($(wc -c < "$NET") bytes)"
  echo "engine: $(sha256sum "$TEAM/champion/nimbus.exe" 2>/dev/null | cut -c1-16)"
  echo "lines: $(wc -l < "$TEAM/data/nnue_train.txt" 2>/dev/null || echo 0)"
  echo "train log tail:"; tail -n 5 "$TEAM/logs/train.log" 2>/dev/null
} > "$TMP/INFO.txt"
( cd "$TMP" && zip -q -r "$OUT/nimbus-export-$TS.zip" . ) || { ( cd "$TMP" && tar czf "$OUT/nimbus-export-$TS.tar.gz" . ); }
rm -rf "$TMP"
echo "$(date -u +%FT%TZ) export: $OUT/nimbus-export-$TS.zip"
