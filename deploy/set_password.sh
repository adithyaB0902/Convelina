#!/bin/sh
psql -v ON_ERROR_STOP=1 -U postgres -d convelina -v pw="$(cat /run/secrets/db_app_password)" <<'SQL'
ALTER ROLE consolith_app PASSWORD :'pw';
SQL
