# NorthStar threat model

Owner: security workstream. Partly written: authentication and sessions are designed in full
below; the sections under "To be written" are not done yet. Do not treat an empty section as
"nothing to do"; treat it as "not written yet."

## Why this matters here

NorthStar holds data about athletes, many of them minors, and exposes it to scouts and
federations. The data has real-world value (talent is money) and real-world sensitivity
(children's records). That combination makes both fraud and privacy first-order concerns,
not compliance checkboxes.

## Assets to protect

- Player personal data, especially minors' identities and biometrics.
- Integrity of performance data (self-submitted data is a fraud surface).
- Account credentials and session tokens.
- The audit log (must stay trustworthy and append-only).

## Actors and roles

- coach, scout, federation, player, admin. Each has a different legitimate scope. See the
  User table in [schema.md](schema.md).

## Top threats (to expand)

1. **Broken access control.** A scout reading a minor's profile without consent, or a coach
   editing players outside their org. Mitigation: RBAC enforced in the API, consent checks
   before exposing minors. Every RBAC case is a test that must pass.
2. **Self-submission fraud.** Players inflating their own stats. Mitigation: anomaly-based
   fraud detection (crosses over with the ML workstream), validation on ingest, audit trail.
   Diaspora submissions (decision 0011) never become a player without a federation reviewer
   who is not the submitter; they are validated against the sport module, checked against the
   players on record (including the same name with a different date of birth), shown with the
   submitter's history, and their seasons are never counted in league analytics. No rate
   limiting yet: the submitter's history is the only brake.
3. **Duplicate / spoofed identities.** Mitigation: duplicate detection, canonical player
   records with merge tracking.
4. **Credential compromise.** Mitigation: argon2id password hashes, short signed sessions in
   an HttpOnly cookie, forgery checks. Designed in full under "Authentication and sessions"
   below, including the gaps that are still open (rate limiting, early revocation).
5. **Malicious uploads.** Bulk import and document uploads. Mitigation: upload validation,
   type and size checks. The bulk player import (`apps/api/app/services/imports.py`, built
   2026-10-22) works this way: the browser reads the CSV and sends its text, so no file is
   uploaded or stored; the text is capped at 1,000,000 characters and 500 players; unknown
   columns refuse the whole file; a cell that starts like a spreadsheet formula (= + @, or -
   followed by a letter) is refused, so a name cannot run as a formula when exported to Excel
   later; and every row passes the same checks as a player added by hand, signed consent and
   a named guardian for a minor included. Nothing is saved by the preview, the import checks
   the file again rather than trusting it, and one audit record names who imported how many
   rows into which organization. Only coaches (into their own organization) and admins may
   import. Document uploads (consent scans) are not built.

## Authentication and sessions

Built 2026-09-29. Code: `apps/api/app/security.py` (passwords, tokens), `apps/api/app/deps.py`
(reading the session, forgery check), `apps/api/app/routers/auth.py` (sign in, sign out,
`/me`). Tests: `apps/api/tests/test_auth.py` and the sign-in tests in `tests/e2e`.

### How it works

1. `POST /auth/login` takes an email and password. The password is checked against an
   **argon2id** hash (the current OWASP first choice). It is never stored or logged in plain
   text.
2. On success the API signs a token (a JWT, HS256) holding only the user id, issue time and an
   8 hour expiry, and sets it as a cookie that is **HttpOnly** (page scripts cannot read it),
   **SameSite=Lax**, and **Secure** everywhere except local development.
3. Every request re-checks the signature and the expiry, then loads the account **from the
   database**. Role, organization and whether the account is active come from there, never
   from the token, so deactivating an account or changing a role applies on the next request.
4. Scripts and tests can send the same token as `Authorization: Bearer` instead of a cookie.

### Threats and what stops them

| Threat | What stops it | Tested by |
| --- | --- | --- |
| A script injected into the page steals the session | The cookie is HttpOnly; nothing about the session is in localStorage | `test_the_session_cookie_is_invisible_to_page_scripts` (e2e) |
| Another website makes a signed-in user's browser change data (CSRF) | SameSite=Lax, plus every state-changing request with an `Origin` outside the web app's origins is refused with 403 | `test_a_cross_site_write_with_the_cookie_is_refused`, `test_a_cross_site_sign_in_is_refused` |
| Forged or altered token | HS256 signature with a server secret; the algorithm is pinned, so `alg: none` is refused | `test_an_altered_token_is_refused`, `test_an_unsigned_token_is_refused`, `test_a_token_naming_another_user_cannot_be_made_without_the_key` |
| The published development key used against a real deployment | Outside development the API refuses to start unless `JWT_SECRET` is set and at least 32 characters | `test_outside_development_a_weak_signing_key_stops_startup`, `test_a_token_signed_with_another_key_is_refused` |
| Finding out which emails have accounts | One message for wrong email, wrong password and deactivated account; a dummy hash check keeps the timing the same | `test_every_failed_sign_in_looks_the_same` |
| A stolen password database | argon2id, memory-hard; weaker hashes are upgraded at the next sign-in | `test_passwords_are_stored_as_argon2id`, `test_a_cheap_hash_is_upgraded_at_sign_in` |
| A departed staff member keeps access | The account is re-checked on every request | `test_deactivating_an_account_ends_its_session_at_once` |
| Oversized password used to make hashing expensive | Passwords over 1024 characters are refused before hashing | `test_an_oversized_password_is_refused_before_hashing` |
| Sign-ins nobody can account for | Every sign-in, failed sign-in (with the email tried, never the password) and sign-out is in the audit log | `test_sign_ins_are_audited_and_the_password_never_is` |

### Known gaps (open, and said out loud)

- **No rate limiting on sign-in.** Password guessing is slowed only by the cost of argon2.
  Next step: limit failed attempts per email and per address, and lock briefly after
  repeated failures.
- **A stolen token cannot be revoked early.** Signing out deletes the cookie, but a copy of
  the token stays valid until it expires (8 hours). Deactivating the account does stop it at
  once. A server-side session table would close this, at the cost of a lookup per request.
- **No password reset or change flow**, and no second factor. Accounts are created by the
  seed or by an admin.
- **Demo accounts.** Every synthetic account shares one published password
  (`northstar-demo`), listed on the login screen by the development-only `/dev/identities`.
  That is safe only because the data is synthetic and local. Never seed these accounts
  anywhere real.

## The profile summary (local language model)

The player profile carries a few sentences written by a local model (Ollama,
`apps/api/app/services/summary.py`). What could go wrong, and what stops it:

| Threat | What stops it | Tested by |
| --- | --- | --- |
| The summary tells a caller something the page hides from them, such as a flag | The model is given a fact sheet built from the profile after the role and consent filters, so it never sees what the caller may not; a reply that names any kind of flag the sheet does not hold is withheld | `test_a_player_reading_their_own_summary_gets_no_flags` |
| The model invents a number about a child | Every number in the reply, digits or words, must be on the fact sheet or a rounding of one; otherwise the whole summary is withheld and the page says so | `test_a_summary_with_an_invented_number_is_withheld`, `test_any_number_that_gets_through_is_on_the_sheet` |
| The model compares a child with others in words the check cannot test ("faster than most") | The sheet gives every comparison as a percentage; a reply that compares in words instead ("most", "above average", "out of", "top N%") is withheld | `test_a_comparison_in_words_is_caught`, `test_the_other_mistakes_the_model_made_are_caught` |
| The model says a flag is absent when it is open, or judges a child ("not impressive"), or forecasts something other than height | Each is withheld: the sheet never says a flag is absent, never judges, and forecasts only height | `test_the_other_mistakes_the_model_made_are_caught` |
| Finding out a hidden player exists through the summary endpoint | The same 404 as the profile, before the model is asked anything | `test_a_player_the_caller_may_not_see_is_404` |
| Player data leaving the machine | The model runs locally in docker-compose; no hosted LLM is called | (configuration: `OLLAMA_URL`) |

Known gaps. The checks prove that every number is on the sheet and that a set of known
mistakes is absent. They do not prove each sentence is true: a real number attached to the
wrong fact (the season rate given as the match rate) passes, and so does a wrong sentence that
trips no pattern. Every pattern above comes from a mistake the model made in an evaluation
where each reply was read against its sheet by hand; the PR that added this reports how many
shown summaries were still wrong on a sample the checks were not built from. The screen
labels the text as generated, and the reply is shown as plain text, never as HTML.

## Opponents and the table tennis rating

A table tennis match row names the other player (`performance_entry.opponent_player_id`), and
the profile rates each player from who they played (`apps/api/app/services/rating.py`, decision
0004). Opponents are often children. What could go wrong, and what stops it:

| Threat | What stops it | Tested by |
| --- | --- | --- |
| A profile reveals a child to someone who may not see that child | The opponent's name and profile link are sent only when the caller could open that opponent's own profile (`may_view`); otherwise the row says "a registered player". A player looking at their own record sees no opponent's name at all | `test_an_opponent_is_named_only_to_someone_who_may_open_their_profile` |
| Storing data about a child who never joined | An opponent who is not on the platform leaves nothing in the row: no name, no id, only the result | generator tests: `test_about_a_third_of_matches_are_against_outsiders` |
| Rating a child whose guardian withdrew analytics consent, or using their points to rate others | They get no rating, and every match involving them is left out of everyone's rating | `test_withdrawn_analytics_consent_takes_a_player_out_of_every_rating` |
| Faking strength by claiming wins over strong players | A self-submitted result counts only once the opponent logs the same match or it comes from a trusted source; until then it shows on the record, marked "not counted" | `test_an_unconfirmed_self_submitted_win_does_not_count` |
| A merged duplicate splits a person's record, or keeps an old spelling on screen | Matches against a merged record are attributed to the record it was merged into, under the current name | `test_a_match_against_a_merged_duplicate_belongs_to_the_surviving_record` |

Known gaps. An opponent's strength going into a month is sent even when their name is not,
because it is what makes a result readable and it does not say who they were. With very few
players in a gender and age band, a strength next to a date could narrow down who it was; at
national scale that is unlikely, but it has not been measured. Two players who both
self-submit the same invented match confirm each other; the planned mirrored-row fraud check
(decision 0004, open decision 3) is what would catch that.

## Withdrawn analytics consent

A guardian signs one form at sign-up and can withdraw any part of it later. Analytics consent
covers anything that ranks, scores or flags a child as a talent, and using their data to rank
anyone else. Withdrawing it has to reach every one of those, not just the screen in front of
the coach.

| Threat | What stops it | Tested by |
| --- | --- | --- |
| Percentile bars for a child whose analytics consent was withdrawn, or their readings in everyone else's cohort | No percentiles, and the profile says why; their readings leave the cohort reference, which rebuilds on the next request after a consent change | `test_a_withdrawn_player_gets_no_percentiles_and_is_told_why`, `test_a_withdrawn_players_readings_leave_everyone_elses_cohort` |
| A talent flag (late bloomer, breakout) still shown after a withdrawal | Hidden on the profile, the squad table and in search. The row is kept, since consent can be given again | `test_talent_flags_are_hidden_and_integrity_flags_stay`, `test_a_hidden_talent_flag_is_kept_not_deleted` |
| A withdrawal used to hide a falsified record from review | Fraud, duplicate and anomaly flags stay visible. They protect the platform and other children, and are not talent analytics | `test_talent_flags_are_hidden_and_integrity_flags_stay` |
| The local language model writing a summary about the child | No summary is written and the model is not asked; the profile says why. A model writing about a child is analytics on their data, however carefully its sentences are checked | `test_no_summary_is_written_without_analytics_consent` |
| A scout search ranking the child, or ranking others against them | No search concept matches them, and their records leave the statistics table the stat concepts rank against | `test_a_body_concept_stops_matching_a_withdrawn_player`, `test_a_late_bloomer_search_stops_matching_a_withdrawn_player`, `test_a_withdrawn_players_matches_leave_the_statistics_table` |

A withdrawal is recorded with `POST /players/{id}/consent/withdraw` (the profile's "Record a
consent withdrawal"). Anyone who may edit the record may record it: the player's coach, an
admin, or the player. Scouts and federation staff may not, since they do not hold the form.
It is audited, keeps the earlier grant on record with its end date, and for a minor names the
guardian (`test_consent_withdrawal.py`).

Known gaps. Withdrawing `data_storage` is refused, because it means erasing the record, and
erasure is not built. A withdrawn purpose cannot be granted again yet. The flags themselves are still computed by the offline job (`ml/write_flags.py`), which reads
the generator's export and does not know about consent; hiding is a read rule in the API.

## Data-flow diagram and trust boundaries

The diagram below shows how data moves between external actors, the web app, the API, the local language model, the database, and the ingestion pipelines. Dashed boxes mark trust boundaries where data crosses between different privilege or trust levels.

```mermaid
flowchart TB
    subgraph TB_EXT["Trust Boundary: External / Untrusted"]
        USER["User Browser (Coach, Scout, Federation, Player, Admin)"]
        FS_API["External FootyStats API (api.football-data-api.com)"]
        CSV["Coach CSV / Results Spreadsheets"]
    end

    subgraph TB_PIPE["Trust Boundary: Local Ingestion Pipeline (Host / CLI)"]
        FETCH["data/pipelines/footystats/fetch.py"]
        CACHE["Local Cache Folder (outside repo, real player data)"]
        LOAD["data/pipelines/footystats/load.py"]
        SYNTH["data/pipelines/synthetic/ (synthetic data only)"]
    end

    subgraph TB_APP["Trust Boundary: Application Tier (Docker / Local)"]
        WEB["Next.js Web App (:3000)"]
        API["FastAPI API (:8000, Auth, RBAC, Validation, Audit)"]
    end

    subgraph TB_DATA["Trust Boundary: Data & Local AI Tier"]
        DB[("PostgreSQL (:5432, Core Tables, JSONB, AuditLog)")]
        ML["ML Jobs (ml/, Detectors, Forecasts)"]
        OLLAMA["Ollama LLM (:11434, qwen2.5:7b / qwen2.5:3b)"]
    end

    USER -->|"HTTPS / HTTP + HttpOnly Cookie"| WEB
    WEB -->|"API Requests + Cookie + Origin Header"| API
    USER -->|"CSV / Spreadsheet Text"| WEB

    FETCH -->|"HTTPS + FOOTYSTATS_API_KEY (Boundary: pipeline -> external FootyStats API)"| FS_API
    FS_API -->|"Real Player & Match JSON"| FETCH
    FETCH -->|"Writes raw JSON"| CACHE
    CACHE -->|"Reads cached JSON"| LOAD
    LOAD -->|"Validated Rows (SQLAlchemy)"| DB
    SYNTH -->|"Synthetic Seed Rows"| DB

    API -->|"Parameterized SQL + AuditLog Inserts"| DB
    DB -->|"Filtered Facts / Profile Data"| API
    API -->|"Fact Sheet / Question Text (No External Network)"| OLLAMA
    OLLAMA -->|"Summary / Parsed Query Form"| API
    DB -->|"Read Features"| ML
    ML -->|"Write Flags & Forecasts"| DB
```

Key trust boundaries:
- **User Browser -> Next.js / FastAPI**: Untrusted input (login credentials, CSV text, search queries, form payloads). Validated by Pydantic, sport modules, and RBAC checks in `apps/api`.
- **Pipeline -> External FootyStats API**: `data/pipelines/footystats/fetch.py` sends `FOOTYSTATS_API_KEY` over HTTPS to `api.football-data-api.com` (via `data/pipelines/footystats/client.py`, which redacts the key from errors) and stores real player JSON in a local cache folder outside the Git repository (`check_outside_repo` refuses any path inside the repo). `load.py` reads that cache and writes validated rows to PostgreSQL.
- **FastAPI -> Ollama**: Player data stays on the local machine. The API sends only already-filtered profile facts to Ollama and validates the response before returning it.

## STRIDE analysis per component

| Component | Threat (STRIDE) | Risk in NorthStar | Current Mitigation | Open Gap |
| --- | --- | --- | --- | --- |
| **Next.js Web (`apps/web`)** | **S / I** (XSS stealing tokens or rendering injected text) | Stolen session or script execution in browser | Session token is in an `HttpOnly` cookie, not `localStorage`; LLM summaries are rendered as plain text, not HTML | No Content-Security-Policy header configured yet |
| **FastAPI API (`apps/api`)** | **S / T / E** (CSRF, forged JWT, privilege escalation) | Cross-site writes or role bypass | `SameSite=Lax` cookie plus `Origin` check (`check_origin`), HS256 JWT with pinned algorithm, DB re-check of active user and role on every request | No login rate limiting; no early JWT revocation before the 8 hour expiry |
| **FastAPI API (`apps/api`)** | **D** (Expensive hashing or oversized uploads) | CPU exhaustion on login or CSV import | Password length capped at 1024 chars; CSV import capped at 1,000,000 chars and 500 players | No per-IP or per-account request throttling |
| **PostgreSQL (`db`)** | **T / R** (Tampering with `audit_log` or `flag_event`) | An insider or attacker alters or deletes history | Application code only appends to `audit_log` and `flag_event` | No PostgreSQL trigger or restricted DB role blocks `UPDATE` / `DELETE` yet |
| **Data Pipelines (`data/pipelines`)** | **I / T** (Key leak, real player data committed, bad import data) | Paid `FOOTYSTATS_API_KEY` exposed or real player records pushed to public Git | `client.py` redacts the key; `fetch.py` refuses cache paths inside the repo; `.gitignore` blocks common data files; `load.py` validates against sport modules | Relies on developer discipline not to force-add files or paste real data into tests |
| **Ollama LLM (`ollama`)** | **I / T** (Hallucinated stats or leaking hidden flags) | Summary invents numbers about a child or reveals withheld flags | Fact sheet is built after role/consent checks; `summary.py` withholds replies with ungrounded numbers, flag names, or word comparisons | Real numbers attached to the wrong metric name can still pass the pattern check |

## Minors' privacy safeguards

Youth data often describes children under 18 (`Player.is_minor` derived from `date_of_birth`). The platform enforces privacy across consent, visibility, and analytics:

1. **Consent at sign-up (`apps/api/app/services/writes.py`)**: Creating a minor via `POST /players` or bulk import requires a signed consent form with a named guardian (`guardian_name`). Three open-ended rows are created in `consent`: `data_storage`, `analytics`, and `scouting_visibility`.
2. **Consent withdrawal (`POST /players/{id}/consent/withdraw`)**: A coach, admin, or the player can withdraw `analytics` or `scouting_visibility` (naming the guardian for a minor). Nothing is deleted: active granted rows get `valid_until` set to yesterday, a new `granted = false` row starts today, and `consent.withdraw` is written to `audit_log`.
3. **Visibility and non-disclosure (`apps/api/app/services/access.py`, `apps/api/app/routers/players.py`)**:
   - A scout cannot open a minor's profile unless `scouting_visibility` consent is in effect. Refused requests return **404** (not 403) so the caller cannot confirm the minor exists.
   - In `POST /search`, minors without `scouting_visibility` consent come back as redacted `withheld` cards without identifying fields.
   - In table tennis match rows (`opponent_details` in `apps/api/app/services/views.py`), `may_view` decides whether the opponent's name and profile link are shown or the row says `"a registered player"`, and players viewing their own record see no opponent names.
4. **Analytics exclusion (`apps/api/app/services/cohort.py`, `apps/api/app/services/concept_filter.py`, `apps/api/app/services/views.py`, `apps/api/app/services/rating.py`, `apps/api/app/services/flags.py`, `apps/api/app/routers/players.py`, tested in `apps/api/tests/test_analytics_consent.py`)**: Withdrawing `analytics` consent removes the minor's readings from cohort percentiles (`cohort.py` and `views.py`) and search statistics (`concept_filter.py`), hides talent flags (`late_bloomer`, `breakout` in `flags.py`) while keeping integrity flags (`fraud`, `duplicate`, `anomaly`), excludes their matches from ratings (`rating.py`), and blocks the LLM profile summary (`players.py`).
5. **Known retention and erasure gap**: Withdrawing `data_storage` is currently rejected because full record erasure is not implemented yet.

## Audit coverage and integrity guarantees

### Current audit log coverage

| Action in `audit_log` | Service / Router | Tested in |
| --- | --- | --- |
| `auth.login`, `auth.login_failed`, `auth.logout` | `apps/api/app/routers/auth.py` | `apps/api/tests/test_auth.py` |
| `player.create`, `consent.grant`, `measurement.create` | `apps/api/app/services/writes.py` | `apps/api/tests/test_writes.py` |
| `consent.withdraw` | `apps/api/app/services/writes.py` | `apps/api/tests/test_consent_withdrawal.py` |
| `players.import` | `apps/api/app/services/imports.py` | `apps/api/tests/test_import.py` |
| `results.import` | `apps/api/app/services/results_import.py` | `apps/api/tests/test_results_import.py` |
| `match_event.create`, `match_event.delete`, `match_event.details` | `apps/api/app/services/events.py` | `apps/api/tests/test_events.py`, `apps/api/tests/test_event_analysis.py` |
| `flag.dismissed`, `flag.confirmed`, `flag.needs_info` | `apps/api/app/services/flags.py` | `apps/api/tests/test_flags.py`, `apps/api/tests/test_audit_coverage.py` |
| `player.merge`, `player.unmerge` | `apps/api/app/services/merge.py` | `apps/api/tests/test_merge.py` |
| `submission.create`, `submission.approve`, `submission.update`, `submission.consent`, `submission.reject`, `submission.needs_info`, `organization.create` | `apps/api/app/services/submissions.py` | `apps/api/tests/test_submissions.py`, `apps/api/tests/test_audit_coverage.py` |

### Documented audit findings (missing or not yet built)

- **Player profile updates**: There is currently no player edit or update endpoint or service function in `apps/api/app/services/writes.py` or `apps/api/app/routers/players.py`. When player editing is added, it must write an `audit_log` entry (for example `player.update`) with before/after metadata.
- **Read access to minors' profiles**: `GET /players/{player_id}/profile` and `GET /players/{player_id}/summary` in `apps/api/app/routers/players.py` do not write an audit row when a minor's record is viewed.
- **Search and assistant queries**: `POST /search` (`apps/api/app/routers/search.py`) and `POST /assistant` (`apps/api/app/routers/assistant.py`) do not log `search.run` events yet.
- **Shortlist mutations**: `PUT /shortlist/{player_id}` and `DELETE /shortlist/{player_id}` in `apps/api/app/routers/scout.py` do not write `audit_log` rows.

### Append-only integrity guarantees

By design (`apps/api/app/models/audit_log.py` and `docs/schema.md`), `audit_log` has no `updated_at` column and no application code path that updates or deletes rows. However, append-only behavior is currently enforced by **application convention only**. There is no PostgreSQL `BEFORE UPDATE OR DELETE` trigger or restricted database role (`REVOKE UPDATE, DELETE ON audit_log`) yet; adding that database-level enforcement remains an open `TODO`.

## Incident response notes

### 1. Leaked `FOOTYSTATS_API_KEY` or `JWT_SECRET`
1. **Rotate immediately**: Generate a new `FOOTYSTATS_API_KEY` from the FootyStats dashboard (this key costs money and public repos are scraped within minutes) or generate a new `JWT_SECRET` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
2. **Deploy the new secret**: Update the `.env` or environment variables on the running API/pipeline host and restart the API. Rotating `JWT_SECRET` invalidates all active session cookies immediately.
3. **Remove from Git if committed**: If the secret was committed, do not rely on a follow-up commit deleting it. Rewrite history with `git filter-repo` (or BFG), force-push, and notify teammates to re-clone.
4. **Check for abuse**: Review FootyStats API quota usage and `audit_log` for unexpected logins or imports during the exposure window.

### 2. Real player record accidentally committed to Git
Because this repository is public, Git history is permanent once pushed and cloned.
1. **Stop and notify**: Alert the team lead and security owner immediately. Do not push additional commits on top of it.
2. **Purge from Git history**: Remove the file or commit from all branches and tags using `git filter-repo --invert-paths --path <file>` and force-push (`git push --force --all` and `--tags`), or delete and recreate the public branch/repo if needed.
3. **Coordinate local clones**: Every teammate must re-clone or hard-reset (`git fetch --all && git reset --hard origin/main`) so the purged history is not re-introduced.
4. **Assess minor impact**: If the committed data contained a minor's identity or biometrics, document the incident, affected fields, and exposure window for guardian/federation notification.

### 3. Compromised or misused account
1. **Disable the account immediately**: Set `User.is_active = false` in PostgreSQL. Because `apps/api/app/deps.py` re-checks the database on every request, active JWT sessions for that account stop working on the very next request.
2. **Preserve evidence**: Query `audit_log` by `actor_user_id`, `ip_address`, and `created_at` to see every login, import, consent change, flag decision, or merge the account performed.
3. **Contain bad changes**: Undo any unauthorized duplicate merges (`apps/api/app/services/merge.py`, `unmerge` uses the `player.merge` audit row) and review any `PlayerSubmission` or `Flag` decisions made by the account.
4. **Restore safely**: Reset the account's password to a fresh strong secret (re-hashed as argon2id) or issue a new account before setting `is_active = true`.

