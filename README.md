# NorthStar

A national talent database and intelligence platform for Egyptian sports, starting with
football and table tennis.

Egypt has around 120 million people and real athletic talent, but no centralized data
infrastructure for it. Youth academies keep scattered records, professional player data is
owned by foreign providers, and dual-national players eligible for Egypt are not tracked at
all. Talent gets discovered by chance, not by system. NorthStar is the infrastructure that
fixes that.

This is a computer science graduation project built by a team of nine.

## What it does

NorthStar ingests player data from several sources, tracks each player over time, runs
analytics and machine learning on that history, and presents it through a role-based web
app for coaches, scouts, federations, and players.

- **Track talent over time.** Growth curves, trend charts, and forecasts with uncertainty
  bands, not just a single snapshot.
- **Find hidden talent.** A list of academy players who stand out on football, not size,
  late-bloomer research, maturity-aware comparison, and semantic
  search so a scout can describe what they want in plain language.
- **Keep the data honest.** Fraud and duplicate detection on self-submitted data, audit
  logging, and privacy safeguards for minors.
- **Generalize across sports.** A shared core with pluggable sport modules, proven by
  running both football and table tennis on the same engine.

## Scope

### Football (deep implementation), three tiers
- **Pro**: Egyptian Premier League players via the licensed FootyStats API. Trend analysis,
  sustainability (xG vs actual), similarity, breakout flags, team gap analysis.
- **Youth**: academy players logged by coaches, seeded with realistic synthetic data.
  Growth-curve tracking, maturity-aware comparison, late-bloomer detection.
- **Diaspora**: Egypt-eligible players in foreign leagues, from public European data.

### Table tennis (generalization proof)
- ITTF/WTT results plus self-submitted profiles for players seeking clubs abroad.
  Same engine, sport-specific fields.

### Where each source stands today

The scope above is the target. Player records are synthetic today. The club pages can also run on
the real Egyptian league's public results:

| Source | Today |
| --- | --- |
| Youth | Synthetic, plus coach entry and spreadsheet import in the app. Stays synthetic by design: real academy data is not obtainable |
| Pro | Player statistics come from a synthetic Egyptian league. The FootyStats client is built and waits on the subscription (decision 0009). Results, tables, fixtures and squads can be loaded from the real league's public pages (`data/pipelines/egypt`, decision 0018) |
| Match video | Coaches upload a match filmed with one wide camera; speeds, distances and team shape are measured from it (`ml/vision`) |
| Diaspora | Synthetic players at clubs abroad, plus submissions the federation verifies (`/submissions`, decision 0011) |
| Table tennis | Spreadsheet import. ITTF and WTT block automated access, so there is no scraper (`docs/results-import.md`) |

`docs/project-status.md` has the detail and the order of what comes next.

## Architecture in one paragraph

A **shared core** holds everything common across sports: player identity, biometrics,
time-series measurements, and organizational structure, all in normal relational tables.
**Sport-specific performance metrics** live in a flexible JSON field validated by a
per-sport schema. Adding a new sport is a config change, not a database rewrite. A Python
FastAPI backend serves a Next.js frontend, both backed by PostgreSQL, with ingestion
pipelines feeding the database and an ML layer plus a local Ollama LLM producing the
intelligence. See [docs/architecture.md](docs/architecture.md) for the full picture and
[docs/schema.md](docs/schema.md) for the data contract.

## Repo layout

```
apps/
  web/          Next.js 15 frontend (TypeScript, App Router, Tailwind, hand-written SVG charts)
  api/          FastAPI backend (SQLAlchemy 2.0 + Alembic), including the spreadsheet imports
packages/
  shared/       Shared types (TS + Python) and the sport modules (sports/*.json)
data/
  pipelines/    The synthetic generator, and the loaders: Egyptian league, FootyStats, StatsBomb, match video
  migrations/   Migration notes (Alembic migrations live under apps/api)
ml/             Detectors, forecasts, ratings, the pro tier, match video, the scoring harnesses, the flag writer
tests/e2e/      Browser tests that run the demo flow end to end, in Firefox
docs/           architecture, schema, threat model, decisions log
docker/         docker-compose, Dockerfiles, and the seed container
```

## Run it locally

You need **Docker** and **Docker Compose**. That is the only hard requirement. Node 22 and
Python 3.11 are needed only if you want to run a piece outside Docker.

```bash
git clone <this-repo>
cd NorthStar
cp .env.example .env
docker compose -f docker/docker-compose.yml up --build
```

