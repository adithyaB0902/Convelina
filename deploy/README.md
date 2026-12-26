# Hosting CONVELINA securely

## You need
- A Linux server (2 CPUs, 4 GB RAM) with Docker, Docker Compose and gpg
- A domain name pointing to it, with ports 80 and 443 open (keep everything else closed except your SSH)
- An email account that sends over STARTTLS (usually port 587), for sign-in codes

## Start
    cp deploy/prod.env.example deploy/prod.env      # fill in domain and email
    bash deploy/make_secrets.sh                     # creates all passwords and keys
    nano deploy/secrets/smtp_password               # your email password
    bash deploy/ctl.sh up

Open https://your-domain. Sign in once, then make yourself admin: `bash deploy/ctl.sh admin you@example.com`

## What protects it
| Area | Measure |
|---|---|
| Traffic | HTTPS with TLS 1.3 only, automatic certificate, HTTP redirected, HSTS |
| Database | No public port, no internet route, TLS 1.3 with certificate check, password login for one limited role, row-level security |
| Containers | App and proxy read-only; no extra privileges; memory and process limits |
| Secrets | Generated on the server, passed as files, never in the code or image; weak or missing settings stop the app from starting |
| Requests | Only your domain accepted, size limits, rate limits per visitor, no access log (addresses can carry one-time codes) |
| Data | Fields and drafts encrypted, signing keys password-protected, encrypted backups that reject tampering |

## Looking after it
- Backup: `bash deploy/ctl.sh backup`, then copy the file **off the server**. Schedule it daily with cron.
- Keep an offline copy of `deploy/secrets/fernet_key` and `backup_passphrase`. Losing them means losing the data.
- Restore: `bash deploy/ctl.sh restore backups/FILE.tar.gpg` (try this once before you need it)
- Update monthly: `docker compose -p convelina -f docker-compose.prod.yml --env-file deploy/prod.env build --pull`, then `bash deploy/ctl.sh up`
- The database certificate lasts 825 days. Renew it before then.
- To try it on your own computer first, set `DOMAIN=localhost` (the browser will warn about the local certificate).

## Tested and not tested
`python3 tests/deploy_check.py` rehearses the database encryption, production mode, emailed codes, backup and restore
(27 checks passed). Docker was not available where this was built, so **the containers and the HTTPS proxy have never been run.**
Check your live site at https://www.ssllabs.com/ssltest/ after starting.

## Before real people use it
This setup is not a security audit. Still needed:
- An independent penetration test
- A legal review under the Digital Personal Data Protection Act, 2023 (notice, consent, breach reporting)
- A second sign-in factor for officer and admin accounts
- Monitoring and alerts, and someone responsible for them
- Image versions pinned by digest, and dependency vulnerability scanning
- Secrets in a key manager if your host offers one
