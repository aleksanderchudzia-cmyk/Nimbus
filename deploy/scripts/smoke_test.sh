#!/bin/bash
# Usage: smoke_test.sh /path/to/nimbus
BIN="${1:?binary path required}"
[ -x "$BIN" ] || exit 1
OUT=$(printf 'uci\nisready\nposition startpos\ngo depth 8\nquit\n' | timeout 40 "$BIN" 2>/dev/null)
echo "$OUT" | grep -q "^uciok" || exit 1
echo "$OUT" | grep -q "^readyok" || exit 1
echo "$OUT" | grep -q "^bestmove " || exit 1
exit 0
