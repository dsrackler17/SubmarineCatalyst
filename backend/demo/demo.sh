#!/usr/bin/env bash
# One command for the whole local demo. Ctrl-C stops it and deletes its database.
#   backend/demo/demo.sh /path/to/SC
set -euo pipefail
cd "$(dirname "$0")/.."
port=${PORT:-8787}
if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then echo "port $port is in use; set PORT" >&2; exit 1; fi
export SC_DEMO_DIR=${SC_DEMO_DIR:-/tmp/sc-demo-db}
[ -e "$SC_DEMO_DIR" ] && demo/db.sh stop
eval "export $(demo/db.sh start)"
web=
trap '[ -z "$web" ] || kill "$web" 2>/dev/null || true; demo/db.sh stop' EXIT
trap 'exit 0' INT TERM
# SC_LOCKDOWN=1 also applies the proposed paid-only rules, to test the pages against them.
[ -z "${SC_LOCKDOWN:-}" ] || psql -qv ON_ERROR_STOP=1 -f proposed/legacy_lockdown.sql
python3 -m demo.seed ${1:+"$1"}
node demo/server.mjs "$port" & web=$!
wait "$web"
