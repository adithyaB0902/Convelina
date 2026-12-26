#!/bin/sh
# Give PostgreSQL its own private copy of the TLS key, then start with encryption on.
set -eu
install -o postgres -g postgres -m 600 /run/secrets/db_key /tmp/db.key
exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/run/secrets/db_cert -c ssl_key_file=/tmp/db.key \
  -c ssl_min_protocol_version=TLSv1.3 -c hba_file=/deploy/pg_hba.conf -c password_encryption=scram-sha-256
