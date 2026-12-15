#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
state="$root/.local"
data="$state/postgres"
socket="$state/socket"
major=16
if [ -f "$data/PG_VERSION" ]; then major="$(cat "$data/PG_VERSION")"; fi
bins=()
if command -v pg_ctl >/dev/null; then bins+=("$(dirname "$(command -v pg_ctl)")"); fi
if command -v pg_config >/dev/null; then bins+=("$(pg_config --bindir 2>/dev/null || true)"); fi
bins+=("/usr/lib/postgresql/$major/bin")
if command -v brew >/dev/null; then
    prefix="$(brew --prefix "postgresql@$major" 2>/dev/null || true)"
    if [ -n "$prefix" ]; then bins+=("$prefix/bin"); fi
fi
pg_bin=""
for bin in "${bins[@]}"; do
    [ -x "$bin/pg_ctl" ] && [ -x "$bin/initdb" ] && [ -x "$bin/psql" ] && [ -x "$bin/createdb" ] || continue
    version="$("$bin/pg_ctl" --version)" || continue
    if [[ "$version" == *" $major."* ]]; then pg_bin="$bin"; break; fi
done
if [ -z "$pg_bin" ]; then
    echo "需要 PostgreSQL $major 的 pg_ctl、initdb、psql 和 createdb。请检查 PATH 和本地数据版本。"
    exit 1
fi
if [ "${1:-start}" = check ]; then echo "$version"; exit 0; fi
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
