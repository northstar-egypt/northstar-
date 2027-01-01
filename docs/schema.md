# NorthStar data schema (first draft)

This is the data contract for the whole team. It will be iterated on. Treat changes to the
core tables as significant: propose them in a pull request and flag the relevant workstreams.

Status: draft for review before the first team meeting. Field lists are complete enough to
build against, but names and nullability may still change. Anything uncertain is marked
`TODO`.

## The core design decision: shared core + JSON sport modules

Every table below splits into two kinds of data.

- **Shared core.** Player identity, biometrics, time-series measurements, organizations, and
  the people who use the system are the same idea in every sport. These live in normal
  relational columns with real types, constraints, and indexes.
- **Sport-specific performance.** A football shot map and a table tennis rally-length
  distribution have nothing in common. Rather than add a column per sport (which turns the
  schema into a graveyard of mostly-null fields), sport-specific metrics live in a single
  JSON field, `PerformanceEntry.metrics`, validated by a per-sport JSON schema stored in
  `packages/shared`.

### Why

- **Adding a sport is a config change, not a migration.** A new sport ships as a new
  validation schema plus metric definitions. No `ALTER TABLE`, no downtime, no coordination
  across nine people.
- **The core stays clean and queryable.** Joins, indexes, and foreign keys work normally on
  the data that is actually shared, which is most of what the analytics and access-control
  layers care about.
- **Validation is explicit and versioned.** The JSON is not a free-for-all. Each entry
  records which sport schema and version validated it, so we can evolve metrics safely and
  know exactly what shape any historical row is in.

### The trade-off we are accepting

JSON metrics are not enforced by the database. A malformed metrics blob is a bug the
application and pipeline validation layer must catch, not the database. We accept this
because the alternative (a rigid column per metric per sport) does not generalize, and
generalization across sports is an explicit evaluation target. PostgreSQL `JSONB` still lets
us index and query inside the blob when a specific metric becomes hot enough to warrant it.

### Conventions used below

- Primary keys are `UUID` unless noted. UUIDs avoid cross-source id collisions when merging
  data from FootyStats, spreadsheet imports, and manual entry.
- Timestamps are `TIMESTAMPTZ`, stored in UTC.
- `created_at` and `updated_at` exist on every table and are omitted from the field lists
  for brevity.
- "FK" means foreign key. "nullable" is called out explicitly; assume `NOT NULL` otherwise.
- Enums are documented as a fixed value set. They can be Postgres enums or a lookup table.
  Draft leaves that as a `TODO` per enum.

---

## Player

The person. Sport-agnostic identity and biometrics. One row per real human. Deduplication
across sources is a data-engineering concern; `Player` is the canonical record a duplicate
resolves to.

| Field                | Type          | Notes                                                             |
| -------------------- | ------------- | ----------------------------------------------------------------- |
| id                   | UUID PK       |                                                                   |
| full_name            | text          | Display name.                                                     |
| known_as             | text, null    | Short or common name.                                             |
| date_of_birth        | date, null    | Drives all age and maturity math. Null when a source hides it.    |
| sex                  | enum, null    | `male` / `female`. TODO confirm value set.                        |
| nationality          | text[]        | ISO 3166-1 alpha-2 codes (`EG`). Array: diaspora players are dual. |
| is_egypt_eligible    | boolean       | Core to the diaspora tier. Derived or manually set.               |
| primary_sport        | enum          | `football` / `table_tennis`. Extensible. See sport modules.       |
| tier                 | enum, null    | `pro` / `youth` / `diaspora`. Football tiers; null for others.    |
| position             | text, null    | Sport-specific role, for example `ST`. TODO: move to JSON? See note. |
| is_minor             | boolean       | Derived from date_of_birth. Gates privacy safeguards.             |
| external_ids         | JSONB         | Source ids, for example `{"footystats": 123, "transfermarkt": "x"}`. |
| status               | enum          | `active` / `archived` / `merged`. `merged` points via merged_into. |
| merged_into          | UUID FK, null | Self-reference. Set when this record was merged into another.     |

Notes:
- `position` is borderline. It is close to sport-specific, but so central to football
  analytics (age curves are per position) that a first-class nullable column is pragmatic.
  Open question for the first meeting. It may become a typed field inside the sport module.