The first boot takes a few minutes. It brings up Postgres, the API and the web app, and runs
a one-shot `seed` container that migrates the database, loads the synthetic dataset, and runs
the detectors so the integrity board has cases in it. Wait for this line before opening the
browser:

```
northstar-seed  | [seed] done. the stack has data.
```

Then open **http://localhost:3000** and sign in. Every synthetic account's password is
`northstar-demo`, and the login screen offers one demo account per role; each button signs in
for real through `POST /auth/login`, which sets an HttpOnly session cookie.

| Sign in as | Lands on | Worth looking at |
| ---------- | -------- | ---------------- |
| Coach      | Dashboard | the squad scoped to that coach's academy, with growth sparklines and how long since each player was measured |
| Coach      | a player  | how they play first, then tabs for similar players, body and tests (growth curve, percentiles) and the record (consent, provenance) |
| Scout      | Home      | the four steps with how many players wait at each. Save an overlooked player to start the case their organisation shares: match reports, open questions, and a decision with its reason (decision 0016) |
| Scout      | Search    | try `under 16 striker`. The chips show how the query was read. Minors are visible because their guardians signed consent at sign-up |
| Scout      | Explore, Finishing | how often shots become goals, by where in the goal, technique, one-on-ones and the keeper's distance; table tennis points by stroke. From coaches' tags (decision 0007); on seeded data the screen says the rates come from the generator |
| Federation | Oversight | national coverage, staleness, flag counts |
| Federation | Integrity | the review queue. Open a duplicate case: the field-by-field diff is the decision |

**Giving the demo:** `docs/demo.md` is the graded flow as a ten-minute script on one player,
and `python tests/e2e/demo_check.py` checks the stack is ready for it and warms the models.

The amber dropdown in the top right switches role. It is not a display toggle: it changes
which account the API answers as, so the data changes with it.

| Service   | URL                              | Notes                                   |
| --------- | -------------------------------- | --------------------------------------- |
| Web       | http://localhost:3000            | the application                         |
| API docs  | http://localhost:8000/docs       | every endpoint, interactive             |
| API       | http://localhost:8000/health     | liveness                                |
| API (db)  | http://localhost:8000/health/db  | confirms the database connection        |
| Postgres  | localhost:5432                   | user/pass/db from `.env`                |
| Ollama    | http://localhost:11434           | optional, enable with the `llm` profile |

Ollama writes the short summary at the top of the player profile, and reads the questions
typed into the assistant (the Ask screen). It is heavy, so it is behind a compose profile and
off by default. Start it and pull the two models once (about 4.7 GB and 1.9 GB):

```bash
docker compose -f docker/docker-compose.yml --profile llm up -d
docker exec northstar-ollama ollama pull qwen2.5:7b
docker exec northstar-ollama ollama pull qwen2.5:3b
```

Without it the profile works as before and says, in small print, that the model is not
running, and the Ask screen reads questions with fixed rules instead
(`apps/api/app/services/rule_reader.py`; fewer phrasings, measured in `ml/README.md`). Set
`ASSISTANT_READER=rules` to use the rules even when the model is running, on a machine where it
is too slow. On a laptop CPU a summary takes one to two minutes the first time a profile is
opened, then it is cached.

With an NVIDIA card that Docker can reach, add `-f docker/docker-compose.gpu.yml` to the
command above. It gives the GPU to the Ask screen's small model and keeps the summary's 7B
model on the CPU, so both stay loaded. On a 4 GB GTX 1650 Ti the two do not fit on the card
together, and when Ollama swapped them, the Ask screen failed for about a minute after a
profile was opened. Split this way, Ask answered in 2 to 3 seconds while summaries were being
written. The cost is the summary: about 80 seconds on the CPU for a real profile (75 to 84
measured), against a 49-second median with the model split across GPU and CPU. It is its own
request and cached, so the profile does not wait for it. When the API starts it loads both
models, the Ask model first so it reaches the GPU first.

The 7B on the CPU needs about 5 GB of the Docker VM's memory. Docker Desktop on Windows gives
its VM half of the machine's memory by default, about 8 GB on a 16 GB laptop, which leaves
little room for the database and the apps. If summaries stop appearing or Ollama unloads a
model, give the VM more in `%UserProfile%\.wslconfig` (`[wsl2]` then `memory=12GB`) and restart
Docker Desktop.

The summary is checked before it is shown: every number in it must come from a fact sheet
built from what the page already displays, and a set of mistakes the model was caught making
is refused, or the summary is withheld. See `apps/api/app/services/summary.py`.

### About the data

