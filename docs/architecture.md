# NorthStar architecture

A high-level map of how the pieces fit together. Read this after the README and before you
start building. For the data contract, see [schema.md](schema.md).

## The one idea to hold onto

**Shared core, pluggable sport modules.** Everything common across sports (player identity,
biometrics, time-series, organizations, users) is normal relational data. Everything
sport-specific (a football shot map, a table tennis rally distribution) is a JSON payload
validated by a per-sport schema. Football is the deep implementation. Table tennis exists to
prove the core generalizes. If adding table tennis had required schema migrations, the
design would have failed. It does not, so it works.

## System overview

```mermaid
flowchart TB
    subgraph Sources
        FS[FootyStats API<br/>pro football]
        TM[Public European data<br/>diaspora]
        ITTF[ITTF / WTT results<br/>table tennis]
        COACH[Coach logging<br/>youth]
        SELF[Self-submission<br/>players abroad]
    end

    subgraph Pipelines[data/pipelines]
        INGEST[Ingestion adapters]
        VALIDATE[Validation and cleaning<br/>per-sport schema check]
        SYNTH[Synthetic generator<br/>planted ground truth]
    end

    DB[(PostgreSQL<br/>shared core + JSONB metrics)]

    subgraph ML[ml]
        FORECAST[Forecasting<br/>age curves]
        DETECT[Detectors<br/>late-bloomer, fraud, duplicate]
        SIM[Similarity<br/>embeddings]
    end

    OLLAMA[Ollama LLM<br/>grounded NL assistant]

    API[FastAPI backend<br/>apps/api]
    WEB[Next.js frontend<br/>apps/web]

    FS --> INGEST
    TM --> INGEST
    ITTF --> INGEST
    COACH --> API
    SELF --> API

    INGEST --> VALIDATE
    VALIDATE --> DB
    SYNTH --> DB

    DB --> ML
    ML --> DB
    DB --> API
    ML --> API
    API --> OLLAMA
    OLLAMA --> API
    API --> WEB
```

## Components

### Data sources
Five inputs feed the platform. Three are outside sources (FootyStats API for pro football,
public European data for diaspora, ITTF/WTT results for table tennis) and two are push-based
(coach logging and player self-submission through the app). The synthetic generator is a
sixth source that seeds realistic data with planted ground-truth cases so the ML and
detection work has something to measure against.

Where these stand today: coach logging and the generator are built. Self-submission exists only
in the synthetic data (rows marked `self_submitted`, which the fraud rules check); there is no
screen yet for a player to submit their own results. Table
tennis results come in through a spreadsheet import, because ITTF and WTT block automated
access (`docs/results-import.md`). Pro player statistics come from a synthetic league until the
FootyStats subscription is taken (the client is built), and the real Egyptian league's results,
tables and squads load from public pages. Players abroad are submitted and then verified by the
federation. Coaches' match video is an input too (`ml/vision`).
`docs/project-status.md` keeps this current.

### Ingestion pipelines (`data/pipelines`)
Each source has an adapter that normalizes its data into the shared core shape. Everything
then passes through one **validation and cleaning** layer that checks core fields and
validates sport-specific `metrics` against the sport module in `packages/shared/sports`.
Only validated data reaches the database, with the outcome recorded on each row.

### Sport modules (`packages/shared/sports`)
A sport is one JSON file: the name of a player's role and its values, whether the football
tier model applies, and for each kind of performance record its metrics, labels, units, the
rules that make a record impossible, and the summary statistics worth showing. Ingest
validation, the add-player screen, the player profile and the fraud detector's arithmetic
rule all read it. Adding a sport is adding a file; `apps/api/tests/test_sports.py` adds one
for squash and uses it end to end without a code change. See `packages/shared/README.md`.

### Database (PostgreSQL)
The single source of truth. Shared core in relational tables, sport-specific performance in
`JSONB`. See [schema.md](schema.md). SQLAlchemy 2.0 models live in the API; Alembic owns
migrations.

### ML layer (`ml`)
Reads from the database, writes results (forecasts, flags, similarity, embeddings) back to
it. Forecasting with uncertainty, per-position age curves, late-bloomer detection via
maturity offset, xG-vs-actual sustainability flags, similarity via sentence-transformer
embeddings, and anomaly detection that crosses over with the security workstream. Every
model ships with an evaluation harness measuring against the targets in the README.

### LLM assistant (Ollama)
A locally hosted model (`qwen2.5:7b` by default) phrases what the database and ML layer
already know. It never decides what is true. Its first use is the summary on the player
profile: the API builds a fact sheet from the profile the caller may already see, the model
writes two to four sentences from it, and the API withholds the reply if it contains any
number, or names any flag, that the fact sheet does not. Heavy to run, so it is optional in
local dev; without it the profile shows no summary and says why.

Its second use is the Ask screen (`apps/api/app/services/assistant.py`). There a smaller model
(`qwen2.5:3b`) only reads the question into a fixed form: best in a group, one player, players
like one player, or a comparison, with the sport, position, ages, statistic and names it
mentions. Ages, this season's breakouts and the overlooked talent are recognised by fixed rules,
which were more reliable than teaching them to a small model. The API then answers that form with the same
services the other screens use, as the person asking, and draws the result as cards and bars
with questions to ask next. No word or number of the answer is written by the model. How often
it reads a question right is measured in `ml/README.md`, "Assistant".

### API (`apps/api`, FastAPI)
The one gateway to the data. Serves the frontend, receives coach logging and self-submission,
enforces access control, writes the audit log, and orchestrates calls into the ML layer and
the LLM. All read and write policy lives here, not in the frontend.

### Web app (`apps/web`, Next.js)
Responsive, mobile-first for coach logging. Role-based screens: login, coach dashboard,
add/edit player, the player profile page (the crown jewel: growth curves, trend charts,
forecast with uncertainty band, percentile bars, flags, AI summary), the scout's shared case on a player, scout search with
semantic query plus filters, comparison view, federation oversight, and an integrity board.

## Request flow: coach logs a measurement

```mermaid
sequenceDiagram
    participant Coach as Coach (web)
    participant Web as Next.js
    participant API as FastAPI
    participant DB as Postgres
    Coach->>Web: enter height/weight for a youth player
    Web->>API: POST measurement (auth token)
    API->>API: check role + org scope, validate payload
    API->>DB: insert Measurement
    API->>DB: append AuditLog
    API-->>Web: 201 Created
    Web-->>Coach: updated growth curve
```

## How the workstreams map to the code

| Workstream        | Primary directories                                  |
| ----------------- | ---------------------------------------------------- |
| Data engineering  | `data/pipelines`, `data/migrations`, `apps/api` models |
| Intelligence / ML | `ml`, plus read/write against the API and DB         |
| Security          | `apps/api` (auth, RBAC, audit), `docs/threat-model.md` |
| Application       | `apps/web`, `apps/api` endpoints, `packages/shared`  |

## Deployment (local dev today)

`docker-compose` brings up Postgres, the API, the web app, and an optional Ollama service.
See the README for commands. GitHub Actions runs the tests, the type-check, the build and the
linters on every pull request (`.github/workflows/ci.yml`, described in the README).
Production deployment is out of scope: this is a graduation project and is not deployed.

## Decisions

Significant choices are recorded in [decisions/](decisions/) as short numbered notes. The
first one captures the shared-core principle.