- Biometrics that change over time (height, weight) are NOT here. They are `Measurement`
  rows, because tracking them over time is the point.

## Organization

Any club, academy, national team, or federation. Self-referencing so an academy can belong
to a club and a club can sit under a federation.

| Field           | Type          | Notes                                                        |
| --------------- | ------------- | ------------------------------------------------------------ |
| id              | UUID PK       |                                                              |
| name            | text          |                                                              |
| type            | enum          | `club` / `academy` / `national_team` / `federation`.         |
| sport           | enum, null    | Null for multi-sport bodies.                                 |
| country         | text          | ISO 3166-1 alpha-2 code (`EG`).                              |
| region          | text, null    | Egyptian governorate, an ISO 3166-2:EG code (`EG-ALX`); the 27 codes, names and populations are in `apps/api/app/regions.py`. Null abroad and for national bodies. Drives coverage by governorate on the oversight screen. |
| parent_org_id   | UUID FK, null | Self-reference for hierarchy.                                |
| external_ids    | JSONB         | Source ids.                                                  |

## PlayerOrganization

The many-to-many link between players and organizations over time. A player can move
between academies and clubs; this table is the history of those affiliations.

| Field            | Type          | Notes                                                        |
| ---------------- | ------------- | ------------------------------------------------------------ |
| id               | UUID PK       |                                                              |
| player_id        | UUID FK       | To Player.                                                   |
| organization_id  | UUID FK       | To Organization.                                             |
| role             | enum          | `player` / `youth_prospect` / `trialist`. TODO value set.    |
| start_date       | date          |                                                              |
| end_date         | date, null    | Null means current.                                          |
| shirt_number     | int, null     |                                                              |

Constraint: no two overlapping active affiliations of the same role for one player at one
org. TODO: exact constraint.

## Measurement

Time-series of things we measure directly about a player: biometrics and physical tests.
Sport-agnostic and long-format (one row per player per metric per date), which makes growth
curves and maturity math straightforward.

| Field          | Type          | Notes                                                          |
| -------------- | ------------- | -------------------------------------------------------------- |
| id             | UUID PK       |                                                                |
| player_id      | UUID FK       | To Player.                                                     |
| measured_at    | date          | When the measurement was taken.                                |
| metric         | enum/text     | `height_cm` / `weight_kg` / `sprint_10m_s` / etc. Controlled.  |
| value          | numeric       |                                                                |
| unit           | text          | Stored explicitly to avoid ambiguity.                          |
| source         | enum          | `coach_logged` / `self_submitted` / `import` / `api`.          |
| recorded_by    | UUID FK, null | To User, when a human entered it. Null for automated ingest.   |
| confidence     | enum, null    | `measured` / `estimated`. Maturity models care about this.     |

Why long-format and not wide columns: sports and academies measure different things, and we
want to add a new physical test without a migration. Same philosophy as the JSON metrics,
applied to structured numeric time-series.

## PerformanceEntry

Sport-specific performance for a period (a match, a session, a tournament, or an aggregate
window). This is where the JSON sport module lives.

| Field            | Type          | Notes                                                          |
| ---------------- | ------------- | -------------------------------------------------------------- |
| id               | UUID PK       |                                                                |
| player_id        | UUID FK       | To Player.                                                     |
| sport            | enum          | Which sport's schema validates `metrics`.                      |
| period_type      | enum          | `match` / `session` / `tournament` / `season_aggregate`.       |
| period_start     | date          |                                                                |
| period_end       | date, null    | Null for a point-in-time event.                                |
| event            | text, null    | The competition or tournament ("WTT Youth Contender Cairo 2026"). Set by the results import; most coach-logged matches have none. Core, not a metric, because every sport has one and it is not a statistic. |
| organization_id  | UUID FK, null | The club/academy context, if any.                              |
| opponent_org_id  | UUID FK, null | For match-type entries.                                        |
| opponent_player_id | UUID FK, null | The opponent in a one-on-one sport (table tennis), when registered on the platform. Null otherwise, and nothing about an unregistered opponent is stored. See decision 0004. |
| metrics          | JSONB         | Sport-specific payload. Validated against schema_ref.          |
| schema_ref       | text          | Which kind of record, e.g. `football.match.v1`. A sport module defines it. |
| source           | enum          | `api` / `scrape` / `coach_logged` / `self_submitted` / `import`. |
| is_validated     | boolean       | Whether the record came from a trusted source (API, coach). Module validity is computed from `schema_ref`. |