**Everything you see on a fresh start is synthetic.** It is generated from a committed seed, so the same
dataset appears on every machine and two people comparing model scores are comparing the same
thing. No real player data is in this repository, and none ever will be: see the data hygiene
rules in [CLAUDE.md](CLAUDE.md).

Re-running `up` will not overwrite a database that already has players in it, so restarting
the stack does not throw away decisions made on the integrity board. To start over from
scratch, delete the database volume only:

```bash
docker compose -f docker/docker-compose.yml down
docker volume rm docker_pgdata
```

Not `down -v`: that also deletes `docker_ollama-data`, the downloaded language models (several
GB to download again). A freshly loaded database is dated up to the day before it is loaded, so its
readings are recent; it then ages like real records would.

### What is not built

Every screen reads from and writes to the real API, behind a real sign-in. What is still
missing on them (these notes used to sit on the screens themselves, and were moved here so the
screens show the product):

- **Self-submission by players.** The fraud rules already check self-submitted rows, but those
  rows exist only in the synthetic data. There is no screen yet for a player to add their own
  match results. (A player abroad can submit their club and league seasons for the federation
  to verify, at `/submissions`, decision 0011.)
- **Editing an existing player.** The add-player form, loaded with the player's values, once
  the API serves one.
- **Offline saving on the add-player form.** Drawn in the wireframe. It needs a service
  worker, a local queue and a way to settle conflicts, so it is a decision, not a detail.
- **Maturity.** No maturity estimate is computed, because the method is not settled: the
  standard ones need sitting height or parents' heights, which are not recorded. The profile
  leaves the maturity card out, and Compare's "by maturity" falls back to age.
- **A national data export on Oversight.** An export of minors' data is the highest risk
  action in the product, so it is left out on purpose rather than built without a policy.
- **Compare on a phone.** Desktop only by design: columns of numbers side by side do not
  survive a phone screen. Its metric directions (is higher better?) come with the response
  and should come from the metric definitions in `packages/shared`.
- **Password reset.** See "Known gaps" in `docs/threat-model.md`.

### Running pieces outside Docker

```bash
# the detector evaluation: precision, recall and F1 against the planted ground truth
pip install -r data/pipelines/requirements.txt -r ml/requirements.txt
python -m data.pipelines.synthetic.generate
python -m ml.run_eval

# the API test suite, including the access-control tests (needs the db container up)
pip install -r apps/api/requirements.txt -r apps/api/requirements-dev.txt
pytest apps/api/tests

# the end-to-end browser tests, in Firefox
python -m playwright install firefox
pytest tests/e2e
```

On Windows, set `PYTHONIOENCODING=utf-8` first: the generated player names are Arabic.

### Continuous integration

Every pull request, and every push to `main`, runs `.github/workflows/ci.yml`. It can also be
started by hand from the Actions tab. There are five checks, so a red one says which part broke.
`api`, `generator`, `ml` and `web` are required before a pull request can merge into `main`:

