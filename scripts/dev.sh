#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
mkdir -p .local
for port in 8100 3100; do
    if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
        echo "Port $port is already in use."
        exit 1
    fi
done
pids=()
cleanup() {
    trap - EXIT INT TERM
    for pid in "${pids[@]:-}"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || true; fi
    done
    wait || true
    if [ -z "${DATABASE_URL:-}" ]; then bash scripts/db.sh stop; fi
}
trap cleanup EXIT
trap 'exit 0' INT TERM
if [ -z "${DATABASE_URL:-}" ]; then bash scripts/db.sh start; fi
(cd backend && .venv/bin/python -m alembic upgrade head)
(cd backend && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8100) >.local/api.log 2>&1 &
pids+=("$!")
(cd backend && exec .venv/bin/python -m app.jobs.checkouts) >.local/checkouts.log 2>&1 &
pids+=("$!")
(cd frontend && exec node node_modules/next/dist/bin/next dev --webpack --hostname 127.0.0.1 --port 3100) >.local/web.log 2>&1 &
pids+=("$!")
echo "DevDock web: http://localhost:3100  ·  API: http://localhost:8100/docs"
echo "Logs: .local/{web,api,checkouts}.log  ·  Ctrl+C to stop"
while true; do
    for pid in "${pids[@]}"; do
        if ! kill -0 "$pid" 2>/dev/null; then
            echo "DevDock process $pid exited. See .local logs."
            exit 1
        fi
    done
    sleep 2
done
