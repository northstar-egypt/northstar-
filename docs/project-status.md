# Project status and handoff

Last updated: 2027-01-01, with `main` at PR #218. This is the "where we are, what to do next"
page for anyone joining or picking up the work, written for a teammate who has not seen the
repo yet. The live task board is the NorthStar Delivery project (link in `CLAUDE.md`). Model
results are in `ml/README.md` and video results in `ml/vision/README.md`; this page does not
repeat them, because those files are the ones kept current.

## Where the project is, in one paragraph

The product is built end to end. A coach logs a player, a scout finds them and works the case
through four steps (Find, Watch, Check, Decide), the models raise flags, and the federation
reviews them, through the real API behind a real sign-in. The youth tier is synthetic by design.
Around it, the club pages can run on the real Egyptian league's public results, and a coach can
upload a match video and get speeds, distances and team shape from it. What is missing is a
source of player statistics for the Egyptian league, and a real match filmed with one ordinary
wide camera.

## What is built

**Platform and security**

- Docker Compose stack: Postgres 16, the FastAPI API, the Next.js 15 web app, a one-shot seed
  container, and Ollama behind the `llm` profile (with a GPU override file).
- Our own JWT sign-in in an HttpOnly cookie, a limit on failed sign-ins per email, role-based
  access control with a test for every route and role, audit logging, and consent signed at
  sign-up with withdrawal. Design and known gaps: `docs/threat-model.md`. Before putting it on a
  server: `docs/deployment-checklist.md`.
- Shared core plus sport modules: football and table tennis metrics are JSON validated by the
  modules in `packages/shared/sports`, enforced by the generator, the API and the detectors.

**Data**

- Synthetic generator with planted ground truth, football skill, and a synthetic Egyptian league
  for the professional screens (`data/pipelines/synthetic`).
- The real Egyptian league from public pages: results, tables, fixtures, squads and top scorers
  (`data/pipelines/egypt`, decisions 0018 and 0021).
- FootyStats client and loader (`data/pipelines/footystats`, decision 0009), developed on the
  seasons the public test key unlocks.
- StatsBomb open data loader, for testing and for training our own expected-goals model (decision
  0008).
- Spreadsheet imports for players and for table tennis results, and players abroad submitted with
  a source and verified by the federation (decision 0011).

**Intelligence**

- Overlooked talent: academy players who stand out on football, not size (decision 0015).
- Fraud, duplicate and late-bloomer detectors, and an identity engine that matches one person
  across spellings and sources (decision 0010).
- Height forecasts with an 80% band, a table tennis rating adjusted for the opponent, talent
  estimates with a range, age curves, similar players, and the next-match chances.
- Decision support: who to measure next, and where scouts should travel.
- Professional tier: breakouts, finishing against expected goals, team gap analysis, match
  insights and a scouting report.
- Ask: questions in plain words, in English or Arabic, answered from our own queries. With the
  language model off, fixed rules read the question.

**Match video** (`ml/vision`, decisions 0013, 0014, 0017, 0019, 0020)

- Finds and follows the players, splits the teams, and gives distance, speed and team shape in
  metres.
- Coaches upload a match, say who a tracked player is, mark any moment to read what happened, save
  it, and replay it in 3D.
- The ball is the weak part, so only the passes we are fairly sure of are shown.

**Application**

- A home per role, the scout's four steps with one shared case per player and organisation
  (decision 0016), player profile, search, compare, explore, team gaps and the integrity board.
- The federation's Egypt simulator: the graded scouting plans, with a slider for the days.
- Club home, next opponent, and a club's own clips of an opponent (decision 0022).
- Public pages: the landing page, the scouting map, and two stories.
- `docs/demo.md` is the graded demo as a ten-minute script.
  `python tests/e2e/demo_check.py` checks the stack is ready for it, and
  `python docker/demo_snapshot.py restore` puts a saved database back in seconds.

## Where each data source stands

