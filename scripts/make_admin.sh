#!/usr/bin/env bash
# Usage: scripts/make_admin.sh you@example.com   (sign in once first)
psql -h 127.0.0.1 -p ${PGPORT:-5433} -U postgres -d convelina -v ON_ERROR_STOP=1 -v email="$1" <<'SQL'
UPDATE users SET role='admin' WHERE email=lower(:'email');
SQL