| Check | What it runs |
|---|---|
| `api` | A Postgres 16 service, `alembic upgrade head`, then the API test suite (access control included). The job also fails if any test skipped because no database was reachable, or if fewer than 100 tests ran: the suite skips rather than fails without a database, and a green check that tested nothing is worse than no check. |
| `generator` | `pytest data/pipelines/synthetic/tests` |
| `ml` | `pytest ml/tests`: detectors, forecasts, metrics and the fairness audit |
| `web` | `npm ci` at the root, then `npx tsc --noEmit` and `npm run build` in `apps/web` |
| `lint` | `ruff check .` from the root (rules in `ruff.toml`), then `npm run lint -- --max-warnings 0` in `apps/web` (ESLint with Next.js's rules, `eslint.config.mjs`). Bugs, not style: unused imports and variables, undefined names, likely-bug patterns, React hook dependencies. No formatter is enforced. |

Each Python job writes a small table to the run's summary page: tests passed, failed and
skipped, and why each skipped test skipped. `.github/scripts/pytest_report.py` builds it from
pytest's JUnit report and is what turns a database skip into a failure.

A second workflow, `.github/workflows/security.yml`, scans for known vulnerabilities on every pull
request, on every merge to `main` and every Monday. It runs pip-audit on the Python requirements,
npm audit on the web app, and Trivy on each Docker image. A finding fails it unless it is fixed
or accepted in `.github/security/` with its reason in `docs/threat-model.md` ("Dependency and
image scanning"). It is kept apart from `ci.yml` because a new advisory can turn it red on a pull
request that changed nothing it scans.

What CI does **not** check yet:

- **The Firefox end-to-end tests** (`tests/e2e`). They need the whole stack running; that is a
  separate task. Run them locally before a change to a screen.
- **The published ML numbers.** CI runs the tests in `ml/tests`, not `python -m ml.run_eval`
  or `python -m ml.run_forecast_eval`, so it would not notice a change that moves a number in
  `ml/README.md` while the tests still pass. If you touch the generator, `ml/detectors` or
  `ml/evaluation`, re-run both and put the before and after in your PR.

If a test passes on your machine and fails in CI, do not change the test to make it pass. Say
what happened in the pull request so it can be looked at.

CI uses no secrets. The FootyStats key must never be added to it.

## The four workstreams

NorthStar is built across four tracks. Pick the one that matches your role.

1. **Data engineering.** Unified Postgres schema, ingestion pipelines (FootyStats API,
   table tennis results import, coach logging, self-submission, bulk import), a validation
   and cleaning layer, and a synthetic data generator with planted ground-truth cases
   (late bloomers, fraud attempts, duplicates).
2. **Intelligence / ML.** Height forecasting with uncertainty bands, xG-vs-actual
   sustainability flags, breakouts, team gap analysis, player similarity from statistical
   profiles, a table tennis opponent-adjusted rating, late-bloomer, fraud and duplicate
   detection, and an Ollama-hosted assistant for grounded natural-language queries.
3. **Security.** JWT/session auth, role-based access control (coach / scout / federation /
   player), audit logging, minors' privacy safeguards, upload validation, fraud detection on
   self-submitted data, and threat model documentation.
4. **Application.** Responsive Next.js web app, mobile-first for coach logging. Role-based
   login, coach dashboard, add/edit player, the player profile page (the crown jewel),
   scout search, comparison view, federation oversight, and an integrity board.

## How to contribute

1. Read [CLAUDE.md](CLAUDE.md) and [docs/architecture.md](docs/architecture.md) so you share
   the team's mental model, especially the shared-core + sport-modules principle.
2. Branch off `main`. Use a short descriptive branch name, for example
   `data/synthetic-generator` or `web/player-profile`.
3. Write [Conventional Commits](https://www.conventionalcommits.org/): `feat(api): ...`,
   `fix(web): ...`, `docs: ...`, `chore: ...`.
4. Keep docs readable by someone new to the project. No em dashes in docs.
5. Never commit secrets. `.env.example` is the template; your real `.env` is gitignored.
6. Open a pull request into `main` and ask for a review from the relevant workstream.

## Status

The product works end to end on synthetic data: log a player, see the profile, find them in
search, see a flag surface, and review it as the federation. The Firefox end-to-end tests
drive that flow. Club pages on the real Egyptian league and match video from a coach's upload are
built too; player statistics for the real league wait on the FootyStats subscription.
`docs/project-status.md` has what is built, what is not, and the order of the work left.

Headline results, from `ml/README.md` (which has the method, the per-seed numbers, the
limits, and every earlier value where a number changed):

| What | Result |
| --- | --- |
| Overlooked talent: listed players who reach the professional game | **38%**, against 11% of all academy players (20 seeds) |
| Late-bloomer backtest: flagged at the moment a size-based cut would release them, among players measured 3+ times | late bloomers **41%**, other small players **22%** (5 seeds, 1000 players each) |
| Late-bloomer detector, F1 | **0.479** (20 seeds; 0.567 on the 5 main ones) |
| Fraud detector, F1 | **0.803** (20 seeds; 0.779 on the 5 main ones). Its hardest part, age misrepresentation, alone: **0.650** |
| Duplicate detector, F1 | **0.961** (20 seeds; 0.973 on the 5 main ones) |
| Height forecast, MAE under 18 | XGBoost **0.87 cm**, cohort velocity 0.94 cm, last-value baseline 3.14 cm |
| Table tennis point rating, rank correlation with hidden ability | girls **0.907**, boys **0.893** (Glicko-2: 0.817, 0.800) |
| Assistant, questions read correctly | **37 of 44** held out (41 of 44 on the development set it was built against) |

All of these except the assistant's are measured on synthetic data with planted ground truth. They say the methods
work on data generated the way we believe real data behaves, not that they work on real
players.

Measured on real matches:

| What | Result |
| --- | --- |
| Next match of the Egyptian league, right result | **50%** of 80 matches, against 35% for always picking the home side |
| "Plays most like", a player's other half season found in the closest five | **42.8%**, against 3.1% by chance (StatsBomb open data) |
| Match video, distance per player | typically **1.5% to 2.6%** off hand-drawn boxes (3 one-minute clips) |
| Match video, passes | weak: of the passes shown on held-out clips **63%** are real, and most real passes are missed |
