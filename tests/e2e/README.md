# End-to-end tests

The graded system target is a demo flow, not a screenshot: *log a player, see the profile,
search, find them, a flag surfaces, the federation reviews it.* This directory is that flow
written down so it can be re-run, rather than described in a slide and performed by hand.

It drives a real browser against a real API against a real PostgreSQL. Nothing here is mocked,
which is the point: `apps/api/tests` proves the API returns the right JSON and
`npm run build` proves the frontend compiles, and neither of them notices a screen that
fetches correctly and then renders nothing.

## Firefox

Playwright is pinned in `data/pipelines/requirements.txt`, and it drives Firefox natively. **These tests use Firefox because that is the browser the team
actually uses.** A pass in a browser nobody opens is worth less than a pass in the one
everybody does.

Playwright downloads its own Firefox into its cache. It does not touch the Firefox installed
on the machine and does not use its profile.

## Running them

Four things have to be up. From the repository root:

```bash
# 1. the database
docker compose -f docker/docker-compose.yml up -d db

# 2. the whole demo on an empty database, as the seed container loads it: the schema, the
#    academies, the flags, the tagged matches and the league the professional screens read
DATABASE_URL=postgresql+psycopg://northstar:northstar@localhost:5432/northstar PYTHONPATH=. python docker/seed.py

# 3. the API
cd apps/api && uvicorn app.main:app --port 8000

# 4. the web app, in another terminal
npm run build --workspace @northstar/web
npx next start apps/web -p 3000
```

Then:

```bash
python -m playwright install firefox     # once
pytest tests/e2e
```

`test_the_demo_flow_on_one_player` is the whole sentence on one player, in the order
`docs/demo.md` gives it: a coach registers a seeded boy a second time, a scout finds both
records, the detector run (`python -m ml.write_flags --from-database`, which the test starts
itself) raises a duplicate flag, and the federation confirms it with a reason, which merges
the two records (decision 0006). The test then undoes the merge from the kept record's
profile and checks both records are back. Before giving
the demo by hand, run `python tests/e2e/demo_check.py`.

`test_newer_screens.py` drives the screens added after the demo flow, as each role sees them:
match video, match insights, the "find the next <pro>" card on a professional's profile, the
public scouting map and next-pro story, and Ask in Arabic. Each one must load with no error in
the console, show what the API holds or say what is missing, and send a role that may not see
it back to its home. A fresh clone has no match video, so there the video test checks the
"no match video has been analysed yet" message. Only these tests assert on console errors; the
page fixture records them for every test.

The add-player tests really save. Each run adds two players to the coach's academy, named
`E2E Player ...` and `E2E Heavy ...` so they are easy to spot, and the demo flow test adds
one second entry of `مروان مصطفى فؤاد`, called `مروان فؤاد`. For a clean
dataset, run `docker/seed.py` on an empty database, as in step 2: the generator's `--truncate`
alone leaves the professional league out.

The measuring day test makes its own player, `E2E Due ...`, last measured 200 days ago, so it does
not depend on whom the measuring plan would pick on the day it runs. The API never deletes a
player, so the test removes him in the database: set `E2E_DATABASE_URL` when that is not
`localhost:5432/northstar`.

The suite skips, with a message saying what is missing, when the web app or the API is not
answering. A red suite should mean a broken application, not a forgotten terminal.

`--headed` is not a pytest flag here; set `E2E_HEADED=1` to watch it run, which is the
fastest way to understand a failure.

## What these tests are careful about

**Rendered text, not source text.** An early version of this suite asserted `"Squad size"`
and failed on a page that was working perfectly, because the stat labels are uppercased in
CSS and the browser reports `SQUAD SIZE`. Every text assertion here is case-insensitive for
that reason. The lesson generalises: assert on what the user sees, and remember that CSS
changes what that is.

**Real data, not any data.** Asserting that a table has rows would pass against a fixture. The
assertions check values that can only have come from the database, such as the organization
name on the caller's account and counts that match what the API reports.

**The consent model.** Consent is signed at sign-up, so a scout's search of the seeded data
is expected to hold minors and no withheld cards, and adding a player fills in the guardian's
consent before Continue unlocks. The other half of the rule, that a minor whose guardian
withdraws consent is withheld and never named, is tested against the API in `apps/api/tests`,
where a withdrawal can be set up directly.
