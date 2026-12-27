# CONVELINA

Identity document conflict detection and correction assistance. **Advisory prototype, not a government service.**
Test it with the fictional scans in `samples/` or your own made-up data, not real IDs.

## Run
**Windows / macOS (Docker Desktop):** `docker compose up --build`  (local demo only; the Docker files have not been test-built)

**Real hosting:** see [deploy/README.md](deploy/README.md). Never put the local demo on the internet.

**Linux / WSL:**
```
sudo apt install postgresql tesseract-ocr poppler-utils
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python3 scripts/make_samples.py
scripts/run_local.sh
```
Open http://127.0.0.1:8000. In development the sign-in code is filled in on screen.

## Demo
1. Sign in, upload `samples/marksheet.png`, `pan.png`, `aadhaar.png`, then **Compare documents**.
2. Prepare a draft from a name mismatch and download the PDF.
3. Ask "Which form is used for PAN correction?", then submit for officer review.
4. Officer/admin accounts: sign in once, then make the first admin.
   - Linux: `scripts/make_admin.sh you@example.com`
   - Docker: `docker compose exec db psql -U postgres -d convelina -c "update users set role='admin' where email='you@example.com'"`
   The admin screen then promotes other users to officer.

## Test
With the server running: `python3 -m pytest` (122 tests). Black-box test over HTTP: `python3 tests/blackbox.py` (84 checks). Hosting rehearsal: `python3 tests/deploy_check.py` (27 checks, root and PostgreSQL needed). Browser walk-through with screenshots: `PYTHONPATH=. python3 tests/ui_check.py /tmp`. `python3 scripts/eval_rag.py` measures the assistant.

## Added beyond the report
- Name and date-of-birth check without signing in (nothing stored).
- "What to fix" plan: pick the correct details, get corrections in order with the rule and source for each.
- Mismatches shown letter by letter; read aloud; larger text; English, Tamil, Hindi menus and verdicts.
- "My data": activity history, download everything, delete account.

- Document guide (18 entries): law, steps, checklist, do and do not, links. No sign-in needed.
- Scanning also reads voter ID, driving licence and birth certificate (tested on fictional samples only).
- The assistant also answers correction questions for guide documents.

Half of the guide (school certificates, marriage, legal heir, bank, driving licence, ration card, patta, sale deed,
affidavits) is general guidance **not yet checked against an official text**, and the screen says so. Edit
`scripts/build_guide.py` and run it to update.

## Compared with existing tools
DigiLocker stores and shares issued documents, and its own FAQ says a document cannot be fetched when its name does
not match Aadhaar: https://www.digilocker.gov.in/assets/DIGILOCKER%20ASK%20EXPERT.pdf
CONVELINA works on that step: it shows which letters or dates differ and lists what to correct. It is not connected
to DigiLocker or any government system, it cannot verify that a document is genuine, and other tools were not surveyed.

## Security added
- Request limits per address (in memory, one server process only; `RATE_SCALE` loosens them for local testing).
- Sign-out cancels all of that account's tokens. Stricter browser headers; no third-party fonts or scripts.
- OCR programs run with memory, CPU and file-write limits and without app secrets.
- Documents under officer review cannot be deleted. Others are removed after `RETENTION_DAYS` (30) when someone next signs in.

- Production mode refuses to start with weak or missing settings; only the listed domain and limited request sizes are accepted; the mail server's certificate is checked.

Behind a proxy, configure uvicorn's `--forwarded-allow-ips`, or all visitors share one limit. Tamil and Hindi text
needs checking by a native speaker. Rule explanations and assistant answers are English only.

## Future scope from the report
| Item | What works | What does not |
| --- | --- | --- |
| DigiLocker | Upload DigiLocker or UIDAI offline e-KYC XML. OAuth 2 + PKCE connector following Requester API v1.12 | Live use needs partner approval; tested only against a local stand-in. XML signatures are not checked |
| Voice | Speak a question in English, Tamil, Hindi, Telugu, Kannada or Bengali | Answers are English. Only "which document, what to correct" questions; word lists need native review; speech recognition depends on the browser |
| Portal automation | Each plan step lists values to copy and the official site | No automatic filling, sign-in or submission |
| Offline officer app | Installable web app at `/static/verify.html` checks draft seals with no network | Not a native Android app; no offline document reading; camera scanning only where the browser supports it; not tried on a phone |
| Distributed ledger | Signed audit checkpoints sent to witness servers, compared later | Not Hyperledger. Useful only if other people run the witnesses |

