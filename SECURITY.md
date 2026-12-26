# CONVELINA security

| Area | In place |
|---|---|
| Sign-in | Emailed one-time code (5 minutes, 5 tries, 3 requests per 10 minutes); authenticator-app second step, required for officers and admins in production; 1-hour tokens; sign-out cancels all tokens; 15-minute idle sign-out |
| Access | Row-level security in the database; limited database role; roles re-read on every request |
| Data | Document fields, mismatches, drafts, officer notes and authenticator secrets encrypted; key rotation; Aadhaar numbers masked |
| Storage | Uploaded scans are never written to disk; old documents deleted after 30 days; per-account limit of 30; encrypted backups |
| Documents | Only genuine PDF, JPEG, PNG or identity XML; size and page limits; readers run with memory and time limits; signed (Ed25519) drafts |
| Application | Strict content security policy, host check, request size and rate limits, parameterised queries, no user text run as markup |
| Records | Append-only hash-chained audit log with optional outside witnesses; refused sign-ins logged without addresses or codes |

## Not protected, or not yet checked
- No independent penetration test or legal review.
- Email address and name are stored unencrypted, because sign-in needs to look them up.
- Anyone who gets the server itself (keys and database together) can read the data.
- Signatures on DigiLocker or UIDAI XML files are not checked.
- Uploaded files are not virus-scanned.
- Libraries have not been checked against a vulnerability database.
- The containers and HTTPS proxy have never been run.
