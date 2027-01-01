#!/usr/bin/env bash
# Disposable local Postgres for tests and the demo. Never point it at a real project.
#   db.sh start [dir]   create a cluster, load the fixture schema and migrations
#   db.sh stop  [dir]   stop it and delete the folder
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
dir=${2:-${SC_DEMO_DIR:-/tmp/sc-demo-db}}
port=${SC_DEMO_PORT:-54329}
bin=$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1 || true); bin=${bin:-$(dirname "$(command -v initdb)")}
as() { if [ "$(id -u)" = 0 ]; then runuser -u postgres -- "$@"; else "$@"; fi; }
case "${1:-}" in
start)
  [ -e "$dir" ] && { echo "$dir exists; run: $0 stop $dir" >&2; exit 1; }
  mkdir -p "$dir"; [ "$(id -u)" = 0 ] && chown postgres "$dir"
  as "$bin/initdb" -D "$dir/data" -U sc_owner -A trust >/dev/null
  as "$bin/pg_ctl" -D "$dir/data" -o "-p $port -k $dir -c listen_addresses=" -l "$dir/log" -w start >/dev/null
  export PGHOST=$dir PGPORT=$port PGUSER=sc_owner PGDATABASE=postgres
  psql -qv ON_ERROR_STOP=1 -f "$here/sql/fixture_schema.sql"
  for m in "$here"/migrations/*.sql; do psql -qv ON_ERROR_STOP=1 -f "$m"; done
  echo "PGHOST=$dir PGPORT=$port PGUSER=sc_owner PGDATABASE=postgres" ;;
stop)
  [ -f "$dir/data/PG_VERSION" ] || { echo "no cluster in $dir" >&2; exit 1; }
  as "$bin/pg_ctl" -D "$dir/data" -m immediate stop >/dev/null || true; rm -rf "$dir" ;;
*) echo "usage: $0 start|stop [dir]" >&2; exit 2 ;;
esac
