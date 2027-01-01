# CLAUDE.md

Context for AI coding sessions (and any human) working in this repo. Read this first.

## What NorthStar is

NorthStar is a national talent database and intelligence platform for Egyptian sports.
It is a computer science graduation project. The goal is centralized data infrastructure
for athletic talent in Egypt, starting with football and table tennis. Today talent gets
discovered by chance, not by system. NorthStar is the infrastructure that fixes that.

The platform ingests player data, tracks it over time, runs analytics and ML on it
(forecasting, similarity, late-bloomer and fraud detection), and exposes it through a
role-based web application for coaches, scouts, federations, and players.

## Scope (locked)

### Football module (deep implementation), three tiers
- **Pro tier**: Egyptian Premier League players. Data via the licensed FootyStats API.
  Analytics: trend analysis, sustainability (xG vs actual), player similarity, breakout flags.
- **Youth tier**: academy players, logged manually by coaches, seeded with realistic
  synthetic data. Analytics: growth-curve tracking, maturity-aware comparison,
  late-bloomer detection.
- **Diaspora tier**: Egypt-eligible players in foreign leagues, tracked from public
  European data (Transfermarkt-style sources).
- **Team gap analysis** (pro analytics branch, added 2026-09-29): where a club or the national
  team is weak, and which players (Egyptian league or Egypt-eligible abroad) are strong
  exactly there. Built on FootyStats team and player season stats. Design and open decisions:
  `docs/decisions/0003-team-gap-analysis.md`.

### Table tennis module (generalization proof)
- ITTF/WTT results data (scraped) plus self-submitted player profiles for players seeking
  club opportunities abroad. Same engine, sport-specific fields.

## The core architecture principle: shared core + pluggable sport modules

This is the single most important design idea in the project. Do not violate it.

- Player identity, biometrics, time-series measurements, and organizational structure are
  **common across all sports** and live in normal relational columns.
- Sport-specific performance metrics live in a **flexible JSON field** (`PerformanceEntry.metrics`)
  validated by a **per-sport module** that lives in `packages/shared/sports`.
- Adding a new sport should be a **config change** (a new validation schema + some metric
  definitions), not a database schema rewrite.

When you are tempted to add a football-specific or table-tennis-specific column to a core
table, stop. It almost certainly belongs in the JSON metrics field with a schema entry.

## Tech stack

- **Backend / data**: Python 3.11+, FastAPI, PostgreSQL, SQLAlchemy 2.0 + Alembic (migrations),
  pandas, NumPy, scikit-learn, statsmodels, XGBoost, a sentence-transformers model run with
  fastembed on ONNX Runtime (no PyTorch; see apps/api/app/concepts.py), Playwright (scraping),
  Faker (synthetic data), Ollama (local LLM).
- **Frontend**: Next.js 15 (App Router), TypeScript, Tailwind. UI primitives are our own
  (`apps/web/components/ui.tsx`) and charts are hand-written SVG (`components/charts.tsx`);
  there is no shadcn/ui or Recharts dependency. The one exception is three.js, for
  the match video's 3D replay (`apps/web/lib/pitch-scene.ts`), loaded only when that opens.
- **Infra**: Docker + docker-compose for local dev (Postgres + API + web + Ollama).
  GitHub Actions for CI later.
- Everything is free / self-hosted. The only paid service is the FootyStats API subscription.

## Repo layout

```
/apps
  /web          Next.js frontend (TypeScript, App Router, Tailwind)
  /api          Python FastAPI backend (SQLAlchemy + Alembic)
/packages
  /shared       Shared types (TS + Python, hand-written for now) and the sport modules
/data
  /pipelines    Ingestion scripts: footystats, ittf scraper, synthetic generator, bulk import
  /migrations   Postgres migration notes / SQL (Alembic migrations live under apps/api)
/ml             Model code and evaluation harnesses
/docs           architecture.md, schema.md, threat model, decisions log
/docker         docker-compose and Dockerfiles
```

## Workstreams (9-person team, four tracks)

1. **Data engineering**: unified Postgres schema, ingestion pipelines, validation and
   cleaning, synthetic data generator with planted ground-truth cases (late bloomers,
   fraud attempts, duplicates).
