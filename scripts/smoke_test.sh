#!/usr/bin/env bash
# Checks an installation from the outside: app, API, database and worker.
# Usage: scripts/smoke_test.sh https://your-domain     (add --insecure for a test certificate)
set -euo pipefail
base="${1:-http://localhost:5173}"
get() { curl -fsS --max-time 10 --retry 30 --retry-delay 2 --retry-all-errors "${@:2}" "$base$1"; }

get / "${@:2}" | grep -q '<div id="root">'
echo "ok  app"
for _ in $(seq 30); do
  health=$(get /api/v1/health "${@:2}")
  if grep -q '"worker":"ok"' <<< "$health"; then
    echo "ok  API and database"
    echo "ok  worker"
    exit 0
  fi
  sleep 2
done
echo "The worker is not running: $health" >&2
exit 1