Example `metrics` for a football match (`football.match.v1`):

```json
{
  "minutes_played": 90,
  "shots": 3,
  "shots_on_target": 2,
  "goals": 1,
  "assists": 0,
  "key_passes": 1,
  "passes_attempted": 40,
  "passes_completed": 33,
  "tackles": 2,
  "distance_km": 10.2,
  "yellow_cards": 0,
  "red_cards": 0
}
```

Example `metrics` for a table tennis match (`table_tennis.match.v1`):

```json
{
  "best_of": 5,
  "sets_won": 3,
  "sets_lost": 1,
  "points_won": 44,
  "points_lost": 35,
  "service_winners": 3,
  "unforced_errors": 6
}
```

The sport modules that define and validate these payloads live in `packages/shared/sports`,
one file per sport, so the frontend, backend, pipelines and ML code all read one source of
truth. See `packages/shared/README.md` for what a module contains.

## MatchEvent

One thing a player did in a match (a shot, a pass, a tackle), tagged by a coach from a
recording of the match. The video stays on the coach's device; only the tag is stored. Event
types and outcomes come from the sport module (`events`), so this table holds only what every
sport's events share. See decision 0005.

| Field           | Type          | Notes                                                          |
| --------------- | ------------- | -------------------------------------------------------------- |
| id              | UUID PK       |                                                                |
| player_id       | UUID FK       | To Player.                                                     |
| organization_id | UUID FK, null | The club whose coach tagged it; its coaches may remove it.     |
| sport           | enum          | Whose module validates `event_type` and `outcome`.             |
| match_date      | date          |                                                                |
| match_label     | text, null    | The coach's short name for the match, e.g. "vs Zamalek U15".   |
| event_type      | text          | From the sport module, e.g. `shot`.                            |
| outcome         | text          | One of that type's outcomes, e.g. `goal`.                      |
| x, y            | float, null   | Where on the pitch, 0 to 100: x from own goal line to the opponent's, y from left touchline to right, as the team attacks. |
| video_seconds   | float, null   | Time in the coach's video, so the tag can be checked again.    |
| details         | JSONB, null   | What the coach added after the outcome, `{detail: value}`: where in the goal, technique, situation, keeper distance; a table tennis stroke. Which details exist is the sport module's (`events.types.<type>.details`). Decision 0007. |
| source          | enum          | `coach_tagged`.                                                |
| tagged_by       | UUID FK, null | To User. Null on tags made by the synthetic data generator.    |

## TeamSeasonStat

A team's season in one competition, as a professional data provider (FootyStats) publishes it:
results, goals and xG for and against, possession, goal timing, set pieces. Team gap analysis
reads it (decision 0003). The statistics are a JSON payload validated by the sport module's
`teamPeriods`, so a new team statistic is a config change, as for players.

| Field           | Type          | Notes                                                          |
| --------------- | ------------- | -------------------------------------------------------------- |
| id              | UUID PK       |                                                                |
| organization_id | UUID FK       | To Organization: the club or national team.                    |
| sport           | enum          | Whose module validates `metrics`.                              |
| competition     | text          | As published, e.g. "Egyptian Premier League".                  |
| season          | text          | e.g. "2025/26".                                                |
| period_start, period_end | date |                                                                |
| schema_ref      | text          | The module's team period, e.g. `football.team_season.v1`.      |
| metrics         | JSONB         | The statistics.                                                |
| source          | enum          | `api` for a data provider's feed.                              |

Unique on (organization, competition, season, schema_ref). A player's season in the same
competition is a `PerformanceEntry` with `football.season_aggregate.v2` and `event` set to the
competition and season.

## Match

One played match between two teams in a competition (decision 0012). Match insights read it
(`ml/pro/insights.py`). Each side's statistics are a JSON payload validated by the sport module's
`teamPeriods` (football: `football.team_match.v1`: goals, xG, shots, possession, and what else
the source lists), so a new match statistic is a config change.