2. **Intelligence / ML**: forecasting (XGBoost or similar), per-position age curves,
   xG-vs-actual sustainability flags, similarity via embeddings, late-bloomer detection,
   anomaly detection, and an Ollama-hosted LLM assistant for grounded NL queries.
3. **Security**: JWT/session auth, role-based access control (coach / scout / federation /
   player), audit logging, minors' privacy safeguards, upload validation, fraud detection
   on self-submitted data, threat model docs.
4. **Application**: responsive Next.js web app, mobile-first for coach logging. Key screens:
   role-based login, coach dashboard, add/edit player, player profile (growth curves,
   forecasts with uncertainty, percentile bars, flags, AI summary), scout search,
   comparison view, federation oversight, integrity board.

## Evaluation targets (we are graded on these)

- **Detectors** (late-bloomer, fraud, duplicate): precision / recall / F1 against planted
  ground truth in synthetic data.
- **Trajectory forecasts**: walk-forward validation, MAE / RMSE against last-value and
  population-average baselines.
- **Access control**: every RBAC test must pass.
- **System**: end-to-end demo flow. Log a player, see profile, search, find them, flag
  surfaces, federation reviews.

## Conventions

- **Docs**: write for a teammate who has never seen the project. No em dashes anywhere in
  docs; use commas or periods.
- **Commits**: Conventional Commits style (`feat(api): ...`, `docs: ...`, `chore: ...`).
- **Don't overbuild**: this repo is a foundation. If in doubt, leave a `TODO` and move on.
  Prefer boring, standard choices so all nine teammates can contribute.
- **Ask before significant or irreversible choices** (a new core dependency, a schema
  change, an auth library). Two reasonable options means pause and ask.
- **Secrets**: never commit real credentials. `.env.example` is committed; real `.env` is
  gitignored. The FootyStats API key is the one that costs money if it leaks. This repo is
  public, so a leaked key is scraped by bots within minutes. Rotate immediately if it happens.
- **Minors**: much of the youth data is about children. Privacy safeguards and consent
  tracking are first-class, not afterthoughts. See `docs/schema.md` (Consent, AuditLog).
- **No real player data in this repo, ever. Synthetic only.** This is a hard rule, not a
  preference, and it is the single easiest way to cause real harm on this project. Real
  academy spreadsheets, federation exports, scraped result sets, and database dumps stay on
  your machine or in your local Postgres. They never become a commit, not even temporarily,
  not even "just as a test fixture", not even in a branch you plan to delete. The repo is
  public and git history is permanent: once it is pushed, it has been cloned, and you cannot
  take it back. Test fixtures must come from `data/pipelines/synthetic`. See `.gitignore`,
  which blocks the common data file types to make the mistake harder.

## How we work (read before starting any task)

### The quality bar

- **Never invent a number, a result, or a value on a screen.** If something is not known yet,
  the screen and the docs say so. The profile's height forecast is always drawn with its 80%
  band, and when there is too little history it draws nothing and says why; a percentile from
  too few players is left out. A change that makes a screen look
  better by making something up is a regression.
- **Report what you found, including null and unflattering results.** If a score went down,
  or an expected effect did not appear, that goes in the PR and the README, with the number.
- **Published numbers must not move silently.** The ML numbers in `ml/README.md` are what the
  project is graded on. If your change touches shared code (the generator, `ml/detectors`,
  `ml/evaluation`), re-run `python -m ml.run_eval` and `python -m ml.run_forecast_eval` and
  show they did not change, or explain why they did. Thresholds are tuned on seeds 101, 202
  and 303 and reported on others; never tune on a reported seed.
- **Every PR says how it was verified**: the commands you ran and what they printed.

### Running things

All commands run from the repository root unless stated.