DigiLocker settings: `DIGILOCKER_CLIENT_ID`, `DIGILOCKER_CLIENT_SECRET`, `DIGILOCKER_REDIRECT_URI`
(`https://your-host/api/v1/digilocker/callback`).
Witness: `python3 scripts/witness.py 8011 witness.jsonl`, and set `WITNESS_URLS` on the app.
The offline app and the microphone need HTTPS, or `localhost` for testing.

## Where the report's features are
| Report feature | File | Notes |
|---|---|---|
| Magic bytes, 10 MB, 3 pages, no scan on disk | app/ingest.py | OCR over pipes; buffer zeroing is best effort in Python |
| Aadhaar masking | app/masking.py | Over-masks 12/16 digit groups. An OCR misread digit could slip through |
| Five document parsers, passport MRZ | app/parsers.py | Simple layout rules; only clean synthetic scans and MRZ text tested |
| 80% confidence gate | app/ingest.py, main.py | Unclear scans are excluded from comparison |
| Jaro-Winkler + Levenshtein + Token Sort | app/matching.py | Extra rules for initials and word order |
| Precedence matrix | app/precedence.py | Labelled as a suggestion |
| Grounded assistant, 0.55 floor | app/rag.py, kb.json | Plus a trained classifier; see results below |
| Affidavit drafts, QR, Ed25519 | app/affidavit.py, attest.py | English only |
| Forced RLS, triggers, hash chain | sql/schema.sql | |
| Citizen, officer, admin screens | app/static | Admin screen not browser-tested |

## Substitutions from the report
| Report | Used here |
|---|---|
| FastAPI | Starlette (which FastAPI is built on) |
| Qdrant + dense semantic embeddings | Assistant guide: in-process cosine index + 1024-d lexical hashing. Act search: Qdrant when `QDRANT_URL` is set, else in memory |
| RapidFuzz, Jellyfish | Same algorithms written in Python |
| Next.js, TypeScript | Plain HTML, CSS, JavaScript |
| Firebase Auth (RS256) | Email one-time code + HS256 JWT |
| SQLAlchemy / psycopg | Parameterised libpq wrapper (app/pg.py) |
| Tesseract 5.5.0, Python 3.11 | Tesseract 5.3.4, Python 3.13 |
| Cloud Run + Supabase | Own-server setup with Docker (deploy/); not deployed |

## Limits
- **LLM:** off by default; answers are verified extracts. Set `GEMINI_API_KEY` and `GEMINI_MODEL` to rephrase them.
  That network call is untested. The citation and number check is basic and does not prove an answer is faithful.
- **Knowledge base:** 21 short entries from official pages, news reports and legal commentary (each entry says which), last added 2026-12-25.
  It is not a full survey of Indian law. Verify each rule with the authority before relying on it.

## Assistant on independently written questions (2026-12-25)
Written by a separate AI helper that saw none of the training phrases; half used for training, half held back.
| Held-back half (61 questions) | Before | After |
|---|---|---|
| Answered correctly | 28 of 42 | 33 of 42 |
| Answered wrongly | 3 | 3 |
| Off topic refused | 18 of 19 | 19 of 19 |

The held-back half was scored twice after changes, so treat it as slightly optimistic. The questions are AI-written, not from real users.
Settings were chosen by cross-validation (`ml/tune_assistant.py`). The rows about earlier question sets below predate this change.

## Assistant retrieval (2026-12-26)
The assistant retrieves from the rule base and the 18-entry document guide and answers with the stored text and its sources.
No language model writes the answer (unless a Gemini key is set, which rephrases rule answers only).
On 120 AI-written questions (`ml/retrieval_test.tsv`, `PYTHONPATH=. python3 ml/eval_retrieval.py`):

| | Before | After |
|---|---|---|
| Right document (of 94) | 27 | 40 |
| Right document and kind of answer | 14 | 28 |
| Wrong document | 4 | 4 |
| Off topic refused (of 26) | 24 | 24 |

The set was scored twice (a first, looser version was rejected for breaking other tests), so treat it as slightly optimistic.

## Document reading models (2026-12-27)
`PYTHONPATH=. python3 ml/train_docs.py` trains a document type classifier and a line tagger that fills details the
pattern rules miss (marked for the person to check). Trained and measured on generated text only; results are in
data/doc_metrics.json and on the app's "The AI" tab. Without a local language model, Ask quotes sentences from the Acts.