| Field                | Type        | Notes                                                       |
| -------------------- | ----------- | ----------------------------------------------------------- |
| id                   | UUID PK     |                                                             |
| sport                | enum        | Whose module validates the metrics.                         |
| competition, season  | text        | As for TeamSeasonStat.                                      |
| kickoff              | timestamptz | UTC.                                                        |
| home_organization_id, away_organization_id | UUID FK | To Organization. Never the same club.   |
| home_score, away_score | int       | Not negative.                                               |
| schema_ref           | text        | The module's team period for both sides.                    |
| home_metrics, away_metrics | JSONB | Each side's statistics.                                     |
| source               | enum        | `footystats`, `public_record` (the real Egyptian league), or `api` for the synthetic league. |
| external_id          | text, null  | The source's match id, so a reload finds it again.          |

Unique on (source, external_id).

## Fixture

A match still to be played, as the league published it (decision 0021). A Match needs a score, so
this is a table of its own; the next load drops a fixture once it is played. The next opponent page
reads it.

| Field                | Type        | Notes                                                       |
| -------------------- | ----------- | ----------------------------------------------------------- |
| id                   | UUID PK     |                                                             |
| sport, competition, season | text  | As for Match.                                               |
| day                  | date        | The day only: hours move until late.                        |
| home_organization_id, away_organization_id | UUID FK | To Organization. Never the same club.   |
| source, external_id  | text        | As for Match. Unique together.                              |

## VideoAnalysis

One analysed stretch of match video from a fixed camera (decision 0013, `ml/vision`). The
numbers are JSON in `report`, each block validated by the sport module's `videoPeriods`
(football: `football.video_player.v1` per tracked player: minutes, distance, metres per minute,
top speed, sprints; `football.video_team.v1` per team: width, depth, compactness, line height).
The report layout is in `data/pipelines/video/README.md`.

A tracked player is a track until a coach says which of their players it is (decision 0014,
`app/services/video.py`). That writes an ordinary `PerformanceEntry` with the track's numbers,
under the clip's player schema and source, and keeps its id in `report.named`:
`{"<track>": "<performance entry id>"}`. The name is always read through the entry, so it follows
a merged record and goes when the player is deleted.

| Field                | Type        | Notes                                                       |
| -------------------- | ----------- | ----------------------------------------------------------- |
| id                   | UUID PK     |                                                             |
| sport                | text        | Whose module validates the report.                          |
| title                | text        | What the screen calls the clip.                             |
| match_id             | UUID FK, null | To Match, when the clip is of a match on record.          |
| organization_id      | UUID FK, null | To Organization: the academy whose match it is. Only its coaches may open it. Empty for outside footage loaded by hand, which every coach may open. Deleted with the academy. |
| start_seconds, duration_seconds | float | Which stretch of the video. Duration above 0.        |
| player_schema_ref, team_schema_ref | text | The module's video periods.                      |
| report               | JSONB       | Players, teams, pitch size, and the measured accuracy if graded. |
| source               | text        | `soccertrack` for the public test footage (local only), `academy_video` for a coach's upload. |
| external_id          | text, null  | Clip id and stretch, so a reload replaces the row.          |

Unique on (source, external_id).

## VideoUpload

A match video a coach sent in, from its arrival to its analysis (decision 0017,
`app/services/video_upload.py`). The file is on disk under `VIDEO_DIR`, named by this id, never in
the database.

| Field             | Type          | Notes                                                        |
| ----------------- | ------------- | ------------------------------------------------------------ |
| id                | UUID PK       | Also the file's name.                                        |
| organization_id   | UUID FK       | To Organization. Only its coaches see the upload.            |
| uploaded_by_user_id | UUID FK, null | To User.                                                   |
| video_analysis_id | UUID FK, null | To VideoAnalysis, once processed.                            |
| sport             | text          | `football`, the one sport with a tracker.                    |
| title, played_on  | text, date    | What the coach calls the match, and its day.                 |
| size_bytes        | bigint        | Announced before the file is sent; a file of another size is refused. |
| camera            | JSONB, null   | Null for a video that is only cut into clips. Pitch `length` and `width` in metres, `frame` size, and `points`: the pitch points the coach marked, in pixels. |
| status            | text          | `receiving`, `waiting`, `processing`, `done`, `failed`, or `kept` (only for clips). |
| problem           | text, null    | When failed: why, in words for the coach.                    |

