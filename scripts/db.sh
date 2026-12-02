#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
state="$root/.local"
data="$state/postgres"
socket="$state/socket"
if command -v pg_ctl >/dev/null; then
    pg_bin="$(dirname "$(command -v pg_ctl)")"
elif command -v brew >/dev/null; then
    pg_bin="$(brew --prefix postgresql@16)/bin"
else
    echo "PostgreSQL binaries are required. Alternatively, configure DATABASE_URL."
    exit 1
fi
if [ "${1:-start}" = stop ]; then
    if "$pg_bin/pg_ctl" -D "$data" status >/dev/null 2>&1; then
        "$pg_bin/pg_ctl" -w -D "$data" stop
    fi
    exit 0
fi
umask 077
mkdir -p "$state" "$socket"
if [ ! -e "$data/PG_VERSION" ]; then
    "$pg_bin/initdb" -D "$data" -U devflow --auth-local=trust --auth-host=scram-sha-256 \
        --encoding=UTF8 --locale=C >/dev/null
fi
if ! "$pg_bin/pg_ctl" -D "$data" status >/dev/null; then
    "$pg_bin/pg_ctl" -w -D "$data" -l "$state/postgres.log" \
        -o "-p 5442 -k '$socket' -c listen_addresses=''" start
fi
export PGHOST="$socket" PGPORT=5442 PGUSER=devflow
if ! "$pg_bin/psql" -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname='devflow'" | grep -qx 1; then
    "$pg_bin/createdb" devflow
fi