## Check all documents together (2026-12-27)
Choose several files at once on My documents; they are read in parallel (OCR_JOBS, default up to 3). The report compares
name, father, mother, husband or wife, date of birth, gender, place of birth and address, flags expired documents, and
gives proof, steps, things to carry and the official website for each document that needs a change (app/analyze.py).
Details are read by pattern rules from the OCR text, in English only, and have been tried on drawn specimen images,
not on real documents. Which value counts as right is a project heuristic, not a legal ruling.

**Check details** on a document lets its owner correct what was read; typed values are marked as typed. Choose
"Get ready for a passport application" for a checklist (app/goals.py), and download the result as a PDF. The checklist
uses the instruction booklet's date of birth proof list, which may be outdated; accepted address proofs are not stored.

## Every detail, and Qdrant (2026-12-27)
Documents are compared on name, parents, spouse, date of birth, gender, place of birth, address, mobile, email and blood group. The report shows all of them side by side, including those on only one document or on none. The public page compares typed details the same way.

Act search vectors go to Qdrant over its REST API when `QDRANT_URL` is set (`QDRANT_API_KEY` if needed); both compose files start it. If it cannot be reached the app searches in memory and says so on The AI page. Tested against a stand-in server only, not a real Qdrant.

## Search the Acts (2026-12-27)
"Search the Acts" on the Ask tab finds sections in 10 Acts (517 sections) with a neural retriever trained for this
corpus, combined with BM25. Data, sources, gaps and training: data/README.md. Results: data/law_metrics.json.
Optional wording by a model on your own computer: install Ollama, `ollama pull qwen2.5:3b`, then start the app with
`OLLAMA_MODEL=qwen2.5:3b`. An answer that cites no retrieved section or has a number not in them is dropped.
This step is tested with a stand-in only, not with a real model. In Docker, set OLLAMA_URL to where Ollama runs.

## Trained models and measured results (2026-12-25)
| Part | Result | What the number does not show |
|---|---|---|
| OCR, fictional scans, five types, seven damage types | 98-100% of fields on a fresh random seed; tilt is weakest | Rendered images, not photographs of real cards |
| Name classifier (random forest), synthetic pairs, unseen names | 100%; hand-written rules 96.6% | Test pairs come from the same generator as training |
| Name classifier, 24 hand-written pairs | 79.2%; flags 6/8 different people with the rules (rules alone 4/8) | Small set |
| Assistant, 30 earlier held-out questions | 17/18 in scope, 11/12 off topic refused (the miss is a ration card question the guide now answers) | Questions and training phrases have the same author |
| Assistant, 25 questions written before the latest rules were added | 16/17 in scope (8/17 before), 8/8 off topic refused | Same author as the training phrases |
| Assistant, 10 + 10 earlier questions | 7/10 in scope, 10/10 off topic refused | Small set |

Retrain: `python3 ml/train_names.py` and `python3 ml/train_assistant.py`. Measure OCR: `python3 ml/eval_ocr.py 123`.
The name model can only make a result more cautious. The assistant model only picks a stored rule or refuses.
Load model files only from a source you trust (they are pickle files).

- **Not built:** Tamil/Hindi drafts, portal automation, native mobile app, officer side-by-side image diff
  (scans are deliberately not kept).
- **Security:** RLS does not stop a database superuser. The app role sets its own tenant id, so SQL injection
  would defeat RLS (queries are parameterised). The hash chain detects edits, but not removal of the newest entries
  unless you record the head hash elsewhere. Rate limits are held in one process.
  No penetration test or legal review has been done, and officer and admin accounts have no second sign-in factor.

## Install on a phone
The site can be installed with its own icon and full-screen view. Browsers allow this only over HTTPS or on `localhost`.

- **Demo with an Android phone and a PC (no domain needed):** run the server on the PC, turn on USB debugging on the phone, connect the cable, open `chrome://inspect/#devices` in Chrome on the PC, choose *Port forwarding* and add `8000` to `localhost:8000`. On the phone open `http://localhost:8000`, then menu > *Add to Home screen* / *Install app*. The phone must stay connected.
- **Hosted:** deploy as in `deploy/README.md` (HTTPS), open the address on the phone, then *Install app* (Android) or Share > *Add to Home Screen* (iPhone).

Signing in, reading documents and comparing need the server. Without it the installed app only opens its screens.

## Security
See [SECURITY.md](SECURITY.md) for what is protected and what is not. Settings: `REQUIRE_MFA` (on in production), `MAX_DOCUMENTS` (30).