## OpponentClip

A few seconds of match video a coach kept about another club (decision 0022,
`app/services/opponent_clips.py`). Seen by the academy's own coaches only. Deleted with its video,
its saved moment or the academy.

| Field             | Type          | Notes                                                        |
| ----------------- | ------------- | ------------------------------------------------------------ |
| id                | UUID PK       |                                                              |
| organization_id   | UUID FK       | To Organization: whose clip it is.                           |
| opponent_id       | UUID FK       | To Organization: the club it is about.                       |
| created_by_user_id | UUID FK, null | To User.                                                    |
| video_upload_id   | UUID FK, null | To VideoUpload. Exactly one of this and the next is set.     |
| video_mark_id     | UUID FK, null | To VideoMark. Once for each academy and opponent.            |
| start, end        | float, null   | Seconds in the uploaded file. Null for a saved moment, which has its own times. |
| phase             | text          | `attack`, `defence`, `set_piece` or `other`: what the opponent is doing. |
| note              | text          | What to notice.                                              |

## VideoMark

A moment somebody marked on a match video and kept (decision 0020, `app/services/video_marks.py`). Seen by
its author and their organisation; changed only by its author. Deleted with the clip, the author or the
organisation.

| Field             | Type          | Notes                                                        |
| ----------------- | ------------- | ------------------------------------------------------------ |
| id                | UUID PK       |                                                              |
| video_analysis_id | UUID FK       | To VideoAnalysis.                                            |
| user_id           | UUID FK       | To User: who marked it.                                      |
| organization_id   | UUID FK, null | To Organization: whose people share it. Empty: only the author. |
| first_track, second_track | int, int null | Tracks in the clip's report, never people. No second one is a shot. |
| kick, arrive      | float, float null | Seconds from the clip's start.                           |
| reading           | JSONB         | What the server read there: `kind`, `verdict`, `before`, `after`, `metres`, `forward`, `xg`. |
| was_right         | bool, null    | The author's own verdict on that reading.                    |

## User

An account that logs into the platform. Distinct from Player: a player may or may not have a
user account, and most users (coaches, scouts, federation staff) are not players.

| Field            | Type          | Notes                                                          |
| ---------------- | ------------- | -------------------------------------------------------------- |
| id               | UUID PK       |                                                                |
| email            | citext        | Unique. Case-insensitive.                                      |
| password_hash    | text          | Hashed only. Never store plaintext. TODO: hashing choice.      |
| full_name        | text          |                                                                |
| role             | enum          | `coach` / `scout` / `federation` / `player` / `admin`.         |
| organization_id  | UUID FK, null | The org this user belongs to. Scopes what they can see.        |
| linked_player_id | UUID FK, null | Set when the user is also a player (self-submission, profile). |
| is_active        | boolean       |                                                                |
| last_login_at    | timestamptz, null |                                                            |

Role is the anchor of the access-control workstream. Draft role intent:
- **coach**: log and edit players within their academy/club.
- **scout**: search and view across scope; cannot edit player records.
- **federation**: oversight and review dashboards; broad read, review actions.
- **player**: view and manage their own profile and self-submissions.
- **admin**: system administration. TODO: confirm this role belongs here vs a separate flag.

## ShortlistEntry

A player a scout or federation staff member saved, with their own note. The scout's home page
opens with it, and `/shortlist` lists it in full with the notes. Private to the user: nobody else sees another user's shortlist. Saving a player
grants no access: the list is read through the same visibility rule as every other screen, so a
player whose consent is withdrawn after being saved is counted as withheld, not shown.

| Column     | Type      | Notes                                                    |
|------------|-----------|----------------------------------------------------------|
| id         | UUID PK   |                                                          |
| user_id    | UUID FK   | To User. Deleting the user deletes their list.           |
| player_id  | UUID FK   | To Player.                                               |
| note       | text      | The user's own words. Empty is allowed.                  |
| created_at | timestamp | When the player was saved.                               |
| updated_at | timestamp | When the note last changed.                              |

One row per user and player (`uq_shortlist_entry_user_player`). Migration 0009.

## ScoutCase

