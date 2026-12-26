#!/usr/bin/env bash
# Creates every password, key and database certificate. Never overwrites an existing one.
set -euo pipefail
dir=${1:-$(dirname "$0")/secrets}
if [ -e "$dir/fernet_key" ]; then echo "Secrets already exist in $dir. Nothing changed."; exit 0; fi
umask 077; mkdir -p "$dir"; chmod 700 "$dir"
rand() { openssl rand -base64 48 | tr -d '\n=+/' | cut -c1-"$1"; }
rand 48 > "$dir/jwt_secret"
openssl rand -base64 32 | tr '+/' '-_' > "$dir/fernet_key"
rand 32 > "$dir/signing_key_password"
rand 32 > "$dir/db_admin_password"
rand 32 > "$dir/db_app_password"
rand 48 > "$dir/backup_passphrase"
: > "$dir/smtp_password"
# Private certificate authority for the app <-> database connection
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1825 -subj "/CN=convelina-db-ca" \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign" \
  -keyout "$dir/db_ca.key" -out "$dir/db_ca.crt" 2>/dev/null
openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj "/CN=db" -keyout "$dir/db.key" -out "$dir/db.csr" 2>/dev/null
printf 'subjectAltName=DNS:db\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n' > "$dir/db.ext"
openssl x509 -req -in "$dir/db.csr" -CA "$dir/db_ca.crt" -CAkey "$dir/db_ca.key" -CAcreateserial -days 825 \
  -extfile "$dir/db.ext" -out "$dir/db.crt" 2>/dev/null
rm "$dir/db.csr" "$dir/db.ext"
# The folder is private (700). Files are readable so the containers, which run as other users, can read them.
chmod 644 "$dir"/*
chmod 600 "$dir/db_ca.key" "$dir/backup_passphrase"
echo "Secrets created in $dir"
echo "1) Put your email password in $dir/smtp_password"
echo "2) Copy $dir/fernet_key and backup_passphrase somewhere safe and offline. Without them, data and backups cannot be read."