| Source in the scope | Today | What it would take |
| --- | --- | --- |
| Youth academies | Synthetic, plus coach entry and spreadsheet import in the app | Nothing to build. Real academy data is not obtainable, so the youth tier stays synthetic by design |
| Egyptian Premier League: results, tables, fixtures, squads | Real, from public pages. Each machine fetches its own copy, and it is as old as the last fetch. The source publishes fixtures two rounds ahead | Fetch again after each round |
| Egyptian Premier League: player statistics | A synthetic league. No free source publishes them. The FootyStats client is ready | The FootyStats subscription, after checking what it holds: the test key gives minutes, goals, assists and cards, with no player expected goals, passes or tackles |
| Diaspora | Synthetic players abroad, plus submissions the federation verifies (`/submissions`) | Nothing for the route itself. Transfermarkt's terms forbid scraping, so submissions are the route |
| Match video | Coach upload, tested on open footage from Japan (SoccerTrack) | One real match from one ordinary wide camera |
| Table tennis results | Spreadsheet import | ITTF and WTT block automated access (`docs/results-import.md`), so import stays the route |

No real player data is in this repository, and none ever will be (`CLAUDE.md`).

## What to do next

Take a card from **This Week** on the board; each one says what it is and when it is done. The
pieces that matter most for the grade:

1. **Usability study.** Five to eight people do set tasks in the app, scored the same way before
   and after the screen changes. It has not been run yet.
2. **Thesis figures.** One per graded result, drawn by a script, so they cannot drift from the
   numbers.
3. **National-scale test.** Search, profile and re-scoring times at 10,000 and 100,000 players.
4. **Audit gaps.** Close the ones listed in `docs/threat-model.md`, then rehearse the incident
   response.

Already in progress: detectors, forecasts and search reading what the match video measures
(decision 0014, point 4), and Ask answering questions about teams and matches.

## Known gaps

Missing features that a reviewer might take for bugs are listed in the README under "What is
not built". Security gaps are in `docs/threat-model.md`, and model limits under "Known limits" in
`ml/README.md`.

## How to run it

See the README, "Run it locally". In short:

```bash
cp .env.example .env
docker compose -f docker/docker-compose.yml up --build
```

Wait for `[seed] done. the stack has data.`, then open http://localhost:3000. Every synthetic
account's password is `northstar-demo`.

## Who owns what

Four teams in the `northstar-egypt` org, one per workstream, all with write access to the
repo. Team membership is what gives you push access, so joining a team is the first step for
a new contributor.

| Team | Area of responsibility |
| --- | --- |
| `@northstar-egypt/data` | `data/`, `apps/api/`, the models and migrations, docs, docker |
| `@northstar-egypt/ml` | `ml/`, and `packages/shared` alongside the others |
| `@northstar-egypt/security` | the threat model, and the models and migrations alongside data |
| `@northstar-egypt/app` | `apps/web/` |

These are areas of responsibility, not merge rights. Review approval is separate: see below.

## How a change gets into main

`main` is protected. Nobody pushes to it directly.

1. Branch off `main`, do the work, push the branch.
2. Open a pull request. Say what changed, why, and how you verified it.
3. The CI checks `api`, `generator`, `ml` and `web` must pass; they are required. `lint` and the
   security scan run too and should be green.
4. Get an approving review from **@BModz**, the code owner of every path
   (`.github/CODEOWNERS`). Approvals are dismissed when new commits are pushed.
5. Resolve every review conversation, then squash merge. The branch is deleted automatically.

Request a workstream team by hand when you want their eyes on something, for example
`@northstar-egypt/security` on anything touching `User`, `Consent`, `AuditLog` or auth.

## Working agreement

- One branch per task, named `feat/...`, `fix/...`, `chore/...` or `docs/...`.
- Conventional Commits: `feat(api): ...`, `docs: ...`, `chore: ...`.
- If you touch the generator, `ml/detectors` or `ml/evaluation`, re-run the evaluations and
  put the before and after in the pull request (`CLAUDE.md`, "The quality bar").
- Move your task on the NorthStar Delivery board when you start it and when you finish it.