One organisation's file on one player, from found to decided (decision 0016). Read only by scouts
and federation staff of that organisation. The step it is at (watch, check, decide, decided) is
worked out from its entries and the player's record, never stored. Migration 0013.

| Column            | Type      | Notes                                                         |
|-------------------|-----------|---------------------------------------------------------------|
| id                | UUID PK   |                                                               |
| organization_id   | UUID FK   | To Organization. One case per organisation and player.        |
| player_id         | UUID FK   | To Player.                                                    |
| opened_by_user_id | UUID FK   | To User. Null when the account is gone.                       |
| found_via         | text      | `overlooked` / `breakout` / `scout`.                          |
| found_reason      | text      | The list's own sentence that day. Empty when a scout found them. |

### ScoutCaseEntry

Added, never changed. A check constraint keeps each kind to its own columns.

| Column         | Type     | Notes                                                       |
|----------------|----------|-------------------------------------------------------------|
| id             | UUID PK  |                                                             |
| case_id        | UUID FK  | To ScoutCase.                                               |
| author_user_id | UUID FK  | To User. Null when the account is gone.                     |
| kind           | text     | `report` / `decision`.                                      |
| body           | text     | What the scout saw, or the reason for the decision.         |
| watched_on     | date     | Reports only. The day of the match.                         |
| match_label    | text     | Reports only, optional.                                     |
| rating         | smallint | Reports only. How well they played, 1 to 5.                 |
| verdict        | text     | Decisions only. `sign` / `watch` / `drop`.                  |

Both tables have `created_at` and `updated_at`.

## ReleaseDecision

What an academy decided about keeping a young player (`app/services/release.py`). Read only by the
coaches of that academy. Added, never changed: a changed mind is a new row. Migration 0018.

| Column             | Type      | Notes                                                        |
|--------------------|-----------|--------------------------------------------------------------|
| id                 | UUID PK   |                                                              |
| organization_id    | UUID FK   | To Organization: whose decision it is.                       |
| player_id          | UUID FK   | To Player.                                                   |
| decided_by_user_id | UUID FK   | To User. Null when the account is gone.                      |
| decision           | text      | `keep` / `release` / `wait`.                                 |
| reason             | text      | The coach's words.                                           |
| shown              | JSONB     | What the screen said that day: headline, place, open questions. |

It has `created_at` and `updated_at`.

## PlayerSubmission

An Egypt-eligible player abroad, submitted by a scout, federation staff or the player, for the
federation to verify (decision 0011). It is not a player: nothing in it reaches search, the
profile's analytics or the ML until a federation reviewer approves it. Approval creates the
player (tier `diaspora`) or attaches the submission to one already on record; the submitted
seasons stay here and are shown on the profile as submitted, never counted in league
analytics. Seen by its submitter and federation staff only. Service:
`apps/api/app/services/submissions.py`.

| Column               | Type          | Notes                                                              |
|----------------------|---------------|--------------------------------------------------------------------|
| id                   | UUID PK       |                                                                    |
| submitted_by_user_id | UUID FK, null | To User. Null if the account is deleted.                           |
| submitter_role       | text          | scout, player or federation, when submitted.                       |
| status               | text          | pending, awaiting_consent, needs_info, approved, rejected.         |
| sport                | text          | `football`: the diaspora tier is football's.                       |
| full_name, known_as  | text          | The claimed identity.                                              |
| date_of_birth        | date          |                                                                    |
| sex                  | text, null    | The player's gender, as on `player`.                               |
| nationality          | text[]        | ISO 3166-1 alpha-2 codes.                                          |
| eligibility_basis    | text          | Why they could play for Egypt (EligibilityBasis), as claimed.      |
| position             | text, null    | A football position code.                                          |
| club_name, club_country | text       | The club abroad. Approval finds it by name and country, or adds it. |
| competition          | text, null    | The league abroad.                                                 |
| source_url           | text          | Where the claims can be checked. http(s) only.                     |
| note                 | text          | The submitter's note.                                              |
| seasons              | JSONB         | `[{competition, season, metrics}]`, metrics a `football.season_basic.v1` record. |
| consent              | JSONB         | The sign-up form as recorded: signed, guardian name, by whom, when. |
| checks               | JSONB         | The checks on arrival, rerun on every change.                      |
| reviewed_by_user_id  | UUID FK, null | To User.                                                           |
| reviewed_at          | timestamp, null |                                                                  |
| review_reason        | text, null    | Required with every decision; the submitter sees it.               |
| player_id            | UUID FK, null | To Player: the record the submission became or was attached to.   |
| created_at, updated_at | timestamp   |                                                                    |

