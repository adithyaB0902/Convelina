#!/usr/bin/env bash
# deploy/ctl.sh up | admin EMAIL | reset-2fa EMAIL | backup | restore FILE | logs | down
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f deploy/prod.env ] || { echo "Copy deploy/prod.env.example to deploy/prod.env and fill it in"; exit 1; }
dc() { docker compose -p convelina -f docker-compose.prod.yml --env-file deploy/prod.env "$@"; }
psql_db() { dc exec -T db psql -v ON_ERROR_STOP=1 -U postgres "$@"; }
lock() { gpg --batch --quiet --pinentry-mode loopback --passphrase-file deploy/secrets/backup_passphrase "$@"; }

case "${1:-}" in
  up)
    bash deploy/make_secrets.sh
    [ -s deploy/secrets/smtp_password ] || { echo "Put your email password in deploy/secrets/smtp_password"; exit 1; }
    dc up -d --build --wait
    psql_db -d convelina -q -f /docker-entrypoint-initdb.d/3-features.sql >/dev/null   # safe to repeat on upgrades
    echo "Running." ;;
  admin)
    [ -n "${2:-}" ] || { echo "Usage: ctl.sh admin EMAIL (sign in once first)"; exit 1; }
    echo "UPDATE users SET role='admin' WHERE email=lower(:'email');" | psql_db -d convelina -v email="$2" ;;
  reset-2fa)                   # lost phone: confirm who is asking before running this
    [ -n "${2:-}" ] || { echo "Usage: ctl.sh reset-2fa EMAIL"; exit 1; }
    echo "UPDATE users SET totp_enabled=false, totp_secret='', totp_fails=0, totp_locked_until=NULL, token_version=token_version+1 WHERE email=lower(:'email');" | psql_db -d convelina -v email="$2" ;;
  backup)
    umask 077; mkdir -p backups; stamp=$(date +%Y%m%d-%H%M%S)
    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    dc exec -T db pg_dump -U postgres -Fc convelina > "$tmp/db.dump"
    dc exec -T app tar -C /srv -cf - keys > "$tmp/keys.tar"
    tar -C "$tmp" -cf - db.dump keys.tar | lock --symmetric --cipher-algo AES256 -o "backups/$stamp.tar.gpg"
    echo "Encrypted backup: backups/$stamp.tar.gpg (copy it off this server)" ;;
  restore)
    [ -f "${2:-}" ] || { echo "Usage: ctl.sh restore backups/FILE.tar.gpg"; exit 1; }
    read -rp "This REPLACES the current data. Type RESTORE to continue: " ok; [ "$ok" = RESTORE ] || exit 1
    umask 077; tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    lock --decrypt "$2" | tar -C "$tmp" -xf -          # fails if the file was altered
    dc stop app
    psql_db -d postgres -c "DROP DATABASE convelina WITH (FORCE)" -c "CREATE DATABASE convelina"
    dc exec -T db pg_restore -U postgres -d convelina --exit-on-error < "$tmp/db.dump"
    dc run --rm -T --no-deps --entrypoint tar app -C /srv -xf - < "$tmp/keys.tar"
    dc up -d --wait ;;
  logs) dc logs --tail=200 -f ;;
  down) dc down ;;
  *) sed -n 2p "$0" ;;
esac