```bash
# Python environment: make it OUTSIDE the repo (the repo must not contain a venv)
python -m venv ../northstar-venv
../northstar-venv/Scripts/pip install -r data/pipelines/requirements.txt \
    -r ml/requirements.txt -r apps/api/requirements-dev.txt     # bin/ instead of Scripts/ on Mac/Linux

# Postgres, then the schema (the API tests need both)
docker compose -f docker/docker-compose.yml up -d db
cd apps/api && alembic upgrade head && cd ../..

# Tests
cd apps/api && pytest -q && cd ../..            # API. SKIPS (does not fail) with no database
pytest -q data/pipelines/synthetic/tests        # generator
pytest -q ml/tests                              # detectors, forecasts, fairness audit
cd apps/web && npx tsc --noEmit && cd ../..     # web type-check
ruff check .                                    # Python lint (ruff.toml); CI runs it
cd apps/web && npm run lint && cd ../..         # web lint (ESLint, Next.js rules); CI runs it
# tests/e2e drives the real app in Firefox; it needs the full stack. See tests/e2e/README.md.

# The whole app with data
docker compose -f docker/docker-compose.yml up --build
```

- On Windows set `PYTHONIOENCODING=utf-8` first. Player names are Arabic and some output
  prints them.
- After pulling new code, start the stack with `--build`. Without it Docker keeps running
  an old image, and the app fails in ways that look like new bugs.
- The browser tests use **Firefox**, not Chrome.

### Git and pull requests

- Branch from `main`. Never commit to `main` directly. One topic per PR.
- Conventional Commits for titles (`feat(ml): ...`, `ci: ...`, `docs: ...`, `fix(api): ...`).
- The PR body says what changed, why, and how it was verified.
- `CODEOWNERS` routes every PR to @BModz for review.
- Update the project board (below) when you start and when you finish.

### Known traps (do not "fix" these by accident)

- `npm ls` exits non-zero and prints `invalid: "8.4.31" from node_modules/next`. That is the
  deliberate postcss security override in the root `package.json`, not a broken install.
- `data/pipelines/requirements.txt` pulls in the API's pins with `-r`. Do not copy the pins
  into it; duplicated pins caused a dependency conflict before.

### Decisions already made (do not reopen without asking)

- **Consent is signed at sign-up.** Joining the platform means a guardian signs one form for
  storage, analytics and scouting visibility, so every minor is visible to scouts. The
  consent check still runs because a guardian can withdraw. `POST /players` requires the form.
- **Authentication is built: our own JWT, in an HttpOnly cookie.** argon2id passwords, an
  8 hour signed session, SameSite=Lax plus an Origin check against forgery, and the account
  re-checked in the database on every request. Code in `apps/api/app/security.py`,
  `deps.py` and `routers/auth.py`; design and known gaps in `docs/threat-model.md`. Do not
  swap in an auth library or move the token into localStorage. Every synthetic account's
  password is `northstar-demo`.
- **Table tennis matters as much as football.** It is the proof that the engine is not
  football-only, so do not treat it as optional.

## Project tracking (keep this current)

Progress is tracked on the **NorthStar Delivery** GitHub Project board:
https://github.com/orgs/northstar-egypt/projects/1

This board is reviewed by the team and the TA, so it is the record of project progress.
Keep it in sync with reality as part of doing the work, not as an afterthought:

- When a task is finished, move it to `Done`.
- When you start something, move it to `In Progress`.
- When new work is identified, add it with a short body saying what it is and why it matters.
- Write titles and bodies so someone outside the day to day can understand them.

Statuses available: `Backlog`, `This Week`, `In Progress`, `In Review`, `Done`.

Requires the GitHub CLI authenticated with project scope (`gh auth login -s project`):

```bash
gh project item-list 1 --owner northstar-egypt
gh project item-create 1 --owner northstar-egypt --title "..." --body "..."
gh project item-edit --id <ITEM_ID> --project-id <PROJECT_ID> \
  --field-id <STATUS_FIELD_ID> --single-select-option-id <OPTION_ID>
```

## Running locally

```bash
cp .env.example .env
docker compose -f docker/docker-compose.yml up --build
```

- Web: http://localhost:3000
- API: http://localhost:8000 (health at `/health`, DB health at `/health/db`)
- Postgres: localhost:5432
- Ollama: http://localhost:11434 (placeholder, off by default profile)

See `README.md` for the full setup and `docs/architecture.md` for how the pieces fit.
