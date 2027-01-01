#!/usr/bin/env bash
# Every offline test, side by side, each with its own throwaway database.
#   backend/tests/run.sh [/path/to/SC] [screenshot-folder]
set -uo pipefail
cd "$(dirname "$0")/../.."
kit=${1:-}; shots=${2:-}; out=$(mktemp -d)
export SC_KIT=$kit; [ -n "$kit" ] || unset SC_KIT
run() { local n=$1; shift; "$@" >"$out/$n" 2>&1; echo $? >"$out/$n.code"; }
run worker   bash -c 'cd backend && python3 -m unittest tests.test_sources tests.test_intake tests.test_biotech tests.test_research tests.test_recovery' &
run database bash -c 'cd backend && python3 -m unittest tests.test_db' &
run contract node --test backend/tests/contract.test.cjs backend/tests/market-data.test.mjs &
# name, web port, database port, lockdown on or off
browser() {
  local port=$2 shots=$shots; [ -z "$4" ] || { export SC_LOCKDOWN=1 SC_LOCKED=1; shots=; }
  PORT=$port SC_DEMO_PORT=$3 SC_DEMO_DIR=$out.$1 backend/demo/demo.sh $kit >"$out/$1.log" 2>&1 & local d=$!
  for _ in $(seq 60); do curl -sf -o /dev/null http://127.0.0.1:$port/ && break; sleep .5; done
  node backend/tests/browser.cjs http://127.0.0.1:$port $shots; local c=$?
  kill -TERM $d; wait $d; return $c
}
if [ -n "$kit" ]; then run browser browser open 8799 54388 '' & run browser_locked browser locked 8801 54389 1 & else echo "browser: skipped, needs the kit folder"; fi
[ -z "$kit" ] || { run kit_code bash -c "cd '$kit/code' && python3 -B test.py && node test.mjs" & }
wait
bad=0
for f in "$out"/*.code; do n=$(basename "$f" .code); c=$(cat "$f"); [ "$c" = 0 ] && s=pass || { s=FAIL; bad=1; }
  echo "$s  $n  $(grep -aE '^Ran |^# pass|^# fail|passed,|PASS' "$out/$n" | tr '\n' ' ')"; [ "$c" = 0 ] || tail -40 "$out/$n"; done
rm -rf "$out"; exit $bad
