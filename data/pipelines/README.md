# Ingestion pipelines

Owner: data-engineering workstream. Scripts that pull data from each source, normalize it
into the shared core shape, validate it, and load it into PostgreSQL.

Every source has an adapter. All adapters feed one validation and cleaning layer before the
database, so the DB only ever holds validated data. Sport-specific `metrics` are validated
against the sport modules in `packages/shared/sports`, through `app.sports.validate`. The
synthetic generator already does: every row it writes must pass, and the only rows in a
dataset that fail are the planted fraud rows.

## Pipelines

Built:

- `synthetic/` Generates realistic synthetic data with **planted ground-truth cases**
  (late bloomers, fraud attempts, duplicates, table tennis result tampering) so detectors and
  forecasts have a labelled set to be measured against. It also generates the pro tier's
  synthetic Egyptian league in FootyStats' shape. See `synthetic/README.md`.
- `geo/` Builds the governorate map of Egypt the federation home draws.
- `statsbomb/` Loads StatsBomb's open event data (real professional matches, research and
  education licence) into the professional tier's own records: player and team seasons, every
  shot with its expected goals, every key pass, and a touch map per season for the heat map. Decision 0008. The data is real, so it is downloaded to a
  folder **outside the repository** and never committed:

  ```bash
  python -m data.pipelines.statsbomb.load --data-dir <folder with StatsBomb's data/> \
      --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar
  ```

  The folder is a copy of StatsBomb's open-data `data/` directory for the competitions wanted
  (`competitions.json`, `matches/`, `events/`, `lineups/`). Running it again replaces the
  StatsBomb rows and keeps the same player and team ids.

- `egypt/` The real Egyptian league from free public pages: results, tables, squads and top scorers,
  no other player statistics (`docs/decisions/0018-club-home-on-the-real-league.md`). `fetch.py`
  downloads and cross-checks, `load.py` writes to the database. Real people: keep the folder outside
  the repository. Credit: Wikipedia (CC BY-SA 4.0), Wikidata (CC0), TheSportsDB.
  ```bash
  python -m data.pipelines.egypt.fetch --out-dir D:/northstar-data/egypt --contact you@example.org
  python -m data.pipelines.egypt.load --out-dir D:/northstar-data/egypt \
      --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar
  ```
- `footystats/` The professional tier's real source. `fetch.py` downloads every season the
  API key unlocks into a local cache **outside the repository** (the data is about real
  people); `load.py` loads the cache into basic player seasons and team seasons (decision
  0009). Until the Egyptian league subscription, the team develops on the seasons the public
  test key unlocks (Premier League 2018/19 to 2024/25), which come in the same format.
  See `footystats/README.md` for what the data holds and what it does not.

  ```bash
  python -m data.pipelines.footystats.fetch --cache-dir D:/northstar-data/footystats
  python -m data.pipelines.footystats.load --cache-dir D:/northstar-data/footystats \
      --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar
  ```

Built in the API instead of here, because they run from a screen in the app:

- Players from a spreadsheet: `apps/api/app/services/imports.py` (`POST /players/import`).
- Table tennis results from a spreadsheet, in place of a scraper: see `docs/results-import.md`
  for why there is no ITTF/WTT scraper.

Not built yet:

- Diaspora: the source is not decided (`docs/project-status.md`).

## Conventions

- Normalize to the shared core (see `docs/schema.md`) before writing.
- Never write unvalidated data. Record source and validation outcome on every row.
- Keep credentials in the environment, never in code. See `.env.example`.
- Heavy Python deps (pandas, Faker, and Playwright for the browser tests) live in `requirements.txt` here, kept
  separate from the API image so the API stays lean.