Indexed on submitter, status and player. Migration 0010.

## Consent

Consent and privacy records, first-class because much of the youth data is about minors.
One player can have multiple consent records over time and per purpose.

| Field              | Type          | Notes                                                        |
| ------------------ | ------------- | ------------------------------------------------------------ |
| id                 | UUID PK       |                                                              |
| player_id          | UUID FK       | To Player.                                                   |
| purpose            | enum          | `data_storage` / `analytics` / `scouting_visibility` / etc.  |
| granted            | boolean       | Current state for this purpose.                              |
| granted_by         | text          | Who consented: the player, or a guardian for a minor.        |
| guardian_name      | text, null    | Required when the player is a minor. TODO enforce.           |
| valid_from         | date          |                                                              |
| valid_until        | date, null    | Null means open-ended.                                       |
| document_ref       | text, null    | Pointer to a stored consent document, if any.                |

The application must check relevant consent before exposing a minor's profile to scouts.
That enforcement is an access-control concern; this table is the record it reads.

Consent is collected at sign-up. Joining the platform means signing one form that covers
`data_storage`, `analytics` and `scouting_visibility`, signed by a named guardian for a minor
and by the player for an adult, so every player starts with three granted, open-ended rows.
A withdrawal (`POST /players/{id}/consent/withdraw`, recorded by the player's coach, an admin
or the player) deletes nothing: each granted row in effect gets `valid_until` set to the day
before, and a new `granted = false` row starts today, naming who withdrew. An `audit_log` row
records the request. A minor without a granted `scouting_visibility` row is hidden from scouts
again. `data_storage` cannot be withdrawn this way, since without it the record has to be
erased, which is a separate flow not yet built.

## Flag

A claim one of the models made about a player, and the case a reviewer works on. Added after
the wireframing exercise, which found this to be the largest single gap in the schema: the
ML track writes flags, the application track reads them, and the security track audits the
decisions, so it belongs in the shared core rather than inside any one workstream.

| Field             | Type          | Notes                                                        |
| ----------------- | ------------- | ------------------------------------------------------------ |
| id                | UUID PK       |                                                              |
| player_id         | UUID FK       | To Player. Cascades on delete.                               |
| type              | text          | `overlooked` / `fraud` / `duplicate` / `anomaly` / `breakout` / `consent`. `late_bloomer` is retired (decision 0015) and never shown. |
| status            | text          | `open` / `confirmed` / `dismissed` / `needs_info`.           |
| confidence        | float, null   | 0 to 1. Null when the detector is a rule with no calibrated probability, which is currently all of them. |
| reason            | text          | The sentence shown to a reviewer, written for a coach to read. Not optional. |
| evidence          | JSONB         | What the detector matched on. Shape differs per flag type, like `PerformanceEntry.metrics`. |
| detector_name     | text          | Which detector raised it.                                    |
| detector_version  | text          | Which version. A score computed later has to say which model produced the flags it scored. |
| dedupe_key        | text, unique  | Stable identity for this case, so a rerun recognises it.     |
| raised_at         | timestamptz   |                                                              |
| related_player_id | UUID FK, null | The other record in a suspected duplicate pair. Null otherwise. |

Only three types reach the integrity board: `fraud`, `duplicate` and `anomaly`. Overlooked
talent is not an integrity concern and surfaces on the player profile and the scout's home instead.

**`dedupe_key` and reruns.** A detector that runs nightly finds the same case every night.
Without a stable identity for a case, a reviewer who dismisses a false positive is handed it
again the next morning, and with the detectors currently at 0.6 to 0.8 precision that is how a
review queue gets abandoned. The key is a hash over the player, the type, and a coarse
fingerprint of what the evidence was about. It deliberately excludes the confidence and the
exact numbers, so ordinary drift does not manufacture a new case. It includes the fingerprint,
so a materially different observation raises a genuinely new flag rather than being swallowed
by an old dismissal. A dismissal sticks, but it cannot hide something new.

