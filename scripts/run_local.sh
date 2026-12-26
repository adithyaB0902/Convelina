#!/usr/bin/env bash
# Linux / WSL: creates a private PostgreSQL cluster (first run), loads the schema and starts the app.
set -euo pipefail
cd "$(dirname "$0")/.."
PGBIN=${PGBIN:-$(dirname "$(command -v pg_ctl || ls /usr/lib/postgresql/*/bin/pg_ctl | tail -1)")}
PGDATA=${PGDATA:-/tmp/convelina-pg}
PORT=${PGPORT:-5433}
as_pg() { if [ "$(id -u)" = 0 ]; then su postgres -c "$*"; else bash -c "$*"; fi; }
if [ ! -f "$PGDATA/PG_VERSION" ]; then
  mkdir -p "$PGDATA"; if [ "$(id -u)" = 0 ]; then chown postgres "$PGDATA"; fi
  as_pg "$PGBIN/initdb -D $PGDATA -U postgres --auth=trust" >/dev/null
fi
as_pg "$PGBIN/pg_ctl -D $PGDATA status" >/dev/null || as_pg "$PGBIN/pg_ctl -D $PGDATA -o '-p $PORT -k /tmp -h 127.0.0.1' -l $PGDATA/log -w start" >/dev/null
A="psql -h 127.0.0.1 -p $PORT -U postgres -v ON_ERROR_STOP=1 -qtA"
if [ "$($A -c "select 1 from pg_database where datname='convelina'")" != 1 ]; then
  $A -c "create database convelina"
  $A -d convelina -f sql/schema.sql >/dev/null
  $A -c "alter role consolith_app password 'app_dev_password'"
fi
$A -d convelina -f sql/002_features.sql >/dev/null
echo "Open http://127.0.0.1:${APP_PORT:-8000}"
WITNESS_URLS=${WITNESS_URLS-http://127.0.0.1:8011} RATE_SCALE=${RATE_SCALE:-20} DEV_SHOW_OTP=${DEV_SHOW_OTP:-1} exec python3 -m uvicorn app.main:app --host 127.0.0.1 --port ${APP_PORT:-8000}