## FlagEvent

Append-only history of what happened to a flag. Never updated or deleted; a correction is
another event.

| Field         | Type          | Notes                                                           |
| ------------- | ------------- | --------------------------------------------------------------- |
| id            | UUID PK       |                                                                 |
| flag_id       | UUID FK       | To Flag. Cascades on delete.                                    |
| actor_user_id | UUID FK, null | Null for system actions, which is every `raised` event.         |
| action        | text          | `raised` / `confirmed` / `dismissed` / `needs_info` / `reopened` / `commented`. |
| reason        | text, null    | Required for a human decision, absent on `raised`.              |
| created_at    | timestamptz   |                                                                 |

Two tables rather than one mutable row, for two reasons. The integrity board has to show a
case's history so two reviewers do not both work the same flag and so a decision can be
revisited with its context intact; a single row can only show the latest decision. And each
decision plus its reason is a labelled example, which is what the detectors' precision and
recall are computed from. An append-only log is a training set. An overwritten column is not.

---

## AuditLog

Append-only record of who did what. Feeds both the security workstream (accountability) and
the integrity board (surfacing suspicious activity). Never updated or deleted.

| Field          | Type          | Notes                                                           |
| -------------- | ------------- | --------------------------------------------------------------- |
| id             | UUID PK       |                                                                 |
| actor_user_id  | UUID FK, null | Who did it. Null for system actions.                            |
| action         | text          | For example `player.update`, `login.success`, `search.run`.     |
| entity_type    | text, null    | For example `Player`, `PerformanceEntry`.                       |
| entity_id      | UUID, null    | The affected row.                                               |
| metadata       | JSONB, null   | Before/after diff, request context, flags raised.               |
| ip_address     | inet, null    |                                                                 |
| created_at     | timestamptz   | Indexed. This is the query axis.                                |

Append-only is a rule, not a suggestion. No `UPDATE` or `DELETE`. TODO: enforce with
permissions or a trigger.

---

## Relationship overview

```
User ----< AuditLog
User >---- Organization
User ----- Player            (optional link via linked_player_id)

Organization --< Organization        (parent hierarchy)
Player --< PlayerOrganization >-- Organization
Player --< Measurement
Player --< PerformanceEntry >-- Organization   (context and opponent)
PerformanceEntry >-- Player                     (opponent, one-on-one sports)
Player --< Consent
Player --< Flag --< FlagEvent
Player --< ReleaseDecision >-- Organization
Flag ----- Player            (related_player_id, the other half of a duplicate pair)
FlagEvent >---- User         (who decided, null for system)
Player --- Player            (merged_into self-reference for dedup)
Match --< VideoAnalysis      (optional: a clip need not be of a match on record)
Organization --< VideoAnalysis   (optional: outside footage belongs to nobody)
Organization --< VideoUpload
VideoUpload --- VideoAnalysis    (once processed)
Organization --< OpponentClip    (whose it is, and whom it is about)
VideoUpload --< OpponentClip
VideoMark --< OpponentClip
```

`--<` means one-to-many, `>--` the many side, `---` a link.

## Open questions for the first meeting

- Is `position` a core column or part of the football sport module?
- Password hashing and auth library (security workstream owns this; not decided tonight).
- Exact enum value sets, and enum type vs lookup table for each.
- Do we need a separate `Match` / `Fixture` entity, or is `PerformanceEntry` with
  `opponent_org_id` enough for now? Answered for one-on-one sports by decision 0004: a match
  is two mirrored `PerformanceEntry` rows that name each other in `opponent_player_id`. Still
  open for team sports.
- **Flags, three questions the table does not answer.** Does the flagged player or their
  coach get told? Being flagged for fraud without ever knowing is hard to defend, and telling
  people immediately makes the flag easier to game; this needs a policy, not a default. Who
  may review a flag against a player at their own organization, which is a conflict of
  interest the role model does not currently prevent (today nobody below federation can reach
  the board, so it cannot arise yet). Whether a merge is reversible is answered by decision
  0006: it is, from the audit row that lists what it moved.
- Embedding storage for player similarity: a `pgvector` column on Player, or a separate
  table. TODO once the ML workstream picks an embedding model.
