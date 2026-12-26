# ML and intelligence

Owner: intelligence/ML workstream. Model code and, just as importantly, the evaluation
harnesses that prove the models hit the graded targets. Reads from the database, writes
results (forecasts, flags, similarity, embeddings) back to it.

## Scope

- **Forecasting** of player trajectories with uncertainty bands. Per-position age curves.
  XGBoost as a challenger to the v1 model, see "Challenger models".
- **Table tennis rating**: a strength for each player from who they played and how many
  points they won, with a range. Graded against hidden ability, see "Table tennis rating".
- **Detectors**: late-bloomer, fraud, duplicate. Measured with precision / recall / F1
  against the **planted ground truth** in the synthetic dataset. Built, see below.
- **Pro tier**: finishing against expected goals, season trends, and a breakout detector
  scored against a synthetic league's answer key. Built, see "Pro tier".
- **Similarity**: player embeddings via sentence-transformers.
- **Anomaly detection**: crosses over with the security workstream (self-submission fraud).
- **LLM assistant**: grounded natural-language queries via a local Ollama model. It phrases
  what the data and models already know; it does not invent player data.

## Evaluation is a first-class deliverable

We are graded on measured performance, so every model ships with a harness:

- **Detectors**: precision / recall / F1 against planted ground truth. Done.
- **Forecasts**: walk-forward validation, MAE / RMSE against two baselines (last-value and
  population-average). A model that cannot beat those baselines is not done. Height done,
  see below.
- **Access control** and **system demo** targets live with their workstreams, not here.

## Results check: every published number, re-run

```bash
python -m ml.run_results_check                  # re-runs every evaluation below, about 20 minutes
python -m ml.run_results_check --list           # what is checked, and what is not
python -m ml.run_results_check --only detectors-20 --verbose   # one evaluation, every number
```

Published numbers must not move silently. `ml/run_results_check.py` re-runs each evaluation this
file publishes, with the command this file gives, reads the published number from this file and
today's number from the evaluation's output, and prints every one that differs; the exit code is
1 if any does. Today's value is rounded half up to the number of decimals written here before
comparing (0.285 matches 0.29). It covers **532 numbers from 29 evaluations**, the headline
numbers of every section that runs on synthetic data. It only knows where each number is: the
published values are read from this file, so a number edited here is checked as edited. Its
tests (`ml/tests/test_results_check.py`) check in seconds that every one of those places still
holds exactly one number, so moving or renaming a table without updating the check fails
`pytest ml/tests`. Adding a number is one line in the file.

Not checked, and why (`--list` prints the same): talent estimates, age curves, team strength,
team rating and match insights (need the FootyStats download), expected goals, danger and "plays most
like" (need StatsBomb's open data), identity on real data (needs a database export), the
assistant (needs the local model), the learned detectors (XGBoost builds different trees on
Linux, so their counts reproduce on Windows only), and the football skill checks on seed 101 (no
committed command prints them). `--list` then names every section of this file with the checks
that cover it or the reason it has none, and the tests fail if a new section is in neither. The
video numbers are in `ml/vision/README.md` and need the SoccerTrack clips. Tuning runs are not
checked: they choose settings and publish no graded number. Nor are numbers kept as history that
no command reproduces today (the counts measured before growth timing or before result
tampering, quoted beside the current ones).

**First run, 2026-11-21, on main at `2667429`: 234 of 244 as published, 10 differ.**

| number | section | published | today |
| --- | --- | --- | --- |
| age rule v2, false accusations, 20 datasets | Age misrepresentation, v2 | 49 | 48 |
| age rule v2, precision | Age misrepresentation, v2 | 0.657 | 0.662 |
| age rule v2, F1 | Age misrepresentation, v2 | 0.582 | 0.584 |
| isolation forest, false accusations | isolation forest ties v1 | 151 | 147 |
| isolation forest, precision | isolation forest ties v1 | 0.386 | 0.393 |
| isolation forest, F1 | isolation forest ties v1 | 0.446 | 0.450 |
| age rule v2, false positive rate, born July to September | Relative age audit | 1.5% | 1.4% |
| age rule v2, birth-quarter chi-square | Relative age audit | 3.83 | 3.57 |
| XGBoost, MAE under 18, mean of five datasets | Height forecast: XGBoost wins | 0.86 | 0.87 |
| similarity, football level, shots per 90 alone | Player similarity | 27% | 26% |

All ten were corrected in #125, each cause verified by rerunning the commits on either side:

- The first eight are one change: result tampering (#55) took one wrongly accused player out of
  the age population, so the v2 rule makes one false accusation fewer (48, not 49) and the
  isolation forest four fewer (147, not 151), with the same catches.
- XGBoost's 0.86 was the mean of the five per-seed values as printed (0.864); the evaluation
  averages the unrounded values and prints 0.87. Rounding, not the model.
- The similarity baseline printed 26% at the commit that published 27%: a transcription slip.

The first run also found two tables no committed command printed: the paired comparison in "Who
to measure next" and the "By stated age" table of the age rule. `run_measurement_eval --paired`
(#124) and `run_age_bands` (#126) now print them, and both are checked.

**Second run, 2026-11-22, on main at `4bcaf68` (after #119 and #124 to #126): 307 of 308 as
published, 1 differs.**

| number | section | published | today |
| --- | --- | --- | --- |
| v1 false accusations, quoted beside v2 in the what-if ("still fewer than v1's 112") | Age misrepresentation, v2 | 112 | 110 |

The 112 is v1's count from before result tampering; the tables beside it were corrected to 110
in #125, and this sentence was not.

## Running the detector evaluation

```bash
pip install -r data/pipelines/requirements.txt
pip install -r ml/requirements.txt

# the dataset is gitignored, so generate it first
python -m data.pipelines.synthetic.generate

# score every detector against the answer key
python -m ml.run_eval

# write the numbers out as JSON as well
python -m ml.run_eval --json out/detector_scores.json

# generate and score several datasets, to see how much the headline moves
python -m ml.run_eval --seed-sweep 20260827 7 99 404 555
```

Run from the repository root. Tests: `pytest ml/tests`.

To put the detectors' findings in front of users, write them to the database:

```bash
python -m ml.write_flags --dry-run   # report what would be written, roll back
python -m ml.write_flags
```

That is the batch job connecting `ml/detectors` to the application. Until it runs, the
integrity board is empty and the player profile's flag banner never appears, because the API
reads flags from a table rather than recomputing them per request. It is safe to rerun: a case
already raised is recognised rather than duplicated, and a case a reviewer dismissed is not
raised again. See `docs/schema.md` under Flag for the `dedupe_key` that makes that work.

On Windows the player names are Arabic, so a console that is not already UTF-8 will fail
on the error-analysis output. Set `PYTHONIOENCODING=utf-8` before the command.

## Results, v1

**Every number in this file was re-measured on 2026-10-16**, when the generator gained
realistic maturity timing (below). Before that, every child who was not a planted late bloomer
grew on exactly the same timetable, which made both height-based detectors look better than
they are. Where a finding changed the text says so, with the old number, including every place
it got worse. The table tennis rating section is the exception: its results did not move by a
single digit, because nothing in it reads height.

The same day the age-fraud rule gained performance evidence ("Age misrepresentation, v2"
below). That moved only the fraud numbers; late-bloomer, duplicate, forecast and backtest
results are identical to the digit.

On 2026-10-19 the fraud detector gained a third rule, for table tennis results changed by the
player ("Result tampering", below), and the generator plants three such cases per dataset.
That moved the fraud numbers again (up) and the table tennis rating slightly, because a
contradicted match is no longer rated; late-bloomer, duplicate, forecast and backtest results
are identical to the digit, checked against a copy of main.

### Growth timing (2026-10-16)

Real children reach their growth spurt at different ages; the age at peak height velocity
varies by about a year either way. Until 2026-10-16 the generator gave every child the same
timetable and shifted only the planted late bloomers, 1.3 to 2.6 years later. Two things
followed. A late-bloomer detector only had to spot anyone who was off schedule, and a short boy
growing at a normal rate could never resemble a late bloomer, so false alarms were artificially
easy to avoid. The same was true for age fraud: an early maturer, big and finished growing for
his age, is exactly what an older boy under a younger birth date looks like, and there were
none.

Now every child draws a timing offset from a normal distribution with a spread of 0.9 years
(`maturity_tempo_sd_years`), from a random stream of its own, so names, birth dates, adult
heights and the answer key are unchanged and only growth moves
(`data/pipelines/synthetic/tests/test_maturity_tempo.py`). No unplanted child is drawn as late
as the planted range, so the answer key stays complete. What moved, five reported seeds unless
stated:

| | before | after |
| --- | --- | --- |
| late-bloomer F1, 5 seeds / 20 seeds | 0.649 / 0.555 | **0.567 / 0.479** |
| fraud F1, 5 seeds / 20 seeds | 0.747 / 0.726 | **0.642 / 0.638** |
| age-fraud rule, false accusations over 20 seeds | 57 | **112** |
| backtest at 1000 players: late bloomers flagged / other small players flagged | 47% / 16% | **41% / 22%** |
| height forecast MAE under 18 (cohort velocity / XGBoost) | 0.86 / 0.80 cm | **0.94 / 0.87 cm** |
| duplicate F1, table tennis rating | | unchanged |

The new numbers are lower and they are the honest ones. The project's central claim still
holds, with a smaller gap: of the late bloomers a size cut would have released, the system
flags about four in ten of those it has measured three or more times, against about one in
five of the other small boys.

Five datasets, 212 players each. Headline F1 per detector:

| detector | 20260827 | 7 | 99 | 404 | 555 | mean | range |
| --- | --- | --- | --- | --- | --- | --- | --- |
| late_bloomer | 0.522 | 0.615 | 0.533 | 0.750 | 0.417 | **0.567** | 0.417 to 0.750 |
| fraud | 0.743 | 0.800 | 0.750 | 0.774 | 0.828 | **0.779** | 0.743 to 0.828 |
| fraud, before football skills | 0.688 | 0.718 | 0.848 | 0.774 | 0.690 | 0.744 | 0.688 to 0.848 |
| fraud, before the table tennis rule | 0.640 | 0.688 | 0.846 | 0.720 | 0.609 | 0.700 | 0.609 to 0.846 |
| fraud, v1 (growth only, no table tennis rule) | 0.581 | 0.606 | 0.667 | 0.692 | 0.667 | 0.642 | 0.581 to 0.692 |
| duplicate | 1.000 | 0.957 | 1.000 | 0.909 | 1.000 | **0.973** | 0.909 to 1.000 |

Against the trivial baselines on the committed default seed, where flagging every player
scores F1 0.124 and random selection at the true prevalence scores 0.000 to 0.042.

Read those numbers with the following in mind.

**Thresholds were tuned on seeds 101, 202 and 303, and none of the five reported seeds is
one of them.** Tuning a threshold on the set you then report is the easiest way to publish
a number that does not survive contact with new data. Late-bloomer F1 averaged 0.557 on the
calibration seeds and 0.567 on the reported ones (0.639 and 0.649 before growth timing). The
thresholds were **not retuned** after the timing change: they are the ones chosen on the old
calibration data. Retuning was tried on 2026-10-19, on seeds 101, 202 and 303 only, over a grid
of height cut-offs (-1.2 to -0.5) and growth gates (1 to 6 cm/year). The best mean F1 was 0.589
against 0.557, but only by lowering the growth gate to 1 cm/year, which turns the rule back into
"short" alone; the best setting that keeps the gate (-0.8, 3 cm/year) scored 0.578, better on two
seeds and worse on the third, each by about one case. With 14 late bloomers a dataset that is
noise, so the thresholds were kept and no reported number moved.
The age-fraud rule's three performance thresholds were tuned on those three seeds after the
timing change; there fraud F1 is 0.830 (0.811 before the table tennis rule, 0.682 for v1)
against 0.769 over the 20 reported seeds. The table tennis rule has no threshold to tune.

**Over more seeds the late-bloomer figure is lower.** The relative age audit below needed 20
datasets for its statistics, which also gave a wider look at F1. Over the five above plus
seeds 1000 to 1014 (none used for tuning), mean F1 is **0.479** for late bloomers, **0.803**
for fraud and **0.961** for duplicates (0.555, 0.726 and 0.961 before growth timing; fraud was
0.638 with growth timing and before performance evidence, 0.741 before the table tennis
rule, and 0.769 before football skills). The five
reported seeds are kind to the late-bloomer detector (0.567 against 0.479). Quote the 20-seed
figures when a single number is needed; the five-seed table stays because the forecasts and
backtest are reported on the same seeds.

**The spread is wide because the positive classes are small.** Fourteen late bloomers in
212 players means one case moving shifts recall by 7 points, and the 0.583 to 0.720 range
is mostly that. Every table the harness prints carries the raw TP/FP/FN counts and a Wilson
95% interval on recall, so nobody has to take a three-decimal F1 at face value.

**The duplicate score is high because the problem as generated is easy**, not because the
detector is clever. Clones always share sex and sport and sit within a few days of the
original's date of birth, so blocking plus normalised name matching finds nearly all of
them. The honest comparison is against the two controls in the same table: byte-identical
name matching gets recall 0.167, and reading the `merged_into` pointer, which is cheating
because it is the record of a merge a human already did, gets 0.417. Real duplicate
detection at national scale will be harder than this.

**The fraud headline mixes an easy problem with a hard one.** The harness splits them:

| fraud subtype | cases | F1 (default seed) |
| --- | --- | --- |
| implausible self-reported performance | 5 | 1.000 |
| age misrepresentation | 9 | 0.400 (was 0.381 before performance evidence) |
| table tennis result tampering | 3 | 0.857 (3 caught, 1 honest opponent flagged) |

The perfect score on the first is arithmetic, not machine learning: those rows record more
goals than shots, more passes completed than attempted, and distances no human has run, or
for a table tennis carrier, matches both players won. That check belongs in ingest
validation rather than in a model, and it now is: the rule is the sport modules' own check
(`packages/shared/sports`), the same one ingest runs, so a new sport's rules reach the
detector without a change to it. The fact that it scores perfectly is a statement about the
generator. Age misrepresentation is the subtype that
matters, it carries 9 of the 17 cases, and at 0.400 it is doing well under the work the
headline 0.688 on this seed suggests. On this seed the performance evidence (2026-10-16) cut
false accusations from 8 to 3 but also lost one catch (4 to 3), so its F1 barely moved (0.381
to 0.400); over 20 seeds it moved from 0.445 to 0.650, see "Age misrepresentation, v2". It was
0.526 before growth timing and 0.632 before the boys-only change; see Known limits for why.
Anyone quoting the fraud number should quote this one alongside it.

### Result tampering (table tennis, 2026-10-19)

A match between two registered table tennis players is logged by both of them, as two rows
that point at each other (decision 0004). That makes a fraud check possible that football has
no equivalent of: a player who logs a match they lost as a win is contradicted by the
opponent's own row of the same match. The generator plants three such players per dataset (a
lost match rewritten as a win, made self-submitted), on a random stream of its own, so no
other row moves (`data/pipelines/synthetic/planted.py`, `plant_result_tampering`).

The rule (`fraud.detect_result_contradictions`) pairs the two sides' rows of each day off,
one match at a time, and looks at what is left unpaired on both sides. Who is flagged follows
which row can be trusted: against a verified row (coach logged or official), the unverified
side; if neither is verified, both, as one conflict for a reviewer, with a sentence that says
it does not know which is true; if both are verified, nothing, because that is a data error
between two trusted sources, not fraud. A match only one side logged is never evidence: one
in eight registered matches is logged that way, honestly.

| result tampering, pooled | caught | false alarms | missed | F1 |
| --- | --- | --- | --- | --- |
| 20 reported seeds, 60 cases | **60** | 18 | **0** | 0.870 |
| 5 reported seeds, 15 cases | 15 | 3 | 0 | 0.909 |
| calibration seeds, 9 cases | 9 | 2 | 0 | 0.900 |

Every false alarm is the same thing: the honest opponent in a match where both rows were
self-submitted, flagged as the other half of a conflict. None is a contradiction against a
verified row. That cost is the policy working as chosen (a reviewer sees both names and is
told neither is proven); a club that coach-logs its matches never pays it.

The first version missed 2 of the 60 (58 caught, 11 false alarms). A pair that met twice on
one day had one match whose rows agreed, and the rule let the whole day pass; and one planted
case was against a merged duplicate record, which the rule rightly ignores. Both were found on
reported seeds (1000 and 1013) and fixed: rows are now paired one match at a time, and the
generator plants only on matches whose opponent is not a merged record, and only on players
who carry no other planted case (the generator's tests require every label set to be
disjoint, and the first version broke that twice). So the 60 of 60 comes after fixes made with
sight of reported data, and the first version's 58 of 60 is the number to quote alongside it.
The false alarms rose from 11 to 18 with the fixes, only because the planted cases moved to
different matches and more of them had two self-submitted rows.

**What it cannot see:** a win invented outright, over a registered opponent who never logged
the match. One such row looks exactly like the honest one-sided logging above, and only a
pattern of them could be evidence; that was left out on purpose rather than built with a
threshold that would accuse honest players (see Known limits). With the rule, fraud F1 over
20 seeds rose from 0.741 to 0.769. It fell on three seeds (1005, 0.897 to 0.865; 1012, 0.783
to 0.774; 1013, 0.846 to 0.824), each from a conflict flag on an honest opponent.

The age rule's counts in the next sections were measured before this rule existed. Over 20
seeds they read one false accusation fewer for v2 (49 to 48), two fewer for v1, the growth-only
rule it replaced (112 to 110), and four fewer for the isolation forest (151 to 147), only
because the tampering players are no longer part of the population the age subtype is scored
on. The tables below show today's counts, with the measured ones beside them (corrected
2026-11-22, after the results check found them unchanged since; rerunning the commit before
this change and this commit confirmed the cause, for v1 with `python -m ml.run_age_bands`).

## Football skill in the generator (2026-11-28)

**Why.** The youth side of the platform had grown around height: forecasts, growth curves, the
measuring plan, the coach's "growing fastest" card. Height is not football ability; Messi and
Modrić were small. Part of the reason was the data: in the generator one `ability` number per
player drove shots and key passes and nothing else, it never changed with age, and tackles,
passing and distance were the same draw for every player of a position. A defender's quality
was invisible and nobody ever improved, so a football-first screen would have shown noise.

**What changed** (`data/pipelines/synthetic/players.py`, `draw_skills`, and `performance.py`).

- Every footballer has five skill areas around his overall ability: finishing (shots, so goals),
  creating (key passes, so assists), passing (completion, and more weakly volume), defending
  (tackles), physical (distance). Each is the overall level times exp(N(0, 0.22)).
- Skill develops with age along a logistic curve, from 45% of the adult level in childhood,
  halfway at an age drawn N(14.5, 1.0) for each player, **independent of height and of
  maturity timing**: a small, late-maturing boy can be the most skilled in his age group.
- Each match uses the player's level on the day of the match (before, the reference date's
  level was used for every match).
- Skills are drawn from their own random stream, so names, dates of birth, heights, maturity
  timing and planted cases are exactly as before. The answer key gains each player's skills on
  the reference date (`football_skills`) and his development over the last six months
  (`football_progress_6m`); `football_ability` is now the overall level including development.

**Checked on calibration seed 101** (101 youth footballers with matches):

| check | result |
| --- | --- |
| defending skill against tackles per 90 (defenders) | r = 0.84 (was noise) |
| creating skill against key passes per 90 | r = 0.72 |
| finishing skill against shots per 90 | r = 0.48 (shots also depend on position) |
| overall ability against adult height | r = -0.09 |
| skill timing against growth timing | r = 0.11 |
| shots and key passes per 90 by true age | about 1.2 at 7 to 10, 2.1 at 14, 3.1 at 16 |

**A null result, reported:** who is improving cannot be read from this data. A player's change
in output between the last six months and the six before followed his real development at
r = -0.12 (31 players with 270 minutes in both); over a year, r = 0.13 (70 players). With about
18 matches in two years per player, a window holds a handful of matches, and a few months of
development is small against that noise. So the coach's screen has no "improving fastest" list.

**What moved.** `python -m ml.run_results_check` over every evaluation: of 308 published
numbers, 263 did not move (height forecasts, late bloomers and the backtest, who to measure
next, identity, the professional tier, team gaps, the scouting report: none reads youth match
skill), 43 moved and 2 no longer exist. Each section below shows today's numbers. The moves:

| | before | after | why |
| --- | --- | --- | --- |
| age rule v2, 20 seeds: caught, false accusations, F1 | 94, 48, 0.584 | **104, 36, 0.650** | an age cheat is truly older, so he is now also more skilled than his stated age group, not only bigger; the performance evidence catches more |
| the same in the what-if | 95, 82, 0.532 | 103, 68, 0.587 | the same |
| v2 by stated age, caught at 15 to 17 and 17+ | 9 and 3 | 15 and 7 | the extra years of skill show after growth has stopped, which the section below said the generator did not model |
| fraud F1, 5 seeds / 20 seeds | 0.744 / 0.769 | 0.779 / 0.803 | the age rule above |
| v2 false positive rate by birth quarter | 1.5, 0.7, 1.4, 1.4%; p 0.31 | 1.2, 0.7, 1.2, 0.7%; p 0.50 | fewer false accusations |
| similarity, level (share of the gap from random to best) | 37% | 55% | ability now shows in passing and tackling too |
| similarity, same kind of position | 73% | 66% | skill now varies within a position |
| reviewer feedback study | see that section | | built on these detectors; for late bloomers the calibration seeds now choose no wider net |
| table tennis rating, three numbers | e.g. log loss 0.5929 | 0.5928 | not a real change: football draws come before table tennis draws in one random stream, and a Poisson draw takes a variable number of random numbers, so changed football rates shift the stream by a little |

The learned detectors were refitted and their thresholds chosen again on this generator on
2026-11-29 ("Learned detectors" below, "What the new generator changed").

## Talent pathway (2026-12-02)

```bash
python -m ml.run_pathway_eval    # train on seeds 3100 to 3119, score the 20 reported seeds once
```

**Question.** Which academy footballers will reach the professional game, and does a model built
on football output find them better than picking the biggest boys for their age, today's habit?

**The answer key** (`data/pipelines/synthetic/pathway.py`). Every academy footballer's adult
football level is his overall ability times the mean of his four ball skills (see "Football skill
in the generator"), fully developed. He reaches the professional game by 20 if that level, plus
luck (N(0, 0.15) on the log scale: injuries, a coach who rates him, a place at a club), is in the
top tenth of the dataset. Written to the answer key only, from its own random stream, so it moves
no published number (checked: detectors, similarity and identity unchanged). **Height plays no
part in it, by construction.**

**The model** (`ml/pathway/model.py`), fixed before the first run. It reads only what an academy
has today: per 90 minutes, goals, assists, shots, key passes, passes and tackles, and pass
completion, each as a z score against players of the same sex, position group and age year;
minutes played and age. Not height. Logistic regression, C = 1, classes weighted to balance.
Trained on 20 datasets never reported anywhere; goalkeepers are left out (no goalkeeping data).

**Results, the 20 reported seeds** (academy outfield players with 270+ minutes; a "shortlist" is
each dataset's top tenth, 178 places in all, for 189 future professionals, 104 of them shorter than the median
for their age):

| method | AUC | future pros in the shortlist | smaller-than-median pros shortlisted |
| --- | --- | --- | --- |
| **pathway model** | **0.797** | **63 (33% of them)** | **31 of 104 (30%)** |
| the model with height added | 0.801 | 64 (34%) | 34 (33%) |
| attacking output (shots and key passes) | 0.720 | 45 (24%) | 21 (20%) |
| best single skill | 0.711 | 35 (19%) | 10 (10%) |
| tallest for age (today's habit) | 0.483 | 21 (11%) | 0 |
| chance | 0.525 | 20 (11%) | 10 (10%) |

The model against the football baselines, 95% intervals resampling datasets:

| | AUC | share of pros found | small pros found |
| --- | --- | --- | --- |
| against attacking output | +0.046 to +0.107 | +4.2% to +14.6% | +1.9% to +17.4% |
| against the best single skill | +0.057 to +0.115 | +10.6% to +18.4% | +14.6% to +26.0% |

**What it says, and what it does not.**

- **The comparison with "tallest for age" proves nothing about real football.** In this generator
  height has no effect on who turns professional, because the answer key was written that way, so
  picking the tallest scores like chance by construction. It is shown because it is what academies
  do; whether size matters in real careers is exactly what synthetic data cannot answer.
- **The real result is against the football baselines:** a model that reads every statistic
  against the player's own age and position group finds more future professionals than the one
  number a scout would look at, by 4 to 15 points of all future pros against attacking output, and
  more of the small ones. Adding height to the model does not help (0.801 against 0.797, within
  noise), as built.
- **It learns from data generated by the same skills that decide the outcome.** On real players the
  link between youth statistics and a career is weaker and messier; this measures whether the
  method can find a signal that is there, not how strong the signal is in reality.
- What it reads most: shots (+0.62 per standard deviation), tackles (+0.54), passes (+0.37) and
  assists (+0.27). Age counts against (-0.48): among players with the same standing in their age
  group, the younger one is further from his ceiling. Pass completion counts slightly against
  (-0.22), most likely because it moves with pass volume, which already counts for; it is not
  read as meaning anything on its own.
- The scores are for ranking (classes are weighted), not chances. Before the app shows a "chance of
  turning professional", the scores need calibrating against the answer key; that is the next step,
  with the app card.

## Overlooked talent (2026-12-22)

```bash
python -m ml.run_overlooked_eval                # about 25 seconds
python -m ml.run_pathway_eval --save-weights    # refit the saved weights (ml/pathway/weights.json)
```

The list on the scout's home, in place of the late-bloomer flags (decision 0015): the top tenth of
academy outfield players by the pathway model, without players the age rule suspects
(`ml/detectors/overlooked.py`). 20 reported seeds, 1,770 players, 189 (11%) future professionals:

| list | players listed | future pros | right | of all future pros | false age |
| --- | --- | --- | --- | --- | --- |
| **overlooked talent** | 178 | **68** | **38%** | **36%** | 24 |
| the same without the age check | 178 | 63 | 35% | 33% | 79 |
| late-bloomer rule (old) | 151 | 17 | 11% | 9% | 1 |

- **The age check matters most.** A boy recorded younger than he is outplays his recorded age
  group: without the check, 79 of the 178 listed had a false age. 24 still get through.
- Whether a suspected player's place is refilled was chosen on seeds 101, 202 and 303.
- The old rule was built to find late growth, not future professionals, and height decides nothing
  in this generator, so its 11% is chance by construction. Its own score is under "Results, v1".
- Synthetic data: the skills behind the statistics also decide the outcome ("Talent pathway").
  Goalkeepers are left out.

## Where scouts should go (2026-12-02)

`python -m ml.run_scouting_eval`. Scouts based in Cairo; a visit sees an academy's players and
costs one day plus one per 250 km. The pathway model's chances (calibrated on 101, 202, 303)
choose academies by a knapsack (scipy milp). Five reported seeds at 8,000 players, spread over 120
academies in the 27 governorates by population (the network is built by the evaluation, players
at random). Future professionals seen, summed over seeds:

| scout-days | nearest first (today) | biggest first | spread by population | **pathway** | pathway, every governorate | oracle |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | 437 | 461 | 335 | **543** | 443 | 730 |
| 60 | 868 | 850 | 682 | **988** | 836 | 1185 |
| 120 | 1578 | 1527 | 1428 | **1606** | 1580 | 1676 |

At 30 days "nearest first" sees 13 future pros outside Greater Cairo and Alexandria; the pathway
knapsack sees 344. The gain is largest when days are scarce and fades as the budget covers most
academies. Limits: academies are equal in expectation and talent is spread evenly, so the gain
comes from the model's player scores and travel costs, not from real differences between regions.

### Every governorate first (2026-12-05)

The pathway knapsack goes where future pros are cheapest to reach, so far governorates lose out:
at 60 days it visits 16.6 of the 27 governorates a seed. A
national body cannot write a governorate off for being far from Cairo. "Pathway, every
governorate" (`fair_knapsack`) first visits as many governorates as the budget allows (all 27
cost 40 days), then spends the rest where the model expects the most future pros. One integer
program, nothing tuned. Governorates visited, mean a seed:

| scout-days | nearest first | biggest first | spread by population | pathway | **pathway, every governorate** | oracle |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | 4.0 | 15.2 | 18.0 | 14.0 | **23.0** | 13.6 |
| 60 | 9.0 | 20.0 | 20.0 | 16.6 | **27.0** | 18.6 |
| 120 | 21.0 | 25.4 | 24.0 | 23.0 | **27.0** | 25.4 |

Fairness costs future pros: 100 fewer than the pathway knapsack at 30 days, 152 at 60, 26 at 120.
Against the other plan that reaches most of the country, spread by population, it sees 108, 154
and 152 more while visiting more governorates. It is not better at everything: at 60 days
nearest first sees 868 against its 836, by staying near Cairo (9 governorates). The far visits
cost days, so it visits fewer academies (47 a seed at 60 days, against 60).

## Policy simulation: the whole pipeline (2026-12-05)

`python -m ml.run_policy_sim --json policy.json`, then `python -m ml.figure_policy_sim policy.json`
for `docs/figures/policy-simulation.svg`. Code in `ml/simulation/policy.py`.

Two decisions in a row. On one review day (a year before the data ends) academies release boys aged
13 to 15; every policy releases the same number, the number today's size rule releases. Then scouts
visit academies with 60 scout-days and see the boys who are still there. Every decision sees only
the tables cut at the review day; the pathway model is trained on 20 other seeds cut the same way
and calibrated on 101, 202, 303. Reported seeds 20260827, 7, 99, 404, 555 at 8,000 players and 120
academies: 966 reviewed and 113 released a seed.

The generator never lets height decide who makes it, so releasing small boys costs talent by
construction. The simulation therefore re-draws the outcome in worlds where adult height counts
with weight w (0 = the generator's world, 1 = as much as football level); the pathway model is
retrained in each world and never sees height.

Future pros kept **and** seen by a scout, mean a seed (95% interval of the gain over today, by seed):

| height weight | today | nearest-first scouting, pathway release | pathway scouting, today's release | **NorthStar** | oracle |
| --- | --- | --- | --- | --- | --- |
| w = 0 | 40.0 | 44.0 (+2.8 to +5.0) | 52.0 (+7.2 to +16.8) | **57.2** (+10.4 to +22.8) | 81.6 |
| w = 0.25 | 44.2 | 46.2 (+1.4 to +2.6) | 57.4 (+6.8 to +19.2) | **59.0** (+9.4 to +20.2) | 83.0 |
| w = 0.5 | 45.2 | 46.0 (-0.2 to +1.6) | 59.6 (+10.2 to +18.6) | **61.4** (+11.2 to +20.8) | 86.0 |
| w = 1 | 44.6 | 44.8 (-1.4 to +1.4) | 60.4 (+10.0 to +24.8) | **59.6** (+11.6 to +21.0) | 85.4 |

At the review alone (future pros still at an academy, of 93 at w = 0): today keeps 82.6, the
pathway model 92.6, the test day 92.8, the oracle 93.0. Today's rule loses 10.4 of the 41.2 future
pros who are small for their age; the pathway model loses none.

What it says:

- **Most of the gain is scouting, not release.** Changing who is released adds 4 found pros at
  w = 0, because most of the boys it saves are at academies nearest-first scouting never visits.
- **The release gain shrinks as height matters, and is gone at w = 1.** There the pathway release
  keeps the same as today (-2.0 to +1.6 at the review) and releasing by match output is worse
  than today (-4.0 to -0.2). The scouting gain does not depend on w.
- **The release numbers flatter the model.** Only 12% are released, and in the generator match
  output, test times and the outcome all come from the same skills, so ranking by any of them
  keeps nearly every future pro. On real data the gap between pathway and oracle would be wider.
  Five seeds give wide intervals; academies are equal in expectation, as in the scouting result.

## Scouts' track records (2026-12-25)

```bash
python -m ml.run_scout_eval           # the five reported seeds, about a minute
python -m ml.run_scout_eval --tune    # seeds 101, 202 and 303, where the settings came from
```

**Question.** Scouts' reports and decisions are kept (decision 0016). Years later we learn who
turned professional. From the two, can NorthStar tell which scouts judge players well, and after
how many decisions?

**The answer key** (`data/pipelines/synthetic/scouts.py`, off by default). We have no real scouts,
so each synthetic country gets 60, each with a hidden **eye**: how closely what he sees follows the
player's true adult level, from 0 (guessing) to 0.9. Four in ten are better with one position
group. Two more things vary, and neither is skill: some scouts mark everybody up, and some are
sent where the good players are. A scout writes three match ratings per player and decides to
sign, watch or drop. About one player in ten turns professional.

**The method** (`ml/scout_eye.py`). It does not count good signings. It asks whether, among the
players a scout saw, the ones he rated higher turned professional more often. Ratings are read on
the scout's own scale and against his own base rate, so generosity and a rich round change
nothing. It is a hierarchical logistic model: with few decisions a scout stays near the average
with a wide interval, and nothing is said about him until the method is 90% sure he is better or
worse than average.

**What the platform can say after N decisions**, 300 scouts in five countries, the same number of
decisions for everyone. "Follows the eye" is the Spearman correlation with the hidden eye (range by
country); the next two columns are the same for simple counts:

| decisions | **track record** follows the eye | share of signings who made it | raw ranking | best 6 of 60 found | scouts it speaks about | right | specialist's best group guessed (chance 33%) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 0.22 (0.14 to 0.36) | 0.10 | 0.24 | 7 of 30 | 0 | 0 | 39 (32%) |
| 20 | 0.25 (0.10 to 0.41) | 0.15 | 0.30 | 7 of 30 | 1 | 1 | 46 (37%) |
| 40 | 0.32 (0.11 to 0.47) | 0.18 | 0.31 | 8 of 30 | 6 | 6 | 56 (46%) |
| 80 | **0.51** (0.38 to 0.60) | 0.33 | 0.49 | 11 of 30 | 18 | 17 | 59 (48%) |
| 160 | 0.63 (0.58 to 0.75) | 0.36 | 0.62 | 11 of 30 | 40 | 35 | 77 (63%) |
| 320 | 0.76 (0.68 to 0.84) | 0.54 | 0.74 | 16 of 30 | 72 | 69 | 90 (73%) |

A real department has beginners and veterans together. With 10 to 320 decisions a scout:

| method | follows the eye | best 6 of 60 found |
| --- | --- | --- |
| **track record** | **0.46** (0.15 to 0.63) | 11 of 30 |
| raw ranking, no shrinkage | 0.42 (0.18 to 0.61) | 9 of 30 |
| share of signings who made it | 0.25 (-0.03 to 0.46) | 8 of 30 |
| decisions that were right | 0.20 (0.07 to 0.33) | 5 of 30 |

There it speaks about 19 of the 300 scouts, and is right about 18.

**What it says, and what it does not.**

- **About 80 decisions before the order means anything.** The bar, a correlation of 0.5, was set
  before this run. At 80 it is only just met (0.51), and not in every country (0.38 in the lowest).
  With one player in ten turning professional, 80 decisions is about 8 professionals, and that is
  what the method learns from. Real academies turn out fewer, so real scouts would need more.
- **Counting good signings is a poor guide.** It follows the eye at 0.33 after 80 decisions and 0.54
  after 320, partly because it also moves with generosity and a rich round. "Decisions that were right" is
  worse still (0.21 at 320): dropping everybody is right nine times in ten.
- **The model ranks scouts about as well as the plain ranking it is built on** (0.76 against 0.74 at
  320; ahead in 3 of 5 countries when beginners and veterans are mixed). What it adds is knowing
  when to say nothing. When it speaks it is right 88% to 100% of the time, against the 90% it
  promises, but it speaks about few: 6% of scouts at 80 decisions, 24% at 320.
- **It cannot name a scout's best position group with any confidence**, even at 320 decisions: it was
  never 90% sure. Its best guess leans the right way for specialists (73% at 320 against 33% by
  chance), and is chance at 10. Nobody should be assigned a position from this.
- **NorthStar is marked the same way.** Its pathway model, on 320 players, is placed
  9, 20, 10, 15 and 9 among 61 judges; its true places are 13, 16, 10, 7 and 14. So it is a good scout,
  not the best one: in every country at least six simulated scouts had a better eye.
- **How good scouts are here is an assumption.** The spread of eyes was made up, before the first
  run. With scouts more alike, telling them apart takes longer. A shared mistake, such as every
  scout preferring big boys, is not simulated.
- **The outcome takes years.** A boy judged at 14 is known at 20. This is a reason to start keeping
  the record now, not something a screen could show next season. No screen was built.

## Height forecasts, v1

```bash
python -m ml.run_forecast_eval                                  # the default dataset
python -m ml.run_forecast_eval --seed-sweep 20260827 7 99 404 555
```

**How it is validated.** Walk-forward over calendar origins, every 91 days from a year after
the first measurement. At each origin the forecasters see every measurement dated on or before
it, for every player, and nothing after. They forecast each player's readings up to a year
ahead. The origin is shared by all players rather than cut per player, because a per-player
cut would let the population curves learn from other children's later readings.
`test_forecasts_at_an_origin_cannot_see_past_it` rewrites everything after an origin and
checks that the forecasts made at it do not move, and it fails if the leak is put back.

**Headline**: mean absolute error in cm, players under 18 at the origin, five datasets:

| forecaster | 20260827 | 7 | 99 | 404 | 555 | mean |
| --- | --- | --- | --- | --- | --- | --- |
| baseline: last value | 3.26 | 3.08 | 3.23 | 3.23 | 2.94 | 3.14 |
| baseline: population average | 6.27 | 6.78 | 6.75 | 6.52 | 7.07 | 6.68 |
| **cohort velocity** | 0.95 | 0.94 | 0.97 | 0.89 | 0.95 | **0.94** |
| centile tracking | 1.57 | 1.90 | 1.67 | 2.26 | 2.46 | 1.97 |

Cohort velocity is the last reading plus how much the median child of that sex grows between
the two ages, with the growth curve learned from the training window. It beats last value by
70% and population average by 86%, on every seed. RMSE and a player-resampled 95% interval on
MAE are in the full output. Before growth timing it scored 0.86: a child who is early or late
grows off the median curve, which is exactly what this model assumes they do not.

**No constant was tuned against these numbers.** Every threshold in `forecasting/models.py`
was set before the first run and none has changed since. That is also why the adult defect
below is reported and not fixed.

**The uncertainty band** is the band the player profile needs. It is an 80% interval around
cohort velocity built from the errors of earlier forecasts whose outcomes had already been
measured by the origin, so it is walk-forward as well. Observed coverage on the five seeds:
79.7%, 78.3%, 78.2%, 79.5%, 80.4%, at a mean width of about 2.8 cm. Close to the nominal 80% on
every seed, four of them up to two points short (82.5% to 79.5% before growth timing).

Read the headline with these in mind.

**The problem as generated is smooth, so the model is close to the floor.** Synthetic heights
are a growth curve plus 0.55 cm of noise per reading. With that noise on both the last reading
and the target, a perfect forecaster still scores an MAE of about 0.62 cm. Cohort velocity
averages 0.71 up to three months ahead and 1.16 at six to twelve months. Real children are measured on
different stadiometers by different people and grow less tidily, so real error will be higher.

**It gets adults wrong, and last value should be used for them.** Over 18 at the origin, last
value scores 0.64 and cohort velocity 0.93, with a bias of +0.41 cm. The learned velocity
curve is still slightly positive past 18, where there are few players to learn from, so the
model has adults still growing a little. Any forecast shown for an adult
should be a flat line.

**Late bloomers are harder, as they should be.** MAE 1.25 on the planted late bloomers
against 0.94 overall, still about a third of the 3.38 that last value scores on them. Their spurt comes later than
the cohort's, which is the same fact the late-bloomer detector is built on.

**Age fraud makes the forecast run slightly tall, but only slightly.** On the planted
age-misrepresentation cases cohort velocity has a bias of +0.39 cm, against -0.02 for everyone.
The model expects growth for the stated age that the older body has already done. When football
included girls this bias was +0.91 cm and looked like a usable fraud signal; with boys-only
football it is too small to use on its own, and an early maturer runs tall the same way.

**It is much less accurate for girls**: MAE 1.96 cm with a bias of -1.11 (it runs short),
against 0.89 for boys. Girls now play table tennis only, about a dozen per dataset, so their
growth curve is learned from very few children. It still beats last value for girls (2.38),
but not by much. This is the price of a small population, and it is why the profile learns
the uncertainty band separately for each gender (below).

**On the player profile.** The profile drew cohort velocity until the XGBoost challenger
beat it; it now draws XGBoost for under-18s. See "On the player profile" under Challenger
models below. From 18 it still draws a flat line at the last reading, because of the adult
defect above.

## Challenger models

The thesis proposes two machine-learning methods: gradient-boosted forecasting (XGBoost) and
isolation-forest anomaly detection. The v1 models above are transparent rules and curves that
already beat the graded baselines. `ml/challengers/` puts the two proposed methods through the
**same** evaluation, on the same seeds, with every setting fixed before the first run, so the
question "does the more complex model earn its place?" is answered with numbers.

```bash
python -m ml.run_forecast_eval --seed-sweep 20260827 7 99 404 555      # includes XGBoost
python -m ml.run_eval --seed-sweep 20260827 7 99 404 555 $(seq 1000 1014)  # includes the forest
```

The isolation forest needs scikit-learn (`ml/requirements.txt`); XGBoost is pinned in
`apps/api/requirements.txt`, because the profile now runs it. Without them the harness runs
the v1 models alone and says the challengers were skipped.

### Height forecast: XGBoost wins, mostly on the hard cases

XGBoost learns the change in height from eight numbers known at the last reading, including
cohort velocity's own answer and the player's own recent growth rate, so it can learn when to
trust the child over the cohort. It trains inside each walk-forward snapshot, and the same
no-lookahead test that guards the v1 models passes for it (`test_challengers.py`).

MAE in cm, mean of five seeds, same cases for every model:

| group | XGBoost | cohort velocity | last value |
| --- | --- | --- | --- |
| **under 18 (headline)** | **0.87** | 0.94 | 3.14 |
| boys under 18 | 0.85 | 0.89 | 3.18 |
| girls under 18 | **1.15** | 1.96 | 2.38 |
| planted late bloomers | **1.01** | 1.25 | 3.38 |
| 6 to 12 months ahead | 1.04 | 1.16 | 4.57 |
| 18 and over | 0.67 | 0.93 | **0.64** |

It wins on all five seeds (0.92, 0.85, 0.82, 0.87, 0.86 against 0.95, 0.94, 0.97, 0.89, 0.95),
though the per-seed 95% intervals overlap. Before growth timing the headline was 0.80 against
0.86; both got worse by about the same amount. Read it this way:

- **For boys it is a little better** (0.85 against 0.89). On the smooth growth the generator
  makes, cohort velocity is already close to the 0.62 cm noise floor, and there is little left
  to learn.
- **The gain is on the hard cases.** Girls: 1.15 against 1.96, because XGBoost learns from
  boys and girls together with gender as one input, instead of a girls-only curve from a dozen
  children. Late bloomers: 1.01 against 1.25, because it can follow the child's own late spurt.
- **It mostly fixes the adult defect** (0.67 against cohort velocity's 0.93, bias +0.04
  against +0.41), but last value is still the best model for adults.
- **Age fraud:** its bias on planted cases is +0.37 against +0.39, the same small "runs tall"
  signal noted above.

**Its band holds, per gender.** The profile learns its 80% band for each gender separately,
from earlier forecasts whose outcome was already measured. Checked that way (walk-forward,
under 18, pooled over the five datasets; printed at the end of the sweep):

| band around | boys: inside | boys: width | girls: inside | girls: width |
| --- | --- | --- | --- | --- |
| cohort velocity | 79.0% of 12,550 | 2.70 cm | 80.2% of 126 | 4.72 cm |
| **XGBoost** | **79.8%** of 11,197 | **2.64 cm** | **78.3%** of 106 | **2.70 cm** |

For boys both are close to the nominal 80%, XGBoost's a little closer and a little narrower.
For girls both are near nominal and XGBoost's band is 43% narrower, though a hundred checks is
a small sample (before growth timing the girls' bands covered 73.0% and 77.4%). XGBoost has fewer checks because it declines at the earliest
origins, when there are too few readings to train on (fewer than 200 pairs).

**On the player profile.** The API runs this same code, not a copy
(`apps/api/app/services/forecast.py`), on the rows in its own database. Under 18 it draws
XGBoost 3, 6 and 12 months ahead; from 18 a flat line at the last reading, because last value
is still the best model for adults. The band comes from XGBoost's own past errors on that
database, per horizon and per gender, and the profile states how many past readings for that
gender fell inside it. On the local synthetic dataset, measured before growth timing: 81% for
boys (2,130 of 2,637), 81% for girls (42 of 52). It draws nothing, and says why, when a player has fewer than two readings,
no date of birth or gender, a last reading more than a year old, or fewer than 30 past
forecasts for their age group and gender in a horizon (adult girls, on the synthetic data).
`apps/api/tests/test_forecast.py` checks that the profile's number equals the evaluated
forecaster's, and `ml/tests/test_challengers.py` that it trains without scikit-learn, which
the API image does not have.

The model takes about nine seconds to build inside the API container (a walk-forward run with
an XGBoost fit at every origin). The API builds it in the background when it starts and
rebuilds it in the background every five minutes, so a profile does not wait for it. A
player's own readings are read fresh on every request, so a height a coach has just logged
moves that player's forecast at once.

### Age misrepresentation, v2: performance evidence (2026-10-16)

Growth timing gave the synthetic data early maturers, and growth data alone cannot tell one
from an older boy under a younger birth date: both are big for the stated age and finished
growing. The generator already made age cheats play above the age group on their record
(`performance_outlier_for_stated_age`), and v1 ignored it. v2 reads it.

**The feature** (`features.output_z`). How much a player produces for the time played, from
the counts that measure volume rather than skill or results: shots and key passes per minute
in football, service winners and unforced errors (counting against) per set in table tennis
(`features.OUTPUT_RATES`). Each count is divided by the median for the same sport and position,
because a striker shoots more than a centre back for reasons that have nothing to do with age;
then the result is a z score against the stated-age cohort, the same pooled (sport, gender,
age) construction as height. Rows that fail their sport module are skipped, and a player with
under 450 minutes or 20 sets has no output score. It never reads true age or the answer key.

**The rule** (`fraud.detect_age_misrepresentation`). An accusation needs two lines of evidence:

- growth-led: the v1 growth rule (unchanged, mismatch at least 1.8) **and** output at least
  0.5 above the stated-age cohort. An early maturer who plays like his age group is no longer
  accused.
- performance-led: output at least 1.25 above the cohort **and** height at least 1.0 above
  it. This reaches boys claiming 11 to 13 whose spurt has not started yet.

A player with no output score is judged on growth alone, as before, and the sentence says so.

**How it was tuned.** On seeds 101, 202 and 303 only, with v1's growth threshold kept, over
a grid of the three new thresholds. The setting chosen is not the best calibration F1: 0.5,
1.25 and 0.5 scored 0.723 there against 0.682, but in the what-if below it made more false
accusations than v1. The chosen one made fewer false accusations than v1 and more catches in
both worlds, and its neighbours in the grid score the same, so it is not a lucky spike.
Calibration seeds, 27 cases: v1 caught 12 with 10 false accusations (F1 0.490), v2 caught 15
with 2 (0.682), on the generator before football skills; the thresholds were not retuned when
skills were added.

**Results, counts pooled over the 20 reported seeds (180 planted cases):**

| | caught | false accusations | precision | recall | F1 |
| --- | --- | --- | --- | --- | --- |
| v1, growth only | 83 | 110 | 0.430 | 0.461 | 0.445 |
| **v2, growth and performance** | **104** | **36** | **0.743** | **0.578** | **0.650** |
| v2 in the what-if below | 103 | 68 | 0.602 | 0.572 | 0.587 |

False accusations fall from 110 to 36 and catches rise from 83 to 104 (before football skills
were added to the generator, 2026-11-28: 48 and 94, F1 0.584; when first measured, fraud F1
rose on 18 of the 20 seeds). (Measured on 2026-10-16 as 112 and 49 false accusations, F1 0.443
and 0.582. On 2026-10-19 the generator
began planting result tampering, see "Result tampering" above, and players the rules had
wrongly accused (two of v1's, one of v2's) became planted result tamperers, who are not scored
as age cases. Rerunning the commit before that change and the commit itself gives the old
counts and today's.) `python -m ml.run_age_bands` prints this table's v1 and v2 rows.

**By stated age, 20 seeds** (`python -m ml.run_age_bands`; false accusations here also count the
few players planted with another kind of fraud whom the age rule flags, which the table above
sets aside, so they sum to 114 and 37). This table was first computed by a script that was
never committed; the command reproduced it exactly, and it was the same before and after
result tampering was added. The v2 rows moved when football skills were added (before: caught
36, 46, 9 and 3; false accusations 10, 10, 26 and 4):

| stated age | 11 to 13 | 13 to 15 | 15 to 17 | 17+ |
| --- | --- | --- | --- | --- |
| v1 caught | 10/61 | 50/71 | 16/28 | 7/20 |
| **v2 caught** | **34/61** | 48/71 | **15/28** | **7/20** |
| v1 false accusations | 15 | 22 | 69 | 8 |
| v2 false accusations | 4 | 8 | 21 | 4 |

The gain is in the youngest band, which growth could not reach. Before football skills the
**older bands got worse** (15 to 17 went from 16 catches to 9, 17+ from 7 to 3): an age cheat's
edge was only the ratio of his maturity at his true age to the maturity at his recorded age,
which shrinks toward 1 near adult size, so an older cheat no longer outplayed his recorded age
group. This section said then that an extra two years of training may show in performance long
after the body has stopped growing, and that the generator did not model it. Since 2026-11-28
it does (skill develops with true age), and the older bands recovered: 15 of 28 caught at 15 to
17 (v1: 16) and 7 of 20 at 17+ (v1: 7). Whether real skill keeps growing like that is an
assumption of the generator, not a finding.

**The what-if: performance follows maturity for everyone.** The generator moves only growth
with maturity timing; an honest early maturer is big but plays like his age group. Real
academies are not that kind, since an early maturer's size wins games too. So part of v2's
gain could be the generator's doing. To bound it, `players.PERFORMANCE_FOLLOWS_MATURITY`
makes every child's performance follow his own maturity (off in every number above, on with
`--performance-follows-maturity`). Same seeds and same planted cases. v2 then catches 103 with
68 false accusations: still fewer than v1's 110 (v1 reads no performance, so it does not
change), but about two fifths of the drop disappears. By stated age, false accusations are
lower than v1's in every band (12 against 15, 20 against 22, 32 against 69, 6 against 8).
Before football skills the two youngest bands were **higher than v1's** (19 and 25), and v2
caught 95 with 82. Read the true effect as somewhere between the two worlds: real
performance mixes body and years of play, and the generator can only show the two extremes.

```bash
python -m ml.run_eval --seed-sweep 101 202 303                                       # calibration
python -m ml.run_eval --seed-sweep 20260827 7 99 404 555 $(seq 1000 1014)           # reported
python -m ml.run_eval --seed-sweep 20260827 7 99 404 555 $(seq 1000 1014) --performance-follows-maturity
python -m ml.run_age_bands                                  # v1 against v2, by stated age and birth quarter
python -m ml.run_age_bands --performance-follows-maturity   # the same in the what-if
```

### Age misrepresentation: isolation forest ties v1, and v2 beats both

The forest is fitted on growth features of the same eligible players as the rule, with no
labels and no prevalence given to it (`contamination="auto"`), and it flags only anomalies in
the direction age fraud points: big for the stated age and no longer growing. An isolation
forest also isolates small, fast-growing children, who are late bloomers, and calling them
frauds is the worst mistake this platform could make; `test_challengers.py` guards it.

Counts pooled over 20 seeds, same 180 planted cases for both:

| | caught | false accusations | precision | recall | F1 |
| --- | --- | --- | --- | --- | --- |
| rule (v1, growth only) | 83 | 110 | 0.430 | 0.461 | 0.445 |
| isolation forest | **95** | 147 | 0.393 | **0.528** | 0.450 |
| rule (v2, growth and performance) | **104** | **36** | **0.743** | **0.578** | **0.650** |

Against v1 the F1 scores are a tie. The forest catches 12 more cases than v1 at the cost of 37 more
false accusations (39 when measured, 151 against 112, before result tampering was scored apart,
as above). For a flag that accuses a child of lying about their age, a false accusation
costs more than a miss, so the rule stayed. v2 now catches more cases than the forest (104 against 95) with a
quarter of its false accusations. The comparison is not quite even: the forest sees growth
features only. Giving it the output score too is the fair next round. The forest shows no relative age bias either (false
positive rate 3.2% to 4.7% across quarters, p = 0.29; 3.3% to 4.7%, p = 0.38, when measured
before result tampering).

**Both got much worse with growth timing, and the reason matters.** Before it the rule made 57
false accusations over these 20 seeds and caught 92 cases (F1 0.559); the forest 102 and 112
(0.569). An early-maturing boy is big for his age and has finished his spurt, which is what an
older boy under a younger birth date looks like, and until 2026-10-16 the synthetic data had no
early maturers. Real academies do. Performance evidence (v2, above) is the answer that worked,
with the caveats in that section.

### Late bloomers by growth timing: the rule stays

```bash
python -m ml.challengers.tempo_fit --seed-sweep 101 202 303            # calibration
python -m ml.challengers.tempo_fit --seed-sweep 20260827 7 99 404 555   # reported
```

Of the 18 late bloomers v1 missed on the calibration seeds, 17 were missed because they were
**not short**: a late-maturing boy with tall parents looks ordinary at 13. What sets him apart
is timing, so `challengers/tempo_fit.py` estimates it the way growth research does (SITAR: size,
tempo, velocity). Each child's readings are fitted to the dataset's own median growth curve,
shifted in time by `tau` and scaled in size by `A`, with weak priors on both because over a
short series a small child on time and a big child running late draw the same points. A fitted
`tau` of 0.8 years or more is a flag. Standard library only. Tuned on seeds 101, 202 and 303
only; the module docstring records every step, including the two versions that did worse.

| reported seeds, settings frozen | mean F1 | caught | false alarms | missed |
| --- | --- | --- | --- | --- |
| **v1 rule** | **0.567** | 36 | **21** | 34 |
| timing fit | 0.477 | **44** | 69 | **26** |
| v1 or a timing flag of 1.8+ years | 0.554 | 39 | 31 | 31 |
| v1 or a SITAR timing flag of 1.4+ years (2026-10-25) | 0.549 | 39 | 33 | 31 |
| SITAR timing fit alone, 1.4+ years | 0.346 | 19 | 20 | 51 |

The timing fit finds more late bloomers and accuses three times as many other children, so
**v1 stays**. The likeliest reason is the reference curve: it is cross-sectional, a median of
children caught at different points in their spurts, and so flatter than any one child's.
Fitted against it, the planted late bloomers (delayed 1.3 to 2.6 years) came out at a median of
0.85. Real SITAR fits the curve and the shifts together, and has more years per child than the
14 to 40 months the synthetic data follows. Both are where to start if this is picked up again.

**Picked up again on 2026-10-25, and it lost again** (`challengers/sitar.py`). This one fits the
curve and every child's shift and size together, re-estimating the curve from everyone's
aligned readings until it settles, as SITAR proper does. Its threshold was chosen on seeds 101,
202 and 303 (best there: v1 or a fitted delay of 1.4+ years, 0.585 against v1's 0.557, the best
of eight thresholds) and committed before the reported seeds were run once. Reported, it adds 3
late bloomers and 12 false alarms, and v1 stays.

The finding worth keeping: the joint curve moved the planted late bloomers' fitted delay only
from about 0.85 years to about 1.05 (0.95 to 1.12 by seed), against true delays of 1.3 to 2.6.
The curve was not what held it back. Over 14 to 40 months of readings per child, the prior that
keeps a small child on time from reading as a big child running late pulls every timing estimate
toward zero. That held even though the generator grows children exactly as SITAR assumes (a
size factor and a time shift of one curve), so this was the method's best case; real children,
whose curves also differ in shape, would do no better. **Timing needs more years of readings per
child, not a cleverer fit over the same short records.** That is a practical recommendation as
much as a modelling one: measure at intake and keep measuring.

    python -m ml.challengers.sitar --seed-sweep 101 202 303 --thresholds 0.6 0.8 1.0 1.2 1.4 1.6 1.8 2.0
    python -m ml.challengers.sitar --seed-sweep 20260827 7 99 404 555

### Reviewers' decisions as training data: no gain at this scale (2026-11-11)

```bash
python -m ml.run_feedback_eval
```

Every decision on the integrity board is a labelled example: this player, these features, and
whether the flag was right. The question was whether those labels make the next round of flags
better, for the two weakest detectors. `ml/feedback.py` fits a logistic regression on the
decided cases (the rules' own features, standardised; `C=1`, no class weights, keep a flag at
an even chance or better, all fixed before the first run) and uses it two ways:

- **filter**: candidates are the v1 rule's flags, and the model drops the ones it expects a
  reviewer to dismiss. It can raise precision and can only lose recall.
- **wider net**: the rule's gates are loosened (`NET_LEVELS`), reviewers see more players, and
  the model picks among them. This is the only way decisions could recover a missed child.

Reviewers are simulated from the answer key, deciding the candidates raised on the calibration
seeds 101, 202 and 303 (as last season's decisions); the model is scored on the five reported
seeds (this season). Which net level to use was chosen on the calibration seeds only, by
fitting on two and scoring the third in turn: level 0 (no wider net) for both detectors. (Before
football skills were added to the generator it was level 1 for late bloomers: the wider net
then scored 0.538 with a perfect reviewer and 0.527 with one decision in ten wrong.)

| late bloomer, reported seeds | F1 | precision | recall | caught | false flags | reviewed per seed |
| --- | --- | --- | --- | --- | --- | --- |
| **v1 rule** | **0.567** | 0.632 | 0.514 | 36 of 70 | 21 | 11.4 |
| filter, perfect reviewer (43 decisions) | 0.518 | **0.707** | 0.414 | 29 | 12 | 11.4 |
| filter, 1 decision in 10 wrong | 0.495 | | | | | 11.4 |

| age misrepresentation, reported seeds | F1 | precision | recall | caught | false accusations |
| --- | --- | --- | --- | --- | --- |
| **v1 rule** | **0.581** | 0.676 | 0.511 | 23 of 45 | 11 |
| filter, perfect reviewer (20 decisions) | 0.563 | **0.800** | 0.444 | 20 | 5 |
| filter, 1 decision in 10 wrong | 0.527 | | | | |

(The age rule's 0.581 is this harness's own run of the unchanged rule on the five reported
seeds; the section above reports it over 20 seeds.) A reviewer who errs is drawn five times,
because with a few dozen decisions which ones go wrong moves the result: late-bloomer filter
0.420 to 0.541, age fraud 0.474 to 0.563 (before football skills: 0.439 to 0.556, wider net 0.478
to 0.565, age fraud 0.429 to 0.548). That spread was added after
the first run, in which a single erring reviewer beat the perfect one (0.548 against 0.478 on
age fraud), a sign of noise, not of a better reviewer. Nothing else changed between the runs.

**What it shows.** Decisions did not improve either detector. For late bloomers the filter
traded recall for precision: 9 fewer false flags, but 7 fewer late bloomers found, and for
this detector a missed child is the costlier error. For age fraud it removed 6 false
accusations and 3 real catches, a better trade, but F1 still fell. More decisions did not lift
it above the rule either: with 25%, 50% and all of the calibration decisions the late-bloomer
filter scored 0.322, 0.438 and 0.518, against the rule's 0.567. The reason is visible in the
counts: three seasons of reviewing give 43 late-bloomer and 20 age-fraud decisions, and the v1 thresholds were tuned on
the same three datasets with **every** player labelled, which is far more than any reviewer
sees. A fitted combination of the same features, taught by fewer and one-sided labels, has
nothing to add.

One row is worth recording and **not** acting on (measured before football skills): the wider
late-bloomer net with no learner at all scored 0.603 on the reported seeds (51 caught, 48 false flags, 20 cases to review a
season instead of 11). The calibration seeds, where thresholds are chosen, preferred v1's
gates. Adopting the looser gates because of this row would be tuning on the reported seeds, so
v1 stays. It does say the v1 gates are near a flat optimum, where recall can be bought for
precision almost one for one.

So the "system that learns from its reviewers" is not a claim this project can make yet. What
the decisions are good for today is the other half of the loop: each one, with its reason, is
a label on real data, and on a real deployment those labels are what would measure the
detectors (`export_db.py` and "What this means for a backtest on real data", below). The
learner is kept, tested and runnable, and is not wired into `write_flags.py`.

### Learned detectors: gradient boosting beats both rules, partly by learning where the generator plants cases (2026-11-21, ablation 2026-11-22, refitted 2026-11-29)

> **Refitted on the generator with football skills (2026-11-29).** #134 changed the generator
> ("Football skill in the generator" above), so both models and the ablation were refitted and
> their thresholds chosen again, with the same protocol and no setting changed. "What the new
> generator changed", near the end of this section, has the numbers before and after. The one
> that changes a conclusion: for age misrepresentation, boosting without stated age used to make
> more false accusations than the rule, and now makes fewer. Named as a candidate and run once on
> seeds never used, though, it met neither of its criteria ("The named candidate", below).

```bash
python -m ml.challengers.learned calibrate    # fit on seeds 2000 to 2049, thresholds on 101, 202, 303
python -m ml.challengers.learned calibrate --drop stated_age   # the same models without stated age
python -m ml.challengers.learned report       # the 20 reported seeds, both thresholds files
python -m ml.challengers.learned report --performance-follows-maturity
python -m ml.challengers.learned explain      # what drives each model, on the calibration seeds
python -m ml.challengers.learned confirm      # the named candidate, once, on seeds 4001 to 4020
python -m ml.challengers.learned confirm --performance-follows-maturity
```

**Question.** Does a model trained on the rules' own features, with the generator's answer key
as labels, beat the late-bloomer rule and the v2 age-misrepresentation rule on the reported
seeds, without flagging more children who are not cases?

**Method** (`ml/challengers/learned.py`; its docstring has every setting).

- Inputs: the numbers `ml/detectors/features.py` already computes for the rules (stated age;
  height z mean, last and lowest; growth velocity over the whole record and the last 400 days;
  velocity z; maturity mismatch; output z; number of readings), with a 0/1 column for each value
  that can be missing. Nothing from the answer key, and not gender, because every z score is
  already taken within gender. Gender is used afterwards, to break the results down.
- Who is judged: exactly the players each rule could judge (its age range, its minimum number of
  readings). For age misrepresentation the other two fraud subtypes are left out of training and
  scoring, as the harness leaves them out of the rule's subtype score.
- Models: logistic regression (standardised, `C=1`) and XGBoost (300 trees of depth 3, learning
  rate 0.05), both weighting the planted cases up to balance the classes.
- Split by dataset, never by player: trained on 50 datasets from seeds 2000 to 2049; the decision
  threshold chosen on 101, 202 and 303, which are not trained on, so the threshold is not chosen
  on the model's own training players; reported once on the 20 seeds below.
- Two thresholds per model, both chosen on the calibration seeds from 0.05 to 0.95 in steps of
  0.05: the best F1 ("best F1"), and the best F1 among thresholds that flag no more non-cases
  than the rule did on the same seeds ("no more flags"). The second is the operating point the
  replacement question is asked at.
- The settings were committed first, then the thresholds (`ml/challengers/learned_thresholds.json`),
  both before any reported seed was run. The refit kept that order: the new thresholds were
  committed and pushed before any reported seed was run on the new generator. `report` refits
  the models and refuses to run unless they reproduce the calibration counts in that file. Run
  twice on the same machine, it gave identical counts; on another operating system see
  "Reproduce" below.
- The refit's first report run showed a mistake in the report's "won / lost / tied" column, and
  the second is after its fix. Datasets were compared on F1 as floats, and two equal F1s can
  differ in their last digit: on seed 1000 the rule's 6 caught, 3 false and 3 missed and the
  model's 5, 1 and 4 are both exactly 2/3, and the tie was counted as a win. F1 is now compared
  as a fraction. That changed this column in 4 of the 32 model rows of the two reports and
  nothing else in them, all for age misrepresentation: gradient boosting "no more flags" (16 / 2
  / 2 became 15 / 2 / 3, and 19 / 1 / 0 became 18 / 1 / 1 in the what-if) and both logistic
  regression rows (11 / 9 / 0 became 10 / 8 / 2, and 8 / 11 / 1 became 6 / 11 / 3). One row
  published before the refit was wrong too: logistic regression at best F1 for age
  misrepresentation was 11 / 8 / 1, not 11 / 9 / 0. The thresholds are chosen with a different
  formula, a single division, which does not have the problem.

**Results.** Counts pooled over the 20 reported seeds (20260827, 7, 99, 404, 555 and 1000 to
1014). Intervals are 95%, on the paired difference from the rule, resampling whole datasets
(2,000 draws). Datasets won, lost and tied compare F1 per dataset.

Late bloomer, 280 planted cases:

| | caught | false flags | precision | recall | F1 | datasets won / lost / tied | F1 gain | false flags gained |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v1 rule | 121 | 101 | 0.545 | 0.432 | 0.482 | | | |
| logistic regression, no more flags (0.85) | 125 | 70 | 0.641 | 0.446 | 0.526 | 14 / 4 / 2 | +0.006 to +0.081 | -44 to -18 |
| logistic regression, best F1 (0.80) | 146 | 108 | 0.575 | 0.521 | 0.547 | 13 / 6 / 1 | +0.019 to +0.114 | -11 to +26 |
| **gradient boosting, 0.85 at both points** | **139** | **51** | 0.732 | 0.496 | **0.591** | 16 / 4 / 0 | +0.053 to +0.163 | -73 to -30 |

Age misrepresentation, 180 planted cases:

| | caught | false accusations | precision | recall | F1 | datasets won / lost / tied | F1 gain | false accusations gained |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v2 rule | 104 | 36 | 0.743 | 0.578 | 0.650 | | | |
| logistic regression, no more flags (0.95) | 87 | 11 | 0.888 | 0.483 | 0.626 | 6 / 11 / 3 | -0.065 to +0.014 | -34 to -16 |
| logistic regression, best F1 (0.70) | 144 | 118 | 0.550 | 0.800 | 0.652 | 10 / 8 / 2 | -0.037 to +0.041 | +67 to +97 |
| **gradient boosting, no more flags (0.90)** | **122** | **17** | 0.878 | 0.678 | **0.765** | 15 / 2 / 3 | +0.068 to +0.163 | -29 to -10 |
| gradient boosting, best F1 (0.70) | 142 | 50 | 0.740 | 0.789 | 0.763 | 16 / 4 / 0 | +0.066 to +0.160 | +2 to +26 |

Where gradient boosting ("no more flags") lost to the rule: for late bloomers on seeds 404
(0.636 against 0.750), 1004, 1010 and 1013, and on one dataset (1004) it flagged more non-cases
than the rule; for age misrepresentation on 1009 (0.667 against 0.714) and 1012 (0.667 against
0.706), tied on 1000, 1004 and 1011, and it made more false accusations than the rule on 2 of
the 20 datasets (555 and 1009). The logistic regression's "no more flags" threshold for age
misrepresentation is 0.95, the top of the grid: the cap on false accusations would have accepted
a higher one if the grid had offered it, so that row may understate the logistic model slightly.

The intervals hold the thresholds fixed. They leave out the uncertainty of choosing a threshold
on three calibration datasets, so the real uncertainty of the gain is somewhat wider.

The rule rows are the harness's own: late bloomer averages F1 0.479 per dataset, and the age
rule catches 104 with 36 false accusations (F1 0.650), as published above.

The what-if world (`--performance-follows-maturity`), same models and same thresholds:

| | caught | false flags | F1 | datasets won / lost / tied | F1 gain | false flags gained |
| --- | --- | --- | --- | --- | --- | --- |
| late bloomer, v1 rule | 121 | 101 | 0.482 | | | |
| late bloomer, gradient boosting, no more flags | 141 | 51 | 0.597 | 16 / 4 / 0 | +0.061 to +0.170 | -72 to -31 |
| age, v2 rule | 103 | 68 | 0.587 | | | |
| age, gradient boosting, no more flags | 123 | 37 | 0.724 | 18 / 1 / 1 | +0.096 to +0.180 | -43 to -20 |

The late-bloomer rule reads no performance, so it does not change; the model reads output z,
which hardly moves it.

By stated age (at the dataset's reference date) and by gender, caught of planted, then false
flags. Bold is worse than the rule in the same world:

| late bloomer | 11 to 13 | 13 to 15 | 15 to 17 | 17+ | female | male |
| --- | --- | --- | --- | --- | --- | --- |
| v1 rule | 33/69, 50 | 50/109, 34 | 38/102, 16 | 0/0, 1 | 5/20, 5 | 116/260, 96 |
| gradient boosting, no more flags | **24/69**, 19 | 58/109, 23 | 57/102, 9 | 0/0, 0 | 6/20, 5 | 133/260, 46 |
| the same, what-if | **24/69**, 19 | 60/109, 23 | 57/102, 9 | 0/0, 0 | 6/20, 5 | 135/260, 46 |

| age misrepresentation | 11 to 13 | 13 to 15 | 15 to 17 | 17+ | female | male |
| --- | --- | --- | --- | --- | --- | --- |
| v2 rule | 34/60, 4 | 48/71, 7 | 15/28, 21 | 7/20, 4 | 2/12, 2 | 102/168, 34 |
| gradient boosting, no more flags | 45/60, 3 | 58/71, **10** | **10/28**, 3 | 9/20, 1 | 4/12, **3** | 118/168, 14 |
| v2 rule, what-if | 32/60, 12 | 53/71, 19 | 12/28, 31 | 6/20, 6 | 2/12, 1 | 101/168, 67 |
| gradient boosting, no more flags, what-if | 45/60, **13** | 61/71, 19 | **9/28**, 4 | 8/20, 1 | 4/12, **3** | 119/168, 34 |

One planted age cheat is under 11 at the reference date; neither catches that case.

Relative age (`ml/evaluation/fairness.py`, pooled): the rules show no difference in false flags
by birth quarter (late bloomer p = 0.93, age p = 0.50). For late bloomers gradient boosting does
(p = 0.008; 0.047 in the what-if world), because it cuts false flags much less for children born
in October to December: 0.7% to 1.1% of non-cases flagged in the first three quarters, 2.3% in
the last (the rule: 2.3% to 2.8% in every quarter). For age misrepresentation it no longer
differs detectably (p = 0.067, 0.36 in the what-if; it was 0.024 on the previous generator), at
0.0% to 0.7% a quarter against the rule's 0.7% to 1.2%. Logistic regression's "no more flags"
row for age misrepresentation does differ (p = 0.015, from 0.0% for the oldest to 0.7% for the
youngest, whom the rule also flags at 0.7%), though not in the what-if world (p = 0.14). For
gradient boosting no quarter is flagged more often than under the rule; the youngest-born gain
least, for late bloomers. Read these as a signal to watch, not a finding: the two reports run 36
of these tests (nine rows, two detectors, two worlds), and at p < 0.05 one or two would come out
"different" by chance alone. The late-bloomer one was there before the refit too (p = 0.022),
but that is not a second piece of evidence: the children's heights, growth and birth dates are
the same on both generators.

**What drives the models** (`explain`: permutation importance on the calibration seeds, and the
logistic regression's weights per standard deviation of each input).

- Logistic regression, late bloomer: recent growth (+1.66) and the lowest height z (-1.50) push
  towards a flag, and growth *relative to the age group* (velocity z, -1.91) pushes against it
  once raw growth is known. Together that is the rule's own idea, weighted: fast growth at an
  age when the age group has slowed down.
- Logistic regression, age misrepresentation: height for the stated age (+2.49), output (+1.59;
  +1.24 on the previous generator, where skill did not grow with age) and maturity mismatch
  (+0.76), the v2 rule's two lines of evidence.
- Gradient boosting leans on stated age in both: it is the second most important input for late
  bloomers (0.22, after the lowest height z at 0.25 and beside whole-record growth) and for age
  misrepresentation (0.17, after output at 0.33). Every z score is already taken within stated
  age, so what stated age adds is mostly where the generator plants cases: late bloomers only at
  recorded ages 11.5 to 17 (the rule judges 11 to 18.5), age cheats from true ages 14 to 21
  shifted down by 1.4 to 3.2 years. A real academy would not have that. The ablation below
  measures how much of the result it is.

**The stated-age ablation** (asked for in review). Both models refitted without `stated_age`,
nothing else changed: same settings, seeds and threshold rule, thresholds chosen on the
calibration seeds (`ml/challengers/learned_thresholds_no_stated_age.json`) and committed and
pushed before the reported seeds were run, the first time and again for the refit. Gradient
boosting at its "no more flags" threshold, which is what the result above rests on:

| | caught | false flags | F1 | datasets won / lost / tied | F1 gain | false flags gained |
| --- | --- | --- | --- | --- | --- | --- |
| late bloomer, v1 rule | 121 | 101 | 0.482 | | | |
| late bloomer, boosting with stated age (0.85) | 139 | 51 | 0.591 | 16 / 4 / 0 | +0.053 to +0.163 | -73 to -30 |
| **late bloomer, boosting without stated age (0.80)** | **136** | **80** | **0.548** | 14 / 4 / 2 | +0.012 to +0.119 | -41 to -3 |
| age, v2 rule | 104 | 36 | 0.650 | | | |
| age, boosting with stated age (0.90) | 122 | 17 | 0.765 | 15 / 2 / 3 | +0.068 to +0.163 | -29 to -10 |
| **age, boosting without stated age (0.90)** | **109** | **20** | **0.706** | 16 / 3 / 1 | +0.012 to +0.093 | -24 to -7 |
| *what-if:* late bloomer, boosting without stated age | 134 | 82 | 0.540 | 14 / 5 / 1 | +0.008 to +0.112 | -42 to +0 |
| *what-if:* age, v2 rule | 103 | 68 | 0.587 | | | |
| *what-if:* age, boosting without stated age | 112 | 40 | 0.675 | 16 / 3 / 1 | +0.047 to +0.126 | -41 to -16 |

By stated age and gender, caught of planted, then false flags, bold where worse than the rule:

| | 11 to 13 | 13 to 15 | 15 to 17 | 17+ | female | male |
| --- | --- | --- | --- | --- | --- | --- |
| late bloomer, v1 rule | 33/69, 50 | 50/109, 34 | 38/102, 16 | 0/0, 1 | 5/20, 5 | 116/260, 96 |
| late bloomer, boosting without stated age | **31/69**, 29 | 59/109, **35** | 46/102, 16 | 0/0, 0 | 9/20, 5 | 127/260, 75 |
| age, v2 rule | 34/60, 4 | 48/71, 7 | 15/28, 21 | 7/20, 4 | 2/12, 2 | 102/168, 34 |
| age, boosting without stated age | 42/60, 2 | **47/71**, 6 | **12/28**, 9 | 8/20, 3 | 3/12, **4** | 106/168, 16 |
| *what-if:* age, v2 rule | 32/60, 12 | 53/71, 19 | 12/28, 31 | 6/20, 6 | 2/12, 1 | 101/168, 67 |
| *what-if:* age, boosting without stated age | 41/60, 11 | **52/71**, 16 | 14/28, 10 | **5/20**, 3 | 3/12, **3** | 109/168, 37 |

Logistic regression gives stated age almost no weight (+0.23 per standard deviation for late
bloomers, -0.15 for age misrepresentation). Without it, its late-bloomer row moves by a few cases
("no more flags": 126 caught with 76 false flags, against 125 and 70). Its age row moves more
(102 and 36, against 87 and 11) because of the threshold, not the input: under this cap the
calibration seeds choose 0.90 without stated age and 0.95 with it.

What the ablation says:

- **Both detectors: part of the gain is stated age.** Without it, boosting keeps 61% of its F1
  gain over the rule for late bloomers (+0.066 of +0.109) and 48% for age misrepresentation
  (+0.056 of +0.115); in the what-if world 50% and 64%.
- **Age misrepresentation: what survives is now fewer false accusations.** Without stated age,
  boosting catches 109 cheats against the rule's 104 with 20 false accusations against 36 (95%
  interval on the difference -24 to -7; -41 to -16 in the what-if world). On the previous
  generator the same ablation made *more* (73 against 48), and this section concluded that the
  whole improvement in accusations was stated age. That conclusion does not hold on the new
  generator. "What the new generator changed" says what the difference can and cannot be put
  down to.
- It is not better everywhere: at 15 to 17 it catches 12 of 28 cheats against the rule's 15, and
  at 13 to 15 47 of 71 against 48. It accuses 4 girls against the rule's 2 (3 against 1 in the
  what-if world); 12 of the planted cheats are girls.
- **Late bloomers: as before, a smaller and less certain gain.** 136 caught against 121 with 80
  false flags against 101. The interval on the false flags is -41 to -3, and -42 to +0 in the
  what-if world, where it reaches zero. At 11 to 13 it catches 31 of 69 against the rule's 33
  (24 with stated age), so most of that weakness comes from stated age. The birth-quarter
  difference disappears (p = 0.62, against 0.008).
- Without stated age, boosting reads what the rules read (`explain`): for late bloomers the
  lowest height z, whole-record growth and velocity z; for age misrepresentation output, height
  for the stated age and growth.
- So the headline stays: **gradient boosting beats the rules partly by learning where the
  generator plants cases**. About half of the age-misrepresentation gain and 40% of the
  late-bloomer gain go with stated age.

**What the new generator changed.** Same features, models, settings, seeds and threshold rule;
only the data is new. Boosting at its "no more flags" threshold:

| | generator before #134 | generator now |
| --- | --- | --- |
| late bloomer, v1 rule: caught, false flags, F1 | 121, 101, 0.482 | 121, 101, 0.482 |
| late bloomer, boosting | 140, 50, 0.596 (0.85) | 139, 51, 0.591 (0.85) |
| late bloomer, boosting without stated age | 135, 81, 0.544 (0.80) | 136, 80, 0.548 (0.80) |
| age, v2 rule | 94, 48, 0.584 | 104, 36, 0.650 |
| age, boosting | 119, 29, 0.726 (0.85) | 122, 17, 0.765 (0.90) |
| **age, boosting without stated age** | 131, **73**, 0.682 (0.75) | 109, **20**, 0.706 (0.90) |
| age, false accusations at 13 to 15: rule, boosting, boosting without stated age | 9, 16, 17 | 7, 10, 6 |
| F1 gain kept without stated age: late bloomer, age | 55%, 69% | 61%, 48% |

- **Nothing but the generator changed.** As a control, `calibrate` on the generator before #134
  (commit 0850593), on the same machine with the same libraries, reproduces the thresholds file
  committed then exactly, every count in it.
- Late bloomers hardly move: heights, maturity and the planted cases are the same, and the
  models barely read output for them.
- For age misrepresentation, part of it is the data. Skill now grows with age, so age cheats,
  who are older, play like older players, and output is better evidence of true age: the rule
  itself improved (94 to 104 caught, 48 to 36 false accusations), and so did both boosting models
  on false accusations.
- **Part of it is the operating point, and the two are not separated here.** On the calibration
  seeds, boosting without stated age has its best F1 at 0.90, flagging 4 non-cases there; at its
  old threshold, 0.75, it flags 7. The rule now makes 5 false accusations there instead of 2,
  and "no more flags" allows as many as the rule makes. Under the old allowance of 2 the same
  models without stated age would have been given 0.95, not 0.90; no choice with stated age
  would have changed. That choice rests on 27 planted cheats, and the intervals do not include
  its uncertainty. Separating the two would mean scoring the reported seeds at thresholds that
  were never frozen, so it was not done.
- Without stated age a smaller share of the age-misrepresentation F1 gain survives than before
  (48%, against 69%). What changed is the kind of error: far fewer children wrongly accused (20,
  against 73) and fewer cheats caught (109, against 131).

**What it means.**

- By the rule in the team plan, a model replaces a rule only if it wins on the reported seeds
  without more false accusations. Gradient boosting at its "no more flags" threshold does that
  for both detectors, in both worlds, and the 95% intervals on both differences exclude zero.
  Without stated age (the ablation) it now does so for both detectors too, with a smaller gain;
  only the late-bloomer false flags in the what-if world have an interval that reaches zero (-42
  to +0). On the previous generator the age-misrepresentation ablation failed that rule.
- Logistic regression is a small late-bloomer gain and no age-misrepresentation gain. At "best
  F1" both models buy recall with many more false flags, which this project does not accept for
  an accusation.
- Three findings say the swap should not be automatic, and they concern the children this
  platform exists for:
  1. Age misrepresentation at 13 to 15: with stated age, 10 false accusations against the
     rule's 7, and in the what-if world 32 against 31 across 11 to 15. The whole reduction is
     above 15 (4 against 25; below 15 it makes 13 against 11), and at 15 to 17 it also catches
     fewer cheats (10 of 28 against 15). Without stated age there are 6 at 13 to 15, and no age
     band has more than the rule in either world.
  2. Late bloomers aged 11 to 13: 24 of 69 caught against the rule's 33 (31 without stated
     age). The gain is in older late bloomers.
  3. The youngest-born gain least from the fewer late-bloomer false flags (above). Girls are
     falsely accused 3 times with stated age and 4 without it, against the rule's 2; 12 of the
     age cheats over 20 datasets are girls, too few to read more into.
- Recorded result: gradient boosting beats both rules overall, partly by learning where the
  generator plants cases, and is worse than them for younger children in the places listed.
  Without stated age a smaller gain survives for both detectors.
- **It still does not go into the app.** The condition set on 2026-11-22 was that it must not
  falsely accuse more 13 to 15 year olds of lying about their age than the rule does. The full
  model still does (10 against 7). **The model without stated age now meets that condition (6
  against 7) on the reported seeds, but it was built to explain the full model, not as a
  candidate.** So it was named as one in advance and run once on seeds never used, and there it
  did not meet the condition (7 against 5) or beat the rule (below). The rules stay, and this
  section is the measured alternative.

**The named candidate, on seeds never used** (asked for in review of #135, 2026-12-05). On the
reported seeds the model without stated age met the condition for revisiting a model, but it was
the ablation, and choosing it from that table would have been choosing on the reported seeds. So
it was named first, in `ml/challengers/learned_candidate.json`: age misrepresentation, boosting
without stated age, "no more flags" at its frozen 0.90; the seeds it is judged on, 4001 to 4020,
which nothing else uses; and two criteria, judged by `verdict` in `ml/challengers/learned.py`.
All of it was committed and pushed before any of those seeds was generated. Before naming it,
`calibrate` on that day's main reproduced both thresholds files exactly. Then `confirm` ran once
in each world, 180 planted cheats each:

| | caught | false accusations | F1 | datasets won / lost / tied | F1 gain | false accusations gained | false accusations at 13 to 15 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v2 rule | 102 | 31 | 0.652 | | | | 5 |
| **candidate** (boosting without stated age, 0.90) | 95 | 21 | 0.642 | 6 / 11 / 3 | -0.053 to +0.035 | -18 to -2 | 7 |
| *what-if:* v2 rule | 96 | 64 | 0.565 | | | | 23 |
| *what-if:* candidate | 84 | 44 | 0.545 | 9 / 8 / 3 | -0.068 to +0.024 | -35 to -6 | 24 |

| criterion, as named | ordinary world | what-if |
| --- | --- | --- |
| no more false accusations at 13 to 15 than the rule | **not met** (7 against the rule's 5) | **not met** (24 against the rule's 23) |
| a higher F1 than the rule and no more false accusations | **not met** (F1 0.642 against 0.652; 21 false accusations against 31) | **not met** (F1 0.545 against 0.565; 44 false accusations against 64) |

By stated age and gender, caught of planted, then false accusations:

| | 11 to 13 | 13 to 15 | 15 to 17 | 17+ | female | male |
| --- | --- | --- | --- | --- | --- | --- |
| v2 rule | 36/62, 4 | 42/68, 5 | 19/25, 19 | 5/25, 3 | 0/9, 2 | 102/171, 29 |
| candidate | 37/62, 2 | 40/68, 7 | 12/25, 11 | 6/25, 1 | 1/9, 2 | 94/171, 19 |
| *what-if:* v2 rule | 36/62, 8 | 41/68, 23 | 17/25, 32 | 2/25, 1 | 1/9, 1 | 95/171, 63 |
| *what-if:* candidate | 39/62, 8 | 33/68, 24 | 9/25, 11 | 3/25, 1 | 1/9, 1 | 83/171, 43 |

Relative age (`ml/evaluation/fairness.py`, pooled), the share of honest children falsely accused
in each birth quarter:

| false accusation rate by birth quarter | Jan to Mar (oldest) | Apr to Jun | Jul to Sep | Oct to Dec (youngest) | difference by quarter |
| --- | --- | --- | --- | --- | --- |
| v2 rule | 0.4% | 0.4% | 1.2% | 1.2% | p = 0.067 |
| candidate | 0.3% | 0.3% | 1.0% | 0.6% | p = 0.174 |
| *what-if:* v2 rule | 1.7% | 1.5% | 1.4% | 2.0% | p = 0.749 |
| *what-if:* candidate | 1.1% | 0.7% | 1.4% | 1.3% | p = 0.534 |

Neither the rule nor the candidate differs detectably by birth quarter, in either world.

What it says:

- **The result on the reported seeds did not hold up.** There, this model met the condition (6
  false accusations at 13 to 15 against 7) with a higher F1 than the rule (0.706 against 0.650).
  On new seeds it meets neither criterion, in either world. Naming it first is what shows this.
- What did hold is fewer false accusations in total: 21 against 31 (interval -18 to -2), and 44
  against 64 in the what-if world (-35 to -6); 8 of the 10 fewer are at 15 to 17 (11 against
  19). It pays in cheats caught (95 against 102; 12 of 25 at 15 to 17 against 19), so its F1 is
  no better (gain -0.053 to +0.035) and it lost 11 of the 20 datasets to the rule.
- At 13 to 15 the two differ by one or two accusations either way (7 against 5 here, 6 against
  7 on the reported seeds), over 20 datasets: counts this small do not tell the two apart.
- So it is not proposed, and the rules stay. The candidate file is kept as it was committed.

**Limits.**

- Synthetic data. The model learns the generator's world; on real children it could do better or
  worse. The what-if world tests one assumption (performance following maturity), not all of them.
- A supervised model needs labelled cases. A deployment has none until reviewers decide flags
  (see "Reviewers' decisions as training data"), so today it can only be trained on synthetic
  children.
- The ablation removes one route to the planting ranges, not every one: an input such as
  growth velocity also differs with age, so some of where cases are planted may still be
  learned through it. What survives the ablation is an upper bound on what would carry over to
  real children, not a measurement of it.
- The age-misrepresentation gain that survives without stated age rests mostly on output
  (0.41 in `explain`, then height for the stated age at 0.20). That output shows
  true age is what the new generator assumes (skill grows with age, #134), not something
  measured on real children.
- Small groups: 20 girls among the late bloomers and 12 among the age cheats; a single dataset's
  age-band counts are in single digits.
- The scores are not calibrated probabilities (the classes are weighted), so a flag shows the
  score and the threshold, never a "chance".

**Reproduce.** The four commands at the top of this section, from the repository root, with
`ml/requirements.txt` installed. `calibrate` takes about two minutes and `report` and `explain`
about three each, most of it generating datasets.

The numbers above were produced on Windows (Python 3.12, scikit-learn 1.5.2, xgboost 3.0.5),
where the commands reproduce every count.

**Linux has not been measured again since the refit.** This paragraph is about the models fitted
before #134 (2026-11-22), and "here" in it means their Windows counts. On Linux (Python 3.11 with
the same library versions, as in CI) the logistic regression reproduces exactly, but XGBoost
builds slightly different trees: its calibration counts differ at 17 (late bloomer) and 15 (age)
of the 19 thresholds, each by a few players, so `report` refuses to run unless given
`--allow-refit-difference`, and then says so at the top of its output. With it, on the same
frozen thresholds, the reported counts move by a few players and no conclusion changes:
gradient boosting "no more flags" catches 139 late bloomers with 48 false flags (140 and 50
here) and 118 age cheats with 26 false accusations (119 and 29 here), and it is still worse than
the rules where this section says it is: 14 false accusations at 13 to 15 against the rule's 9,
26 of 69 late bloomers caught at 11 to 13 against 33, and 5 girls accused against 2.
`tree_method="exact"` in place of `"hist"` was tried (asked for in review): Linux still builds
different trees (16 and 14 of the 19 calibration counts differ, against 17 and 15), so the
committed settings stay. The ablation's rows were produced and are reproduced the same way, on
Windows; they were not measured on Linux.

### What this says

Neither method was a wasted experiment, and neither is a free win. The more complex forecaster
earns its place where the simple one is known to struggle (few children to learn from, late
spurts), and the unsupervised detector does not beat a well-reasoned rule on the metric that
matters for an accusation. That matches the literature review's conclusion that evaluation
design, not model complexity, is the constraint. Given labels, supervised boosting beats both
detector rules overall, and the same evaluation design shows how much of that is the generator:
without stated age it keeps 61% of the late-bloomer F1 gain and 48% of the age-fraud one
(refitted 2026-11-29; on the generator before football skills, 55% and 69%, and there the
age-fraud model without stated age made more false accusations than the rule). Named as a
candidate and run once on seeds never used, that model met neither of its criteria.

## Table tennis rating

A table tennis win rate says nothing about who the wins were against. Decision 0004
(`docs/decisions/0004-table-tennis-opponent-strength.md`) records the opponent of every match,
and this section grades two ways of turning those matches into a rating. The generator hides
each player's true ability (`table_tennis_ability` in `ground_truth.json`), so the ratings
can be checked against it. That is not possible with real data.

```bash
python -m ml.run_rating_eval                       # the reporting seeds, numbers below
python -m ml.run_rating_eval --tune                # the tuning run, seeds 101, 202, 303 only
python -m ml.run_rating_eval --schedule by-level   # the what-if below
```

The two models, and what they are compared with:

| | uses | code |
| --- | --- | --- |
| **Glicko-2** | who won each match | `rating/glicko2.py`, checked against Glickman's worked example |
| **point rating** | every point, adjusted for the opponent (Bradley-Terry on points, with a prior and a standard error) | `rating/points.py` |
| match win rate, point win rate | every row, any opponent | what the profile shows today |

Every method sees the same matches. A match counts toward a rating only when something more
than the player's own word stands behind it: a non-self-submitted row, or both players
logging it. A claimed win over a strong player is worth faking, so an unconfirmed one does
not move a rating.

### Results, reporting seeds 20260827, 7, 99, 404 and 555 (mean over the five)

Ranking, Spearman correlation with hidden ability, within gender (girls and boys never meet,
so their ratings are separate scales; 54 girls and 121 boys over the five seeds):

| | girls | boys |
| --- | --- | --- |
| **point rating** | **0.907** | **0.893** |
| Glicko-2 | 0.817 | 0.800 |
| point win rate | 0.819 | 0.859 |
| match win rate | 0.749 | 0.815 |

Predicting matches it has not seen (walk-forward, from the seventh month on; lower is better
for Brier and log loss):

| | Brier | log loss | favourite won |
| --- | --- | --- | --- |
| **point rating** | **0.1924** | **0.5642** | **0.701** |
| point win rate | 0.1965 | 0.5769 | 0.688 |
| match win rate | 0.2034 | 0.5928 | 0.690 |
| Glicko-2 | 0.2079 | 0.6078 | 0.693 |
| coin flip | 0.2500 | 0.6931 | |

**The point rating wins, and it is what the profile shows.** It orders players better than
anything else (Spearman 0.09 higher than point win rate for girls, 0.03 for boys) and predicts results
better, though by a modest margin (log loss 0.564 against 0.577). Its range is honest: the
profile shows it only when the range of point share is at most 7 points wide, which covers
171 of 175 players, and for 168 of those 171 (98%) the player's true chance of winning a
point against an average opponent lies inside it. Nominal is about 95%, so the range is
slightly cautious, which is the safe side.

**Glicko-2, the method the decision first chose, loses to the plain point win rate** on both
questions. A match is one bit, won or lost; a match is also about ninety points, and the share
of them won carries far more about a player than the result does. Glicko-2 is also badly
overconfident here: on tuning seed 101, when it gave the favourite 80 to 90%, the favourite
won 68% of the time. The implementation is right (it reproduces the paper's example to two
decimals); the method throws away most of the evidence. It stays in `rating/` as the measured
alternative.

The point rating also learns from matches against opponents who are not on the platform. All
of a gender's outsiders are treated as one stand-in opponent whose strength the fit learns,
rather than assumed to be average. Without them it predicted worse than point win rate on the
tuning seeds (log loss 0.549 against 0.535); with them, better (0.530).

### What if strong players mostly met strong fields?

The generator picks opponents by age and gender, not by level, so a raw rate is fooled only a
little. Real competition is often tiered (divisions, seeded events). The what-if run makes
opponents close in level, with nothing retuned:

| Spearman, by-level schedule | girls | boys |
| --- | --- | --- |
| **point rating** | **0.785** | **0.682** |
| Glicko-2 | 0.728 | 0.588 |
| point win rate | 0.577 | 0.411 |
| match win rate | 0.536 | 0.303 |

When everyone plays their own level, everyone wins about half their matches, and a win rate
says almost nothing (0.30 for boys). Opponent adjustment is what keeps the ranking. Two
results here are unflattering and stay in. First, **no method predicts matches better than a
coin flip** in this world (point rating log loss 0.715 against 0.693): the matches are close
by construction and every method, tuned on the default schedule, is overconfident. Second,
the point rating's range covers the truth for only 123 of 148 shown players (83%), short of
its nominal 95%. Real data will sit somewhere between the two schedules, and which end it is
nearer is unknown until the ITTF and WTT results are ingested.

### Limits

- **Hidden ability does not change over time** in the generator. A junior improves; a rating
  built on two years of matches lags them. Real data will be harder.
- **Girls are about eleven per dataset**, so the girls' column rests on few players.
- **The point model has the generator's shape.** The generator draws points from the ability
  gap and the point rating models points from a strength gap, so it is fitting a model of the
  right family. Real points are not independent coin flips (serve rotation, momentum); the
  model will fit real data less well than this.
- **Settings were tuned on seeds 101, 202 and 303**: Glicko-2 tau 0.5 (no setting tried made
  a difference), point rating prior 0.15, display range 0.07, baseline slopes 3 and 20.

## Pro tier

```bash
python -m ml.run_pro_eval            # the reporting seeds, the numbers below
python -m ml.run_pro_eval --tune     # the grid, on the tuning seeds 101, 202 and 303 only
```

Measured on 2026-10-27 against the synthetic Egyptian Premier League
(`data/pipelines/synthetic/pro_league.py`): 18 clubs of 24 players, three seasons of simulated
matches, with an answer key. The league is built in memory from the seed, so there is no
export to go stale. Code in `ml/pro`; the profile runs the same code
(`apps/api/app/services/pro.py`, `GET /players/{id}/pro-seasons`).

### Breakouts

The answer key: in each season after the first, about 8% of players aged 18 to 23 get a large
jump in quality (planted, 118 cases over the five reporting seeds). The detector is told
nothing about them. It compares each young player's season with their previous one.

**v1** measures a player's share of their team's chances: non-penalty expected goals plus
expected assists (npxG + xA) per 90 minutes, divided by the team's per match, and flags a log
rise of at least 0.11. The **first version**, kept as a comparison, used the bare per-90 rate
plus a little weight on the rise in minutes. The **baseline** flags a young player whose
minutes rose by a quarter of a season or more. Every setting was chosen on seeds 101, 202 and
303:

| Tuning seeds, pooled | F1 |
|---|---|
| v1, team share, threshold 0.11 | 0.833 |
| first version, per 90 rate, threshold 0.15, minutes weight 0.1 | 0.686 |
| minutes only, rise of 0.25 of a season | 0.298 |

The team share was the change that mattered. When a whole club gets better, every player's
per-90 rate rises with it; their share of the team's chances does not.

Reporting seeds 20260827, 7, 99, 404 and 555 (pooled; 95% Wilson intervals):

| | TP | FP | FN | precision | recall | F1 |
|---|---|---|---|---|---|---|
| **v1** | 81 | 45 | 37 | 0.643 [0.56, 0.72] | 0.686 [0.60, 0.76] | **0.664** |
| v1 without the age window | 81 | 107 | 37 | 0.431 [0.36, 0.50] | 0.686 [0.60, 0.76] | 0.529 |
| first version, per 90 rate | 70 | 50 | 48 | 0.583 [0.49, 0.67] | 0.593 [0.50, 0.68] | 0.588 |
| minutes only | 44 | 136 | 74 | 0.244 [0.19, 0.31] | 0.373 [0.29, 0.46] | 0.295 |

What this says, including the parts that are not flattering:

- **v1 beats both comparisons out of sample**, by 0.08 F1 over the first version and more than
  double the minutes-only baseline. The F1 drops from 0.833 on the tuning seeds to 0.664 on the
  reporting seeds, which is the honest number.
- **It swings a lot by seed**: F1 0.826, 0.392, 0.809, 0.471 and 0.857. Seeds 7 and 404 each
  have 18 false alarms. Looking at them (error analysis only; nothing was changed because of
  it): they are ordinary young players growing at the normal yearly rate, often in a season
  where their minutes fell, so their share is measured on fewer minutes and is noisier. A
  minimum on minutes, or a rule that minutes must not fall, is the obvious next thing to try,
  and it must be tried on the tuning seeds, not these.
- **The age window does a lot of the work.** Without it precision falls from 0.64 to 0.43.
  The window is the scouting meaning of a breakout, but it is also exactly where the answer
  key plants them, so on real data the gain from it will be smaller.
- **What v1 cannot see**: 11 of the 118 breakouts came after a season with fewer than 270
  minutes, so there was nothing to compare against, and 1 had fewer than 270 minutes in the
  breakout season itself. Breakouts from the bench are missed by design.

### Finishing against expected goals

A season's non-penalty goals are judged against its npxG: "above" or "below" only outside the
10th to 90th percentile of what an ordinary finisher scores from those chances (a Poisson
range), and no verdict at all below 2.0 npxG. The answer key is each player's true finishing,
planted in the league: about 4% are genuinely better finishers, 4% worse, and the rest
ordinary. Reporting seeds, summed:

| | count | truly better finishers among them |
|---|---|---|
| one season called "above" | 129 | 9 (7%) |
| all seasons pooled, called "above" | 105 | 10 (10%) |

- **One season above expected is nearly always luck.** Of 129 seasons called "above", 9
  belonged to a genuinely better finisher, against about 4% in the population. Pooling three
  seasons helps a little (10%) but not much: 3 seasons of chances is still too few.
- **Real finishers are hard to find from season totals**: of 58 genuinely better finishers
  with enough chances to judge over all their seasons, 10 were called "above".
- **The range is conservative**: ordinary finishers' seasons were called above or below 13% of
  the time (199 of 1,506), less than the 20% a 10th to 90th percentile range implies, because
  goals are whole numbers.

So the screen says "above expected" as a fact about the season and explains that it rarely
lasts; it never calls a player a good finisher.

**What predicts next season's goals?** For 2,636 consecutive seasons with 900 minutes or more
each, in the same competition, next season's non-penalty goals per 90 predicted from this
season's numbers (mean absolute error, mean over the five seeds):

| predicted by this season's | MAE |
|---|---|
| **npxG per 90** | **0.0461** |
| position average | 0.0584 |
| goals per 90 | 0.0623 |

Expected goals predict next season's goals 26% better than goals do, and goals do worse than
simply assuming the position's average. This is the published finding on real leagues
reproduced in the synthetic one, which is what the league was built to do; it is a check on the
league as much as a result.

### Trends

Not scored, since there is nothing to score them against: season-on-season changes in nine
rates (npxG, goals, xA, key passes, dribbles won, tackles and interceptions per 90; pass
completion and duels won), shown only when both seasons have 900 minutes, and always as the two
rates rather than a percentage change.

### Limits

- **It is a synthetic league.** Breakouts are a single jump in quality, planted where the
  detector looks. Real breakouts are slower, and real minutes depend on transfers, injuries
  and managers, none of which the league has. Stage 5 of the pro tier checks the analyses
  against StatsBomb's open event data.
- **Players abroad are not scored for breakouts**: their clubs' other players are not in the
  data, so there is no team share. The reason on the profile says so.
- **Not yet a flag.** A breakout shows on the profile's league seasons card, not on the
  integrity board or in the "What the models are saying" banner.

## Age curves, professionals

```bash
python -m ml.run_age_curve_eval --cache-dir D:/northstar-data/footystats            # curves and the test
python -m ml.run_age_curve_eval --cache-dir D:/northstar-data/footystats --markdown # the table below
python -m ml.figure_age_curves --cache-dir D:/northstar-data/footystats             # docs/figures/age-curves.svg
python -m ml.export_age_curves --cache-dir D:/northstar-data/footystats             # the profile's curves
```

**On the profile.** A professional's profile shows his age on his position group's minutes curve
(`ml/pro/age_curves.premier_league.json`, averages by age only, written by `ml.export_age_curves`,
which refuses to write if its numbers differ from the tables below). The card gives the forecast
test's result in words, says when he plays in another league, treats ages from 28 as a direction,
and reads nothing at an age the curve does not cover. The per 90 curves are not shown.

**Question.** How do a professional's playing time and output change with age, for each position
group, and does knowing the age help predict next season better than assuming nothing changes?
A scout can read a 21-year-old's season against what is normal for his age.

**Method.** Data: the seven Premier League seasons FootyStats' test key unlocks (2018/19 to
2024/25, season ids 1625, 2012, 4759, 6135, 7704, 9660, 12325; never Liga MX), from the
download cache described in `data/pipelines/footystats/README.md`. The cache stays outside the
repository because it is about real people.

- *Age.* FootyStats' `age` field is the age on the day of the download, so it is never used (in
  the 2018/19 file a player born in 1992 is listed as 33). Each season's age is worked out from
  `birthday` on 1 September of the season's first year, in whole years.
- *Measures.* Share of the season's minutes (minutes over 38 x 90), goals per 90 and assists per 90.
  Per 90 measures only from seasons of 900 or more minutes. Goalkeepers get the minutes curve only.
- *The curve (delta method).* For every player in two consecutive seasons, the change in the
  measure from age a to a + 1. The changes at each age are averaged, weighted by the smaller of
  the two seasons' minutes, and added up from the youngest age. Only players who stay in the
  league enter a change, which is what keeps players who declined and left from dragging the
  late ages down. It is done separately for each position group (the group FootyStats lists the
  player in the first of the two seasons). An age with fewer than 30 pairs is not drawn, and the
  curve is drawn over one unbroken run of ages. The curve is anchored at the simple average of
  its youngest age so both can share one axis; the anchor never enters a prediction.
- *Uncertainty.* Players are resampled with replacement 1,000 times and the 10th to 90th
  percentile drawn as the 80% band. It is the uncertainty of the change since the youngest age,
  so it has no width there.
- *The simple average by age* is drawn beside the curve. It can be pulled upward late in a career,
  because the players who declined have left the league.
- *The test.* Written before the first run. Curves are built only from season pairs ending in
  2022/23 or earlier. For the pairs 2022/23 to 2023/24 and 2023/24 to 2024/25, next season is
  predicted as "this season plus the curve's change at this age" and scored by mean absolute
  error against two baselines: "the same as this season" and "the average of the player's
  position group in this season". A player is scored only if his age has a drawn change and (per
  90 measures) both seasons have 900 or more minutes, and all three predictions are scored on the
  same rows. Nothing was tuned: the 30 pairs, 900 minutes, 1,000 resamples and 80% band are the
  task's own settings.

**Result.** Run on the real FootyStats cache by the task owner, output reported on 2026-11-30.
The seven Premier League seasons hold 4,716 player rows. 3,699 rows (1,447 different players) are
used. 1,017 are left out: 850 never played (0 minutes), 138 have no birthday, 29 are coaches. No
row had missing fields, an unknown position or a duplicate id in a season.

*The curves* (`docs/figures/age-curves.svg`, change per year of age, 80% band from 1,000
resamples of players). Ages with fewer than 30 pairs are not drawn, so how far each curve reaches
depends on how many players there are:

| Position | Measure | Players | Ages drawn |
| --- | --- | --- | --- |
| goalkeeper | Share of season minutes | none | no age has 30 pairs, nothing is drawn |
| defender | Share of season minutes | 234 | 21 to 32 |
| defender | Goals per 90 | 166 | 22 to 31 |
| defender | Assists per 90 | 166 | 22 to 31 |
| midfielder | Share of season minutes | 182 | 21 to 31 |
| midfielder | Goals per 90 | 87 | 24 to 29 |
| midfielder | Assists per 90 | 87 | 24 to 29 |
| forward | Share of season minutes | 164 | 21 to 29 |
| forward | Goals per 90 | 76 | 23 to 27 |
| forward | Assists per 90 | 76 | 23 to 27 |

The minutes curves are the only ones long enough to read a shape from. Defenders reach their
highest point at 23 (0.469 of a season, band 0.404 to 0.535). Midfielders peak at 25 (0.528, band
0.469 to 0.604). Forwards sit at about 0.31 until 24. All three fall after about 27 or 28, but how
far they fall depends on the weighting (see the limits), so the late values (defenders 0.212 at
31, midfielders 0.343 at 30, forwards 0.119 at 29 with a band of 0.021 to 0.207) show a direction,
not a measured size. Beside them the simple average by age
stays between 0.47 and 0.51 for defenders from 23 to 31, and between 0.40 and 0.47 for forwards
from 24 to 29. It does not rise after 30 in this data, it stays flat while the curve falls; for
midfielders it falls late (0.441 at 30, 0.390 at 31) but less than the curve. That gap is what the
delta method is for: the players who stay in the league to an older age are the ones who still play
a lot, so the plain average can hide the decline. The per 90 curves are nearly flat for defenders
(goals 0.040 to 0.058, assists 0.056 to 0.077) and for midfielders and forwards cover four to five
ages with wide bands, so this work does not read a shape from them.

*The prediction test* (curves from pairs ending 2022/23 or earlier, 2022/23 to 2023/24 and
2023/24 to 2024/25 predicted; MAE of next season's value; the differences are curve minus
baseline, so negative means the curve is better; 80% intervals resampling players):

| Position | Measure | Scored | Players | Curve MAE | Same as this season | Position average | Curve minus same | Curve minus average |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| defender | Share of season minutes | 176 | 111 | 0.223 | 0.228 | 0.258 | -0.009 to -0.003 | -0.058 to -0.012 |
| defender | Goals per 90 | 58 | 42 | 0.050 | 0.049 | 0.045 | -0.000 to +0.002 | -0.001 to +0.011 |
| defender | Assists per 90 | 58 | 42 | 0.054 | 0.048 | 0.058 | +0.004 to +0.008 | -0.012 to +0.005 |
| midfielder | Share of season minutes | 113 | 74 | 0.218 | 0.219 | 0.282 | -0.005 to +0.004 | -0.096 to -0.034 |
| forward | Share of season minutes | 72 | 49 | 0.193 | 0.196 | 0.233 | -0.008 to +0.004 | -0.076 to -0.005 |

Five of the ten position and measure rows are in the table. Goalkeeper minutes, and midfielder
and forward goals and assists, are missing because the early pairs (2018/19 to 2022/23) leave no
age with 30 pairs, or no player could be scored there (the command now prints which, for each
missing row). Across the test pairs, 466 player pairs could not be scored because their age has no
drawn change, and 194 because a season had under 900 minutes (a pair can count under several
measures).

**What it means.** Against "the position group's average" the curve is better for the minutes
of all three groups (the whole interval is below zero). Against "the same as this season",
which is the baseline that matters, it is better only for defenders' minutes, and then by
0.005 (0.223 against 0.228, about 2%). For midfielders' and forwards' minutes the interval
includes zero, so there is no evidence either way. For goals per 90 the curve does no better
(defenders, -0.000 to +0.002). For defenders' assists per 90 the curve is **worse** than
carrying this season forward (+0.004 to +0.008, the whole interval above zero). So on this
data, one year ahead, age adds very little to what the player did last season. The curves are
still useful as scouting context (is a 21-year-old's season normal for his age), but this test
does not show they forecast better.

**Limits.**
- One league, seven seasons. A player is in the data only while he plays in the Premier League,
  so the curve describes players who stay, not every player of that age.
- The samples are small. The scored sets are 58 to 176 player pairs, and the per 90 curves for
  midfielders and forwards rest on 76 to 87 players. Ages with few pairs are noisy, and the
  youngest and oldest ages rest on the fewest players and have the widest bands.
- Goalkeepers have no curve at all, and half of the position and measure rows could not be
  tested, so this is not a result for goalkeepers or for midfielders' and forwards' output.
- The weight of a pair is the smaller of its two seasons' minutes, as the task specifies. It
  gives less weight to pairs where a player's minutes collapsed. The reviewer ran the same
  evaluation with equal weights (not repeated here): the prediction test barely changes (defender
  minutes MAE 0.223 against 0.222), but the late decline gets much steeper, and the defenders'
  curve at 32 goes from 0.14 to -0.04, which is impossible for a minutes share. So the shape up
  to about age 27 holds, and how large the decline is after 28 depends on the weighting.
- The same player can appear in several pairs and in both test pairs, so rows are not
  independent. The intervals resample players, not rows, for that reason.
- Mixing in another league (Liga MX is in the test key) would mix different age profiles, so it
  is left out. Nothing here says the Egyptian league has the same curve.
- FootyStats sometimes lists one player under two ids in the same season, with his minutes split
  between them (22 players in 2024/25, found when the data was checked; 579 rows were used that
  season). Nothing in the file links the two ids, so the code counts each id as a player with
  partial minutes. Those rows have a minutes share that is too low, and a pair built from one of
  the ids can look like a large change in minutes. It is a small number of rows and this work did
  not re-run the numbers with the ids merged, so it does not say by how much they move.

**How to reproduce.** `python -m ml.run_age_curve_eval --cache-dir <your FootyStats cache>`.
Tests: `pytest -q ml/tests/test_age_curves.py`.

## Team strength and club context, real data (2026-12-02)

`python -m ml.run_context_eval --cache-dir D:/northstar-data/footystats`. Real Premier League data
(FootyStats, 7 seasons), real outcomes, no simulation. `ml/pro/team_strength.py` rates each team
from match xG (Poisson, attack and weakness), and gives a player's share of the club's minutes
and goals.

Ratings from each season's first half, predicting its second half (1,329 matches):

| method | log loss | accuracy |
| --- | --- | --- |
| base rates | 1.056 | 45.6% |
| ratings on goals | 0.975 | 52.7% |
| **ratings on xG** | **0.981** | **54.2%** |
| bookmakers | 0.949 | 55.6% |

The ratings clearly beat base rates (log loss -0.091 to -0.060). xG and goals are no different
(-0.011 to +0.021). The bookmakers stay ahead (+0.019 to +0.045).

Players who changed club (43 test movers, next season's non-penalty goals + assists per 90):
shrinking last season towards the position average cuts the error from 0.106 to 0.092 (-0.026 to
-0.002). Scaling by the change in club strength did **not** help (0.096; -0.003 to +0.012).
Null result, and the sample is small: one league gives about 15 movers a season.

## Team rating, match by match, real data (2026-12-09)

`python -m ml.run_team_rating_eval --cache-dir D:/northstar-data/footystats`. `ml/pro/team_rating.py`
walks through the league in time order and, before every match, predicts it from earlier matches
only: attack and defence ratings from xG with a half-life of H matches, a pull k towards average
between seasons. H and k were tuned on 2019/20 to 2022/23 only (H = 10, k = 0); 2023/24 and
2024/25 (760 matches) were scored once. Match insights use these expectations.

| method (760 matches) | log loss | Brier |
| --- | --- | --- |
| class shares | 1.067 | 0.646 |
| **ratings on xG** | **0.967** | **0.574** |
| ratings on goals | 0.955 | 0.566 |
| **blend, half xG half goals** (added after the first run) | **0.956** | **0.566** |
| bookmakers | 0.951 | 0.564 |

The xG ratings clearly beat class shares. They did **not** beat the same model on goals: xG minus
goals is +0.012 log loss, 95% interval -0.001 to +0.026, as in the half-season test above.

The fix: xG measures chances but misses finishing and goalkeeping, which partly persist (finishing
cards carry on 79% of the time, "Match insights" below). So the rating was rebuilt on a blend of
xG and goals, the share of xG tuned with H and k on the tuning seasons only (0.5 chosen, H = 15,
k = 0), then scored once. The blend is clearly better than xG alone (-0.012, 95% interval -0.021
to -0.003) and level with goals (+0.000, -0.005 to +0.006), 0.004 behind the bookmakers. A
Dixon-Coles correction for draws was also tried on the tuning seasons and chose no correction, so
it is not used. What is left is information the bookmakers have and we do not: line-ups, injuries,
transfers. Match insights keep the pure xG rating, because their cards compare xG with expected xG. Calibration is weakest at
the top: chances predicted around 50% to 60% happened about 59% to 70% of the time.

## Match insights, real data (2026-12-09)

`python -m ml.run_insights_eval --cache-dir D:/northstar-data/footystats`. `ml/pro/insights.py`
writes short cards where a team is clearly better or worse than expected: chances allowed and
created over the last 5 matches against the team rating's expectation, and over the season goals
against xG (finishing, and goals conceded), points against the points its chances were worth, and
late goals conceded. A card shows at |z| >= 1 and is "clear" at |z| >= 2, fixed before this
evaluation. The question: does a card carry on, that is, is the next stretch's gap on the same side?

Premier League 2019/20 to 2024/25 (5-match cards: next 5 matches; season cards: after 19 matches,
then the rest of the season):

| card | shown: carried on | clear: carried on | cases |
| --- | --- | --- | --- |
| defence, last 5 | 56% (139 of 250; 49% to 62%) | **65%** (34 of 52; 52% to 77%) | 720 windows |
| attack, last 5 | 54% (128 of 236; 48% to 60%) | 59% (22 of 37; 43% to 74%) | 720 windows |
| finishing | **79%** (44 of 56; 66% to 87%) | 86% (12 of 14) | 120 team seasons |
| goals conceded against xG | **68%** (30 of 44; 53% to 80%) | 80% (4 of 5) | 120 |
| points against xG points | **67%** (37 of 55; 54% to 78%) | 73% (8 of 11) | 120 |
| late goals conceded | 43% (12 of 28; 27% to 61%) | none | 120 |

Half-season cards carry on; a single 5-match card mostly does not, unless it is clear (defence
only). Late-goal cards did **not** carry on at all. So each card in the app quotes its kind's record
from this table, and a kind whose 95% interval does not clear one half says it describes the past
only. The held-out seasons alone (2023/24 and 2024/25) give the same picture with wider intervals
(the run prints them). Limits: one league; the cut-offs were not tuned, which also means they are
not optimal; the table's numbers are copied into `TRACK_RECORD` in `ml/pro/insights.py`, so a change
to the cards means rerunning this and updating both.

## Team gap analysis

```bash
python -m ml.run_gap_eval            # the reporting seeds, the numbers below
python -m ml.run_gap_eval --tune     # the tuning seeds 101, 202 and 303; chooses the minimum minutes
```

Decision 0003. Where a club is weak against its league, and which players from other clubs are
strong exactly there; or, in national team mode, needs the federation names, answered from every
Egypt-eligible player, each ranked only within their own league. Code in `ml/pro/gaps.py`; the
team statistics, their direction, the position groups and the links from a team weakness to
player statistics are config (`teamGaps` in `packages/shared/sports/football.json`). The screen
is `/gaps`, for scouts and federation staff.

There is no answer key for "the right signing", so this is not scored like a detector. What is
measured is whether its numbers are stable enough to act on: one season of the synthetic league
(`pro_league.build_halves`) is played as two halves of 17 matches, and every statistic is
computed from each half. Measured on 2026-10-28.

### Team statistics

Correlation across the 18 teams between the first and second half (mean over seeds), and how
often a bottom-third team in one half is bottom third in the other (chance alone: a third):

| | tuning r | reporting r | reporting, bottom third kept | treated as |
|---|---|---|---|---|
| Chances made (xG per game) | 0.78 | 0.85 | 73% | stable |
| Chances allowed (xG against per game) | 0.83 | 0.83 | 77% | stable |
| Shots allowed per game | 0.71 | 0.64 | 67% | stable |
| Possession | 0.90 | 0.90 | 93% | stable |
| Points per game | 0.17 | 0.28 | 33% | not stable |
| Goals above xG per game | -0.07 | 0.03 | 43% | not stable |
| Goals conceded above xG per game | 0.01 | -0.02 | 40% | not stable |
| Set piece goals per game | 0.13 | 0.24 | 47% | not stable |
| Set piece goals conceded per game | -0.01 | 0.17 | 43% | not stable |
| Goals conceded in the last 15 minutes | 0.03 | 0.17 | 40% | not stable |

A statistic is stable when its season figure's reliability (Spearman-Brown, 2r / (1 + r), from
the tuning seeds' r) is 0.7 or more. A club in the bottom third on an unstable statistic is
shown that rank, with a sentence saying it barely repeats, and no players are proposed for it.
The flags live in the config (`"stable": false`), and `ml/tests/test_gaps.py` fails if they stop
matching the measurement.

What this says: the **underlying** numbers (chances made and allowed, possession) are what a
weakness can be built on. **Results and finishing are not**: points, goals against xG at both
ends and late goals are mostly chance over half a season. Set pieces are unstable here partly
because the synthetic league has no set-piece skill at all (a set-piece goal is a random share
of goals); on real data they may repeat better, and the check must be rerun there.

### Player statistics and the minimum minutes

Within position group, the season reliability of each player statistic, for players with half
the threshold or more in each half (reporting seeds):

| minutes in the season | 300 | 450 | 900 | 1800 |
|---|---|---|---|---|
| npxG per 90 | 0.93 | 0.93 | 0.93 | 0.93 |
| xA per 90 | 0.94 | 0.94 | 0.93 | 0.93 |
| Passes per 90 | 0.96 | 0.96 | 0.97 | 0.98 |
| Pass completion | 0.80 | 0.81 | 0.83 | 0.83 |
| Dribbles won per 90 | 0.74 | 0.74 | 0.81 | 0.83 |
| Shots per 90 | 0.72 | 0.74 | 0.77 | 0.73 |
| Key passes per 90 | 0.70 | 0.72 | 0.74 | 0.73 |
| Crosses per 90 | 0.62 | 0.63 | 0.68 | 0.75 |
| Tackles per 90 | 0.53 | 0.55 | 0.64 | 0.67 |
| Interceptions per 90 | 0.48 | 0.47 | 0.53 | 0.62 |
| Clearances per 90 | 0.37 | 0.46 | 0.60 | 0.64 |
| Aerial duels won | 0.35 | 0.38 | 0.47 | 0.52 |
| Duels won | 0.32 | 0.36 | 0.39 | 0.35 |
| **median** | 0.70 | 0.72 | 0.74 | 0.73 |

- **The minimum is 450 minutes**, not the 900 decision 0003 started from. The rule, fixed before
  measuring, is the smallest threshold at which the median statistic's season reliability
  reaches 0.7, on the tuning seeds (0.73 at 450 there; 300 on the reporting seeds). The median
  barely moves with minutes, because a higher threshold also keeps only regulars, who are more
  alike.
- **The defensive statistics are the weak ones**: tackles, interceptions, clearances, duels won
  and aerial duels won are below 0.6 at 450 minutes on the tuning seeds, so they are marked
  (`"lowReliability": true`) and the screen stars them with "weigh it less". Duels won never
  reaches 0.4 at any minutes.
- **The attacking statistics are too reliable to believe.** npxG and xA per 90 at 0.93 reflect
  how the synthetic league shares out a team's chances (by role, minutes and one attribute),
  which is cleaner than real football. Expect lower numbers on real data, where the check must
  be rerun before the minimum is trusted.

### Limits

- **One team strength.** The synthetic league draws each match from a single strength per team,
  so a team weak at making chances is usually weak at preventing them too. Real teams have
  shapes; the analysis handles them, but this data does not test that it finds them.
- **Players abroad are not ranked.** Their leagues have one or two players of a group on record,
  so there is no population to place them in; national team mode lists them with their raw
  numbers and says why. Ranking them needs league-wide data for those leagues.
- **Not validated against what a player is really good at.** The league knows every player's true
  attributes, so whether a high tackles percentile means a good defender could be measured; that
  is a next step, not done here.
- **Candidates come from the club's own league** in club mode, so every percentile is among the
  same players.

## Scouting report

```bash
python -m ml.run_report_eval    # the reporting seeds, the numbers below
```

A pro player's report at `/players/{id}/report`: the verdict first, then the evidence. Code in
`ml/pro/report.py`, built on team gap analysis (the same position groups, statistics, percentile
rule and 450-minute minimum). The areas of the game and which of them each role is graded on are
config (`scoutingReport` in `packages/shared/sports/football.json`).

Every grade and sentence is a rule over the numbers on the page. An area's score is the mean of
its statistics' percentiles. Grades: A at 85 or more, B at 70, C at 50, D below. The current level
averages the areas the role needs, so a centre back is never marked down for not scoring.
Shortlist at a level of 70 or more, Monitor at 50, Not now below. Confidence comes from minutes:
high at 2,000, medium at 1,000, low below. **These thresholds were set before the check below was
first run and were not tuned on it**, so there are no tuning seeds to separate from the reporting
ones.

Adults only. A child's report would grade them against an adult standard of output, which is the
comparison the late-bloomer work exists to avoid. A player does not get the report on themselves
either: it is a scout's claim, like the model flags the profile keeps from a player's own view.

### Does the level track how good a player is?

The synthetic league plants each player's true quality, which no real data offers. Measured on
2026-11-07 on the league's latest season, 1,606 reports over the five reporting seeds (20260827, 7,
99, 404 and 555). Spearman correlation with true quality, within each position group:

| position group | report's level | baseline: minutes played |
|---|---|---|
| Centre backs | 0.70 | 0.45 |
| Full backs | 0.65 | 0.46 |
| Holding midfielders | 0.67 | 0.50 |
| Central midfielders | 0.69 | 0.40 |
| Wingers | 0.67 | 0.50 |
| Strikers | 0.75 | 0.53 |
| **All groups, mean** | **0.69** | **0.47** |

The baseline matters: better players play more, so minutes alone rank players. The report's level
beats it in every group.

| recommendation | players | in the matching third of true quality (chance: 33%) |
|---|---|---|
| Shortlist | 261 | 204 in the top third (78%) |
| Monitor | 544 | |
| Not now | 801 | 449 in the bottom third (56%) |

What this says, including the parts that are not flattering:

- **Shortlist is the useful call.** Nearly four in five are truly in the top third of their group.
- **Not now is much weaker.** Half of all players get it (801 of 1,606), and 44% of them are not in
  the bottom third. It means "nothing here yet says otherwise", not "this player is poor", and the
  screen must not be read as a rejection.
- **Single seasons vary**: one group's correlation runs from 0.48 to 0.79 across seeds (full backs).
- **The numbers are likely optimistic.** In the synthetic league, quality feeds most statistics
  directly and shares out chances cleanly (see "Team gap analysis", where npxG and xA look too
  reliable to believe). Real football has more that season totals miss. Rerun this shape of check
  wherever a real measure of quality exists.

### Limits

- **Season totals only.** Unlike a report built on match event data, this has no pitch maps, no
  with-and-without-the-player phases and no passing connections. FootyStats does not publish
  them. Stage 5 of the pro tier looks at event data through StatsBomb's open data.
- **No comparable players yet.** Similar players on league seasons are their own board card.
- **Players abroad get no report**: their leagues have too few players on record to rank them.
- **A role's areas are a judgement**, written by hand in the config and not learned from anything.

## Expected goals (our own model)

```bash
python -m ml.run_xg_eval --data-dir <StatsBomb open data folder> --cache <file outside the repo>
```

How likely a shot is to become a goal, learned from real matches (StatsBomb's open event data,
decision 0008; the data stays outside the repository). Penalties are left out: they have their
own, near-fixed rate. Code in `ml/xg/`, tests in `ml/tests/test_xg.py`.

**Data.** Trained on every non-penalty shot of the complete 2015/16 Premier League, La Liga,
Serie A and Ligue 1: 37,488 shots, 3,569 goals, 1,517 matches. Tested once, after every setting
was fixed, on shots it never saw: the 2018 and 2022 World Cups and the 2023 African Cup of
Nations, 4,230 shots, 385 goals, 180 matches.

**Features**, only what was known before the ball was struck: distance and the angle the goal
offers; body part, technique, the kind of situation (open play, free kick, corner); how the
chance was made (through ball, cross, cut-back, pass height, or no pass); whether the shooter was
under pressure, shot first time, was one on one or faced an open goal; and from StatsBomb's
freeze frame of every shot, the defenders and players between the ball and the goal, the nearest
defender, and where the goalkeeper stood. Never where the shot went.

**Models**, simplest first: a baseline on distance and angle only; a logistic regression on
every feature; gradient-boosted trees (XGBoost). Settings were chosen by 5-fold cross-validation
on the training leagues, each match's shots kept in one fold (log loss, lower is better):

| model | settings tried | chosen | cross-validated log loss |
| --- | --- | --- | --- |
| baseline | none | | 0.2773 |
| logistic | C = 0.01, 0.1, 1 | 0.1 | 0.2509 |
| boosted | depth 3 or 4, 300 or 600 trees | depth 3, 600 trees, rate 0.03 | 0.2480 |

**Held-out tournaments**, against StatsBomb's own xG for the same shots:

| model | log loss | Brier | AUC | calibration error | xG total (385 goals) |
| --- | --- | --- | --- | --- | --- |
| baseline (distance, angle) | 0.2726 | 0.0762 | 0.741 | 0.0154 | 427.3 |
| logistic | 0.2481 | 0.0698 | 0.802 | 0.0072 | 405.3 |
| **boosted** | **0.2428** | **0.0680** | **0.808** | 0.0081 | 399.6 |
| StatsBomb xG | 0.2487 | 0.0689 | 0.795 | 0.0133 | 389.1 |

Log loss differences, with 95% intervals from resampling whole matches (negative: the first is
better):

| comparison | difference | 95% interval |
| --- | --- | --- |
| boosted against StatsBomb xG | -0.0060 | -0.0108 to -0.0014 |
| logistic against StatsBomb xG | -0.0006 | -0.0054 to +0.0040 |
| boosted against logistic | -0.0054 | -0.0092 to -0.0013 |
| boosted against baseline | -0.0299 | -0.0373 to -0.0231 |

The boosted model is better than StatsBomb's published xG on these shots, and the interval
does not include zero. It is better in each tournament on its own too (log loss 0.2317 against
0.2373 at the 2018 World Cup, 0.2626 against 0.2665 at the 2022 World Cup, 0.2340 against 0.2430
at the African Cup of Nations). The logistic regression is level with StatsBomb's xG.

What this does and does not show:

- **It is one comparison, on 180 matches of international tournaments.** The interval is from
  those matches; a different set of competitions could move it.
- **The model predicts a little too many goals**: 399.6 against 385 scored (4% high), where
  StatsBomb's xG says 389.1. Its calibration error is still lower, so the excess is spread
  across many shots rather than in one band of chances.
- **The training data is nine years older than the test data and from club football.** That
  the model holds up on later international tournaments is a point in its favour, not a
  guarantee for any league.
- **Some features are StatsBomb's own annotations** (one on one, open goal, under pressure) and
  its freeze frames. The model is only as good as that tagging, and could not run on data
  without it (FootyStats, for instance, has no shot locations).
- **StatsBomb's open-data xG is one version of their model**, as published with the data; it is
  the fair comparison on the same shots, not a claim about their current product.
- **Used by the app** (since the StatsBomb loader trains it, 2026-11-16): every StatsBomb shot's
  xG, and the npxG and xA in season totals, percentiles, scouting reports and finishing, are this
  model's. The 2015/16 league shots get out-of-fold values (each match scored by a model fitted
  without it); the tournaments, the model fitted on all four leagues; a penalty, the training
  leagues' conversion rate, 0.750 from 400 penalties. StatsBomb's value is kept beside each shot.
  Over all loaded shots the model's total sits closer to the goals scored than StatsBomb's does
  (La Liga 1,003 xG to 1,014 goals, StatsBomb 980; Premier League 1,009 to 988, StatsBomb 971).
- **It changes verdicts.** Mohamed Salah's finishing across his three seasons was "above" the
  usual range on StatsBomb's xG (15 non-penalty goals from 9.46) and is "in line" on ours (from
  10.74, range 7 to 15). A finishing verdict is only as good as the xG under it.

## Danger (how likely a shot is from here)

`ml/danger` gives the chance of a shot within 10 seconds from where the ball and the defenders are, the
chance that a pass arrives, and a goal chance for a shot. The match video screen uses it to tell a pass that opened
a team up from one that did not.

```bash
python -m ml.run_danger_eval --data-dir D:/northstar-data/statsbomb --shots D:/northstar-data/xg_shots.json
```

Fitted on 44 World Cup 2022 matches of StatsBomb open data, scored on 20 others. Only the fitted weights are in the
repo (`weights.json`), no match or player data.

| | result | to compare |
| --- | --- | --- |
| shot within 10 s | AUC 0.856, log loss 0.1425 | 0.1888 always guessing the average |
| pass arrives | AUC 0.863; of those said 90% or more, 97.4% did | |
| goal from a shot | AUC 0.772 | 0.795 StatsBomb's own, which knows more |

| verdict on a completed pass | share of passes | a shot followed |
| --- | --- | --- |
| opened them up | 8.7% | 27.5% |
| still dangerous | 3.8% | 21.0% |
| a step forward | 10.8% | 5.9% |
| nothing broke | 76.7% | 1.5% |

- Most of it is where the ball is: place alone scores AUC 0.852. The defenders add little on average.
- It learned from professional men's matches. Whether youth matches behave the same is not known.

## The next match (chances from results alone)

`ml/pro/next_match.py` gives the chance of a win, a draw and a loss for the next opponent page, from goals for and
against this season and last (independent Poisson counts, pulled towards the average while matches are few).

```bash
python -m ml.run_next_match_eval --league D:/northstar-data/egypt/league.json
```

Every match of the real Egyptian league from the 41st to the 120th of 2026/27, forecast from the days before it:

| | right result | log loss (lower is better) |
| --- | --- | --- |
| **with last season's table** | **50.0%** | **1.019** |
| this season only | 50.0% | 1.039 |
| always the home side | 35.0% | |
| a third for each result | | 1.099 |
| the league's usual shares so far | | 1.118 |

- 80 matches are few: the gain over even thirds is 0.080, give or take 0.037.
- The settings were chosen before looking and were not tuned. Line-ups, injuries and cup matches are not known to it.

## Talent estimates (how good a player really is, given how much has been seen)

```bash
python -m ml.run_estimate_eval --cache-dir D:/northstar-data/footystats
```

A rate per 90 minutes from a short spell is mostly noise: one goal in 180 minutes is a
striker's rate, from a defender who scored once. Until now the screens handled that with a
cut-off (450 minutes), which throws evidence away and then trusts everything above it equally.
`ml/estimates/shrinkage.py` keeps every player's evidence and pulls their rate towards their
peer group by an amount that shrinks as the evidence grows (empirical Bayes, gamma-Poisson):

    estimate = (count + k * peer rate) / (minutes / 90 + k)

`k` is fitted per peer group from how much more the players' rates spread than chance alone
would make them (negative binomial likelihood), not chosen by hand, and it reads as matches:
after `k` full matches of their own, a player's record and the peer average weigh the same.
Every estimate comes with an 80% interval, and a percentile becomes a range.

**Data.** FootyStats' Premier League seasons 2018/19 to 2024/25 (the test key, the same format
the Egyptian league will arrive in): 3,737 player seasons with minutes. Non-penalty goals (goals
minus penalty goals, so penalty takers do not look like better finishers) and assists per 90,
outfield players. The cache is outside the repository.

**Fitted strength, median over the seven seasons:**

| per 90 | defenders | midfielders | forwards |
| --- | --- | --- | --- |
| non-penalty goals: k (matches) | 189 | 18 | 19 |
| non-penalty goals: peer rate | 0.042 | 0.114 | 0.293 |
| assists: k (matches) | 25 | 22 | 35 |
| assists: peer rate | 0.057 | 0.104 | 0.157 |

Defenders' goal rates barely differ beyond chance (k of 189 matches is five seasons): a
defender's scoring season says almost nothing about him, and the estimate stays near the group.
Midfielders' and forwards' goal rates are real differences: half a season of their own
record counts as much as the peer average.

**The test it could fail.** From one season, predict each player's next-season rate, for
players with 900+ minutes next season (so the target is not itself mostly noise). Each
season's priors are fitted on that season alone; the method has no setting to tune. Reported
on the two latest pairs, 2022/23 to 2023/24 and 2023/24 to 2024/25, 435 players:

| | mean absolute error: raw rate | peer average | **estimate** | Poisson deviance: raw | peer | **estimate** |
| --- | --- | --- | --- | --- | --- | --- |
| non-penalty goals per 90 | 0.087 | 0.081 | **0.073** | 16.17 | 1.83 | **1.58** |
| assists per 90 | 0.085 | 0.078 | **0.071** | 18.91 | 2.05 | **1.68** |

By this season's minutes (non-penalty goals, mean absolute error, raw / peer / estimate):
under 900 minutes (65 players) 0.116 / 0.082 / **0.081**; 900 to 1,800 (117) 0.090 / 0.077 /
**0.068**; over 1,800 (253) 0.079 / 0.083 / **0.072**. The earlier pairs (2018/19 to 2022/23,
874 players) agree: 0.084 / 0.081 / **0.072** for goals, 0.075 / 0.068 / **0.062** for assists.

What this says:

- The estimate beats both the raw rate and the peer average overall, for both statistics, in
  both periods, and on both scores. The raw rate's deviance is large because a player with no
  goals this season is predicted to score none next season, which the deviance punishes hard.
- **Where it does not win:** for goals with under 900 minutes, the peer average has a slightly
  lower deviance (1.76 against 1.80) and an almost equal error (0.082 against 0.081). With so
  little seen, the estimate is close to the peer average anyway; the difference is within noise.
- Even for regulars with over 1,800 minutes, the raw rate is worse than the estimate: a full
  season still carries chance.

**Are the intervals honest?** Next season's count should land inside the 80% predictive
interval. Counts are whole numbers, so an interval cannot hold exactly 80%; the fair
comparison is with how often the model itself expects it to:

| | seen | the model expects |
| --- | --- | --- |
| non-penalty goals, reported pairs | 87.8% | 90.8% |
| assists, reported pairs | 87.6% | 90.7% |
| non-penalty goals, earlier pairs | 89.4% | 91.0% |
| assists, earlier pairs | 92.0% | 91.1% |

On the latest seasons the intervals are about 3 points too confident: the model assumes a
player's true rate is the same next season, and players change (age, role, team). The age
curves (team plan, Jana's task) are the natural next step for the prior.

**Limits.** Peer groups are position group by season; age is not yet in the prior. The data is
the Premier League; the Egyptian league will need its own fit, which is automatic. Only count
statistics per 90 are covered; shares (pass completion) and youth measurements come next, each
graded before it is shown.

**In the app.** A professional's profile shows "Against league peers"
(`app/services/estimates.py`, `GET /players/{id}/estimates`): for each basic season, the
estimate for non-penalty goals and assists per 90, its percentile among the same competition,
season and position group (players with analytics consent, 90+ minutes, at least 20 of
them), and the range that percentile could plausibly be in. There is no minutes cut-off: a
short season is shown with a wide range and a low weight on the player's own record. The peer
rates are fitted on the whole group, the player included, as in the evaluation; the percentile
is among the others. Team gap analysis ranks the players of a league with basic data only on
the same estimates and percentiles (`/gaps`; decision 0003, "Leagues with basic player data").

## Who to measure next (decision support)

```bash
python -m ml.run_measurement_eval                     # the five reported seeds
python -m ml.run_measurement_eval --fresh             # the replication on five fresh seeds
python -m ml.run_measurement_eval --paired            # both sets, the optimiser seed by seed
python -m ml.run_measurement_eval --seeds 101 202 303 # the calibration seeds
```

The backtest above found the practical limit of the late-bloomer detector: it needs three
height readings, and more than half the late bloomers a size cut would have released had fewer.
Measuring sessions are limited, so the question is operational: **with the readings a coach can
take, whom should they measure?** `ml/decisions/measurement.py` answers it with an integer
program, the first operations research in the project.

**The setting.** Each academy holds a measuring session every 28 days, and a session can
measure a fixed number of players (its capacity). Capacity is set so every schedule takes the
same total number of readings as the generated data does (budget 1.0), or half or one and a
half times that. Every player is at the academy over exactly the dates they are in the
generated data. A reading is the player's true growth curve on that day plus the generator's
measurement noise, the noise fixed by player and day, so the schedules differ only in who is
measured when. Then the unchanged backtest runs on each version.

**The schedules.**

- *rota*: a fixed rotation through the squad.
- *nudge*: longest since the last reading first, never measured first of all. This is what the
  squad screen's "due a reading" does today.
- *random*: the floor.
- *optimised*: at every session, an integer program (`scipy.optimize.milp`) plans the next
  three sessions and carries out the first. It maximises the value of the readings, subject to
  each session's capacity (this session's places all used), one reading per player in the plan,
  and a rule that nobody goes more than six months without a reading (soft, so it holds
  whenever capacity allows). A reading's value uses only what a coach could see, the recorded
  birth date and the readings so far: players aged 11 to 16.5 count most (the ages of the size
  cut), smaller ones for their age more, players with fewer than three readings in the last year
  most of all, plus a little for time since the last reading. Every constant was set before
  the first run and none was tuned.

"As generated" is the generated data's own dates, re-measured the same way, for reference. On
the reported seeds it reproduces the published backtest (17.1% here, 35 of 199 = 17.6% there),
which is the check that the re-measuring is faithful.

**Results at today's budget (1.0), pooled; 95% Wilson intervals:**

| | late bloomers flagged at the cut | too few readings at the cut | other small players flagged |
| --- | --- | --- | --- |
| *reported seeds (20260827, 7, 99, 404, 555), 1,000 players each* | | | |
| as generated | 17.1% (34 of 199) | 57.3% | 11.0% (29 of 263) |
| rota | 21.0% (38 of 181) | 53.6% | 10.3% |
| nudge | 18.5% (36 of 195) | 55.9% | 11.2% |
| random | 16.5% (31 of 188) | 53.7% | 10.8% |
| **optimised** | **21.0%** (41 of 195) | **26.2%** | 11.9% (33 of 278) |
| *fresh seeds (3001 to 3005), version 1 unchanged* | | | |
| as generated | 20.9% (44 of 211) | 54.0% | 12.4% |
| rota | 18.4% (36 of 196) | 57.1% | 11.5% |
| nudge | 20.5% (43 of 210) | 54.3% | 12.0% |
| random | 20.0% (38 of 190) | 53.2% | 12.0% |
| **optimised** | **23.6%** (49 of 208) | **24.5%** | 13.1% (36 of 275) |

The pooled intervals overlap, so the stronger comparison is **paired**: every schedule runs on
the same seeds with the same planted late bloomers (70 per seed), so the difference can be
taken seed by seed. Over all ten seeds, extra late bloomers flagged at the cut per seed by the
optimiser, at the same number of readings (95% bootstrap interval over seeds; seeds won, ties):

| budget | against nudge | against rota | against random | extra false alarms per seed (against nudge) |
| --- | --- | --- | --- | --- |
| 0.5 | **+2.6** (+1.6 to +3.4), 9 won, 1 tie | +1.9 (+1.1 to +2.7), 9, 1 | +1.9 (+0.8 to +3.1), 8, 1 | +2.1 |
| 1.0 | **+1.1** (+0.4 to +1.8), 7 won, 2 ties | +1.6 (+0.6 to +2.7), 8, 1 | +2.1 (+1.1 to +3.2), 9, 1 | +0.5 |
| 1.5 | **+1.5** (+1.0 to +2.0), 9 won, 1 tie | +2.2 (+1.5 to +2.8), 9, 1 | +1.7 (+0.9 to +2.5), 8, 2 | +1.6 |

(The paired comparison was chosen after the pooled tables were seen; it changes how the same
runs are compared, not the method.) `python -m ml.run_measurement_eval --paired` prints this
table. It was first computed by a script that was not committed, which the results check
found (#123); the committed command gives the same means, seeds won and false alarms, and
three interval ends 0.1 apart (0.5 against nudge was +1.7 to +3.5; 1.5 against rota +1.5 to
+2.9, against random +1.0 to +2.5), from a different bootstrap draw. The table shows the
committed command's.

What this says:

- **The robust effect is on readings.** At every budget and in every set of seeds, the
  optimiser halves the share of late bloomers who reach the size cut with too few readings for
  the detector to say anything (about 25% against 53 to 57% at today's budget).
- **That turns into more catches, but modestly.** Two or three more of 70 late bloomers per
  seed, at the same cost in readings, against every simpler schedule, at every budget. Most of
  the extra readings go to players the detector then does not flag, because the detector, not
  the schedule, is now the limit.
- **It costs false alarms:** between 0.5 and 2 more of the other small players flagged per
  seed. More players with enough history means more chances to be right and to be wrong.
- **What did not hold up.** On the calibration seeds, the optimiser at half the budget matched
  the generated schedule at the full one. On the reported and fresh seeds it does not (3.3 fewer
  late bloomers per seed), so that claim is not made.

**A second version that lost.** After version 1's first report, a version 2 (`value_span`) was
written from the detector's own definition of a growth rate (readings of the last 400 days,
nothing under 60 days apart): it values a reading by how much it lengthens that span rather
than by count. On the calibration seeds it flagged fewer late bloomers than version 1 (14.8%
against 26.8% at today's budget, with fewer false alarms, 6.1% against 11.3%), so it was never
run on a reported seed and is not the method. Spreading readings out cost more readings near
the moment that matters than the longer span gained. Version 1's replication on fresh seeds
was decided instead, before it was run.

**Limits.** The world is the generator's: real academies have absences, injuries, and players
who arrive and leave in ways the generator does not draw. The capacity per session is a stated
assumption, varied from half to one and a half times today's readings. The six-month rule
cannot always hold: at half the budget the optimiser breaks it about 3,900 times over five
seeds (about 520 at today's budget), all of them because there were more overdue players than
places. Scout allocation (the other half of decision support) needs the pathway model and comes
later.

**In the app.** The coach's "Measuring day" card is the plan (`GET /squad/measuring-plan`,
`app/services/measuring_plan.py`): the coach says how many players they can measure today (the
suggestion is enough for everyone to be measured about every three months), the optimiser
picks who, and each player comes with the reasons in plain words. Players without analytics
consent are counted, not planned. Before this, the card listed the overdue and under-measured
players longest-waiting first, which is the *nudge* schedule above.

## Player identity (one person, one record, across sources)

```bash
python -m ml.run_identity_eval                       # the 20 reported seeds, both worlds
python -m ml.run_identity_eval --tune                # the calibration seeds, every threshold
python -m ml.run_identity_eval --fit-m --anchors DIR # measure m: calibration seeds + real anchors
python -m ml.run_identity_eval --real-export DIR     # the label-free check on a database export
python -m ml.run_identity_labels sample --export DIR --out LABELS   # pairs for a person to label
python -m ml.run_identity_labels score --labels LABELS              # precision and recall, real data
python -m ml.write_flags --from-database             # put the proposals on the integrity board
```

DIR is a database export (ml/export_db.py) and LABELS a folder, both **outside the repository**:
they hold real players' names.

A national register is only as good as its identity layer. The duplicate detector v1 handles
the duplicates the generator plants, and its score (above) is high because they are easy: the
same Arabic name with a spelling difference, a date of birth a few days off. The register will
also meet the same person **spelled in Latin** by one source and in Arabic by another, **with no
date of birth** (StatsBomb has none), or **at another club**. The platform already holds such
pairs: many professionals are in both the StatsBomb and the FootyStats data, as two records.

`ml/identity/engine.py` is the identity engine:

1. **Candidates.** Every name word gets a key that is the same in both scripts, its first two
   consonant sounds as app/names.py reads them (محمد and Mohamed are both "mm"). Records are
   compared when they share enough keys, are not of different sexes, and were born within a year
   of each other when both dates are known. A record with no date is compared on names alone.
2. **Score: Fellegi-Sunter**, the standard probabilistic method of record linkage. Each pair is
   described by levels of agreement: the name after the given name (across scripts, and as plain
   words the way v1 reads it, whichever is better); the given name, the first word, because
   Egyptian names run given name, father, grandfather and relatives share everything but it; the
   date of birth (exact, day and month transposed, within a week, conflicting, unknown);
   nationality; club; sport; sex. Missing evidence counts for nothing either way. How much each
   level counts comes from three estimates:
   - **u**, how often two different people show a level, is measured on 50,000 random pairs of
     the records being matched, which are almost all different people;
   - **m**, how often one person entered twice shows it, is measured on the 72 known duplicate
     pairs of the calibration seeds 101, 202 and 303, both worlds
     (`ml/identity/m_probabilities.json`). How a re-entered record differs from the first is a
     matter of data entry and carries over to other data; how often unrelated people share a
     name does not, which is why u is measured afresh on whatever is being matched. For
     nationality and club, the 453 **anchor pairs** of the demo database are counted in too
     (below): the generated data never varies either, and real sources do;
   - **the chance that two random records are one person** is estimated from the data by
     expectation-maximisation over every pair.

   When the name after the given name is a single word and it matches, the weight is adjusted
   for how common the word is (the standard term-frequency adjustment): sharing "Mazraoui",
   held by one player in the database, counts for more than sharing "Silva".
3. **Group.** Links of at least 0.5 join records into people, strongest first, and a link that
   would put two records that conflict outright (different known sexes, dates both known and
   unrelated) into one person is refused.
4. **Propose.** The links inside each group go to the integrity board as duplicate cases
   (`ml/write_flags.py`), with the probability and what agreed and disagreed, in words. A person
   decides; confirming merges the two records, and the merge can be undone.

### What changed since the first version (#117), and why

The first version estimated m, u and the share of true pairs all by expectation-maximisation on
the candidate pairs, with no labels at all, and counted the given name inside the name field
as well as in its own. It graded well on the generated register (below). Run on the demo
database before wiring it in, it **failed**: it proposed 6,086 links among 5,998 records, and
4,354 of them joined two StatsBomb records. Each StatsBomb id is one record, so those are
certainly two different people. With no labels, the fit had settled on "same first name"
instead of "same person": a shared "José" or "Carlos" was worth more than a conflicting date of
birth. Four changes were tried, each checked on the same export:

| change | links | two StatsBomb records (certainly wrong) |
| --- | --- | --- |
| #117 as merged | 6,086 | 4,354 |
| u from random pairs, rest still by EM over the candidates | 9,719 | 7,261 |
| the share of true pairs over every pair, not over the candidates | 1,687 | 768 |
| and the given name left out of the name field | 1,017 | 284 |
| and m measured on the calibration seeds (#118) | 731 | 84 |

Two things that sounded right did not help, and are not in the engine: splitting the name level
by how rare the shared word is (rare or common), and u from random pairs while still sharing
true pairs over the candidates. The second was a mistake: u from random pairs needs the share
over every pair, and mixing the two linked more people, not fewer. (The table's first four
rows use the threshold 0.8 of #117, the last 0.5; at 0.8 the last gives 712 and 80.)

### How it is graded

Two worlds from the same generated datasets. *As generated*: the planted duplicates. *Hard*
(`ml/identity/hard.py`): the same datasets with, independently, half the duplicate clones
spelled in Latin, 40% without a date of birth and 40% at another club; and, so that none of
this is a give-away, 15% of ordinary players spelled in Latin and 10% without a date. Latin
spellings come from the real-world spellings in apps/api/tests/name_spellings.py, **only the
held-out half and the fresh set**, since the name matcher was written looking at the other half.
The generator is untouched. m and the link threshold come from the calibration seeds only:
every threshold from 0.3 to 0.7 gave the best mean F1 there (0.986 in both worlds), and the
middle of that plateau, 0.5, was taken. The reported seeds were run once.

**Results, the 20 reported seeds (20260827, 7, 99, 404, 555, 1000 to 1014), 240 true pairs,
threshold 0.5:**

| | pairs found | wrong | missed | precision | recall | F1 | per person (B-cubed) F1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| *as generated* | | | | | | | |
| duplicate v1 | 223 | 0 | 17 | 1.000 | 0.929 | **0.963** | 0.981 |
| engine, no labels | 223 | 5 | 17 | 0.978 | 0.929 | 0.953 | 0.978 |
| **engine, now** | 223 | 0 | 17 | 1.000 | 0.929 | **0.963** | 0.981 |
| *hard* | | | | | | | |
| duplicate v1 | 89 | 0 | 151 | 1.000 | 0.371 | 0.541 | 0.812 |
| engine, no labels | 221 | 36 | 19 | 0.860 | 0.921 | 0.889 | 0.955 |
| **engine, now** | 217 | 7 | 23 | 0.969 | 0.904 | **0.935** | **0.970** |

The history of the engine's hard-world score, each version run once on these seeds:

| version | hard F1 | wrong | as generated F1 |
| --- | --- | --- | --- |
| #117: no labels, the given name in both fields, threshold 0.8 | 0.899 | 27 | 0.953 |
| #118: m measured on the calibration seeds, threshold 0.5 | 0.937 | 6 | 0.963 |
| now: and the anchors in m for nationality and club, and term frequency | 0.935 | 7 | 0.963 |

The last change cost one wrong link in the hard world. It makes a nationality disagreement
weaker evidence of two people (it is, on real data: below), so one more pair of different
people who share a name got linked. The term-frequency adjustment changes nothing on generated
data, which has no rare surnames to speak of; it was kept because it ties on the calibration
seeds and links more real pairs.

Recall in the hard world by what the duplicate clone had changed (a clone can have several):

| changed | pairs | v1 | no labels | now |
| --- | --- | --- | --- | --- |
| nothing | 64 | 92.2% | 92.2% | 92.2% |
| spelled in Latin | 82 | 0.0% | 85.4% | 80.5% |
| no date of birth | 95 | 0.0% | 91.6% | 89.5% |
| at another club | 97 | 30.9% | 92.8% | 91.8% |

What this says:

- **On the hard duplicates the engine finds what v1 cannot.** v1 finds no duplicate spelled in
  Latin or without a date of birth, because it compares Arabic letters and blocks on the birth
  year. The engine finds 80% and 90% of them, and its F1 is 0.935 against 0.541.
- **Measuring m bought precision for a little recall.** Wrong links in the hard world are 7,
  against 36 without labels and 27 in #117, and among the generated duplicates the engine makes
  no wrong link and ties v1. Latin recall is 80.5%, against 85.4% without labels and 81.7% in
  #117.
- Both miss the same number of generated duplicates (17): mostly a date with the day and month
  transposed **and** shifted by days, and names with a compound half dropped.

### On real data

There are no labelled real pairs yet, so three things stand in for them. All three run on an
export of the demo database (5,998 records: 3,382 StatsBomb, 2,119 FootyStats, 497 register),
made with ml/export_db.py and kept outside the repository.

**1. Certain mistakes.** Each StatsBomb id is one record, so a link between two StatsBomb
records is certainly two people. It is a floor on the mistakes, not a precision: wrong
FootyStats-StatsBomb links are not counted.

**2. Anchor pairs** (`ml/identity/labels.py`, `anchors`): a FootyStats and a StatsBomb record
with the same full name, of two words or more, held by one record in each source. There are
453; almost all are one player. They are chosen by the name alone, so they say how true
cross-source pairs behave on everything else. **21 of them (4.6%) record different
nationalities**: StatsBomb records the national team a player represents, FootyStats usually
the country of birth (Mazraoui is Morocco in one and the Netherlands in the other, Mbeumo
Cameroon and France, Lookman Nigeria and England). The generated data never varies
nationality, so before this the engine took a disagreement as near proof of two people. That
matters most for NorthStar's diaspora tier, which is exactly these players: Egyptian by
eligibility, another nationality by birth. Anchors measure recall on easy pairs, not precision.

`--real-export`, at 0.5 (the no-labels fit is unstable here: it gives a few dozen links more or
fewer from run to run, as Python orders sets differently):

| | links | certainly wrong | FootyStats-StatsBomb | FootyStats-FootyStats | anchors linked | of them, nationalities differ |
| --- | --- | --- | --- | --- | --- | --- |
| no labels | about 10,950 | about 8,950 | about 1,870 | 65 | 447 of 453 | 21 of 21 |
| #118 | 731 | 84 | 596 | 43 | 439 of 453 | 7 of 21 |
| now | 743 | 86 | 605 | 44 | **444 of 453** | **12 of 21** |

- The no-labels fit links every anchor because it links nearly everything (8,950 certain
  mistakes).
- Now: five more anchors and five more dual nationals linked, for two more certain mistakes.
  Nine dual nationals are still missed: a two-word name with no date of birth on the StatsBomb
  side and a different nationality is, to the model, too little evidence.
- **The 86 certain mistakes**: of 15 read by hand, most share a given name and part of a
  Spanish or Portuguese double surname ("Juan Francisco Moreno Fuertes" and "Juan Francisco
  García García"), or are brothers with one surname (the Milinković-Savić brothers).
- **The FootyStats-FootyStats links are mostly real duplicates in FootyStats.** Of 15 read by
  hand, 13 have the same date of birth on both records and are the same player under two
  FootyStats ids ("Evan Ferguson" and "Evan Joe Ferguson"): a finding about the source. The
  other 2 have no date on one record, and one may well be wrong: there are two professional
  footballers called Aaron Ramsey.

**3. Labels, the real measurement** (`ml/run_identity_labels.py`, `docs/identity-labelling.md`).
Candidate pairs are split by what the engine made of them, and a random sample is drawn from
each: 50 of the 673 strong links (0.9 and above), all 39 weaker links, 50 of the 69 pairs not
linked whose whole name after the given name matches, and 50 of the 2,563 not linked that share
most of the name. A person marks each pair same, different or unsure, **without seeing the
engine's score**. Each stratum is weighted by its size, which gives precision and recall on real
players; the 95% intervals come from posterior draws of each stratum's share. Pairs sharing
less than most of the name are taken to be different people, so recall is over the sampled
strata. The integrity board's decisions are counted beside it, not in it: reviewers choose
which cases to decide, so they are not a random sample.

All 189 pairs are labelled (66 same, 123 different, none unsure), from public career records:
clubs, national teams and dates of birth. They were labelled with an AI assistant, and a second
pass on 30 of them, checked against those records without the first labels in view, agreed on
all 30. That is one labeller twice, not two labellers, so it shows the labels are consistent,
not that a second person would agree.

```bash
python -m ml.run_identity_labels score --labels D:/northstar-data/identity-labels
```

| stratum | size | labelled | same | share (95% interval) |
| --- | --- | --- | --- | --- |
| linked, 0.9 and above | 673 | 50 | 45 | 90.0% (78.6% to 95.7%) |
| linked, under 0.9 | 39 | 39 | 8 | 20.5% (10.8% to 35.5%) |
| not linked, whole name after the given name matches | 69 | 50 | 13 | 26.0% (15.9% to 39.6%) |
| not linked, most of the name matches | 2,563 | 50 | 0 | 0.0% (0.0% to 7.1%) |

**On real players the engine's precision is 86.2% (76.4% to 92.1%) and its recall 97.2% (80.5%
to 97.8%).**

- **Weak links are mostly wrong.** Only 8 of the 39 links under 0.9 are one player. A link
  under 0.9 should go to a reviewer, never be merged on its own.
- **The 5 wrong strong links** share a given name and one surname (David Silva and David López
  Silva, Nicolás Ibáñez and Nicolás Tagliafico), or are two players with one name (the two
  Aaron Ramseys).
- **The missed pairs are the diaspora tier.** Of the 13 missed true pairs, 9 are players born
  in one country who play for another (Mbeumo, Haller, Semenyo, Souttar, Diop): the two sources
  record different nationalities and the StatsBomb record has no date of birth to outweigh it.
  Three are one player under two FootyStats ids with birth dates months apart, and one is Kyle
  Walker under his full and his short name. This is the
  case NorthStar most needs, and the next fix should go there.

**A fix tried for them, not adopted (2026-12-03).** The name matcher reads by sound, so Arabic
meets Latin; it also lets "Juraj Kucka" meet "Coke" and "Tim Krul" meet "Tom Carroll", as
strongly as an identical spelling. The missed dual nationals are all spelled identically, so the
name and given-name levels were split into spelled the same and only sounding the same, with m
refitted on the calibration seeds. A new engine is scored on the sample drawn for the old one with
`rescore` (below), which given the old engine's links returns the published estimate exactly.

| | before | with the split |
| --- | --- | --- |
| real labels: precision, recall | 86.2%, 97.6% | 86.4%, 98.5% |
| real anchors with different nationalities, linked | 14 of 21 | 18 of 21 |
| real links certainly wrong (two StatsBomb records) | 86 | 112 |
| generated hard world, Latin clones found | 80.5% | 79.3% |
| diaspora submissions: Latin spelling caught, day and month swapped caught | 99%, 88% | 93%, 62% |

It finds four more dual nationals, and pays for them in more links between different players
who share a spelling, and in weaker Arabic-to-Latin matching, which the diaspora submission
check depends on. Not adopted. The missing evidence is a date of birth on the StatsBomb side;
more weight on the name cannot stand in for it.

```bash
python -m ml.run_identity_labels rescore --labels D:/northstar-data/identity-labels \
    --export D:/northstar-data/export-dec03       # the engine as it is now, on the labelled sample
```

The labels point at record ids, so `--export` must be the export the sample was drawn from (here
the demo database of 2026-12-03, before it was regenerated).

A bug this surfaced, fixed here: app/names.py looped forever on a Latin word with a y after a
y read as a vowel ("Pryyma", a StatsBomb player). Any name search that met that name hung the
API worker; the first run of the engine on the demo database ran out of memory on it.

## Diaspora submission checks

```bash
python -m ml.run_submission_eval            # the reporting seeds, the numbers below
python -m ml.run_submission_eval --tune     # the calibration seeds 101, 202 and 303
```

Decision 0011. When a player abroad is submitted, two checks built on the identity engine tell
the federation reviewer whether the person is already on record
(`ml/identity/submissions.py`, the code the API runs):

- **likely the same person**: the engine's link threshold, or the same name born within a week;
- **same name, different date of birth**: the same full name and given name, born more than a
  week and at most three years apart. Possible age misrepresentation, or two people of one
  name.

**How it is graded.** `ml/submission_eval.py` takes a generated register of 1,060 players
(the generator at 1,000, with its planted duplicates) and plants submissions with known
answers:
- **on record**: a player submitted again, half of them in Latin letters (the held-out
  spellings), some with a typing slip or day and month swapped;
- **age fraud**: a player with a date of birth 1 to 36 months later;
- **sibling**: another given name, born the same day (twins) or 9 to 30 months apart;
- **namesake**: another person of exactly the same name, born 1 to 10 years apart;
- **new**: names recombined from the register's own words, nobody's name on record.

Nothing is tuned: the link threshold and the week are the engine's. Five reporting seeds
(20260827, 7, 99, 404, 555), 1,300 plants:

| check | precision | recall | F1 |
| --- | --- | --- | --- |
| likely the same person (on-record plants) | 0.887 | 0.993 | 0.937 |
| same name, different date (age-fraud plants) | 0.825 | 0.920 | 0.870 |

- **A player on record is shown to the reviewer** by one check or the other in 483 of 500
  plants (97%). Arabic as on record and Latin letters are found alike (99% and 99%), and so are
  typing slips (50 of 50). Day and month swapped: 14 of 16.
- **Someone new raises anything** in 1 of 500 plants.
- **The false alarms are siblings and namesakes, and they are the reviewer's to resolve.**
  Twins (same family name, same birthday) are named "likely the same person" in 38 of 41:
  the engine weighs a different given name less than an exact date and family name together.
  Other siblings: never. A namesake born within three years is named by the date check in 35
  of 44, by design, since it cannot tell a namesake from a fraud; born further apart, never (0
  of 106). The plant mix sets the precision: real registers have fewer twins than 30% of
  siblings, and how many exact namesakes a register holds is not known.
- **Age fraud by size**: 1 to 6 months 28 of 31, 7 to 12 months 26 of 28, 13 to 24 months 65 of
  67, 25 to 36 months 65 of 74. In Latin letters 66 of 76, against 118 of 124 in Arabic.

**What the three-year window bought.** The engine does not compare records born more than a
year apart (its blocking). Built that way first, the date check missed 31 of the 48 frauds of
13 to 24 months on the calibration seeds, so it now looks up to three years apart. Three is a
judgment, wide enough for a player passed off as a year group or two younger, and was not
fitted on any seed. On the reporting
seeds, with the engine's blocking only, it found 77 of 200 frauds (recall 0.385, precision
0.811, F1 0.522), none of 25 to 36 months, and named 13 of 150 namesakes; with the window, 184
of 200 (F1 0.870) and 35 namesakes.

**Limits.** The register and the names are generated; real registers have their own share of
namesakes and twins, and the Latin spellings are a fixed table. A fraud with a changed name as
well as a changed date is not caught by either check. Validation and the numbers check are
deterministic and tested, not graded.

## Player similarity, professionals ("plays most like")

```bash
python -m ml.run_style_eval --data-dir <StatsBomb open data folder>
```

The scouting report lists the professionals whose season looks most like a player's
(`ml/pro/style.py`): the position group's statistics per 90 (or as a share), each standardised
across the group, compared by cosine similarity. Style, not level.

**The test** (`ml/pro/style_eval.py`, decided before it was run): split each complete 2015/16
league season (Premier League, La Liga, Serie A, Ligue 1, StatsBomb open data) at the date
halfway through its matches. For every player with 450 or more minutes in both halves at one
club, compare their first half with every second half in their position group. If the method
measures style, their own second half should come near the top; if it measured noise, it would
sit at a random rank. The halves use the loader's own aggregation and StatsBomb's published xG.

| position group | players | own half 1st | in top 5 | in top 10 | median rank | random: top 5 | random: median rank |
| --- | --- | --- | --- | --- | --- | --- | --- |
| strikers | 131 | 26.0% | **56.5%** | 64.1% | 4 | 3.8% | 66 |
| central midfielders | 126 | 23.8% | **53.2%** | 68.3% | 5 | 4.0% | 63.5 |
| wingers | 152 | 21.7% | **49.3%** | 60.5% | 6 | 3.3% | 76.5 |
| holding midfielders | 150 | 21.3% | **46.7%** | 60.7% | 6 | 3.3% | 75.5 |
| full backs | 187 | 17.6% | **43.3%** | 56.1% | 7 | 2.7% | 94 |
| centre backs | 216 | 4.6% | **20.8%** | 30.6% | 26.5 | 2.3% | 108.5 |
| **all** | **962** | **17.9%** | **42.8%** | **54.5%** | **8** | 3.1% | 76.5 |

A player's own other half is in the five closest 42.8% of the time, against 3.1% by chance,
and is the single closest 17.9% of the time, against 0.6%. So the list reflects how a player
plays, not noise.

- **Centre backs are the weak group**: their own half is in the top five only 20.8% of the
  time (still nine times chance). Their statistics are the ones team gap analysis already
  marks as repeating poorly between half seasons (tackles, interceptions, clearances, duels,
  aerials). A centre back's "plays most like" list deserves the least weight.
- **Half seasons are a harder test than the app's use.** The app compares whole seasons with
  900 or more minutes, so its rates are steadier than these 450-minute halves.
- **It says the method finds the same player again, not that its other names are good
  matches.** That would need a scout's judgement of the lists, which we do not have.
- Players who changed club in the season are left out: their two halves may be two roles.

## Player similarity

```bash
python -m ml.run_similarity_eval --seed-sweep 101 202 303                              # tuning
python -m ml.run_similarity_eval --seed-sweep 20260827 7 99 404 555                    # reported
python -m ml.run_similarity_eval --seed-sweep 20260827 7 99 404 555 $(seq 1000 1014)   # 20 seeds
```

"Players like this one", for football and table tennis (`ml/similarity.py`). Each player's
profile is their own record scaled to the time played: football per 90 minutes (shots, shots
on target, goals, assists, key passes, tackles, passes attempted, distance) plus pass
completion; table tennis per set (service winners, unforced errors) plus the share of points
and sets won. Each statistic is standardised within the sport and players are compared by
distance, only within the same sport and gender. A profile needs 450 minutes or 20 sets on
record, skips rows the sport module says cannot be true and rows the opponent's own row
contradicts, and never reads position or the answer key. Standard library only.

**What it can be graded on, and what not.** The generator draws a footballer's statistics from
their position and one hidden number, ability, which scales only shots and key passes; a
table tennis player's from ability alone. So in this data "similar" can only mean the same
role and the same level, and those are the two things graded. Real players differ in style in
ways this data does not have; nothing here says how well it finds that. The statistic list
and K = 5 were fixed before the first run and nothing was tuned.

Pooled over 20 seeds (the five reported seeds alone, and the tuning seeds, agree within a few
points):

| | the 5 most similar players | chance or random | the obvious single number | best possible |
| --- | --- | --- | --- | --- |
| football, same kind of position (never read) | **66%** | 28% | | |
| football, level: share of the gap from random to best | **55%** | 0% | 30% (shots per 90) | 100% |
| table tennis, level | **85%** | 0% | 72% (share of points won) | 100% |
| table tennis, same playing style (not used by the generator) | 27% | 26% | | |

(Shots per 90 alone was first written here as 27%; the command printed 26% then and now. A
transcription slip, found by the results check and corrected 2026-11-22.)

Read it this way:

- **It finds role.** Without reading position, two in three of a footballer's most similar
  players play the same kind of position, against fewer than three in ten by chance. Passing,
  tackling and distance give a role away. (Nearly three in four, 73%, before football skills:
  skill now varies within a position, so style says a little less about position.)
- **It beats the obvious single number on level, in both sports**, but in football only
  by more since football skills: it closes 55% of the gap between random and perfect (37%
  before, when only shots and key passes carried ability). Shots per 90 alone closes 30%.
- **It does not find what is not there.** Playing style in table tennis is recorded but the
  generator never uses it, and the most similar players share a style at chance. A method that
  beat chance there would be fitting noise.
- **Table tennis level comes mostly from the share of points won**, which is close to what the
  rating in the previous section measures, against opponents of any strength. The rating is
  the better number for level; similarity adds which kind of player.

## Find the next pro (academy players with a professional's style)

`ml/next_pro.py`, shown on a professional's profile as "Find the next <name>". Each side is
standardised against its own peers (a pro against league players of the same position group;
an academy player against academy players of the same position group, sex and age year), and the
two are compared by a weighted cosine similarity on the statistics both data sets have: goals,
assists, shots, shots on target, key passes, passes and tackles per 90, pass completion, shot
accuracy, and lightly height. The position weights were set by hand, not tuned on any seed.

There is no answer key for "this child plays like that professional", so whether a match is
right cannot be measured. What is measured is whether the list follows the professional's style
or chance: each pro's season is built in two halves, the ten closest academy players are found
from each half, and the share on both lists is compared with two random draws of ten from the
same academy position group.

```
python -m ml.next_pro_eval
 seed  pros  overlap of top 10  by chance
  101   164             66.3%      46.0%
  202   158             61.1%      34.1%
  303   163             61.2%      37.9%
  404   153             58.6%      39.2%
  505   159             60.3%      36.8%
```

About six of ten names stay when the half season changes, against about four by chance: above
chance, far from fixed. Height is not in this check (the evaluation data has no pro heights).

### Limits

- The academy record has no dribbles, headers, interceptions, saves or speed in matches, so
  defenders are compared on tackles and passing only and goalkeepers are not matched.
- FootyStats seasons (`season_basic.v1`) have no shots or passes, so a professional with only
  those gets a note, not a list.
- The synthetic academy now gives each child five separate football skills (finishing, creating,
  passing, defending, physical) that develop with age (#134), so two children of the same level
  can play differently and "style" is more than level within the position. With those skills the
  overlap rose on four seeds of five (mean 59.5% before, 61.5% now, against 38.8% by chance), so
  the lists follow style a little more closely. They are still far from fixed: about four names
  in ten change with the half season. The skills are our own invention, so real records may hold
  more style, or less, than this data does.
- A high match says two styles are alike, not that the child will reach the professional's level.

## Assistant

```bash
cd apps/api
python -m eval.run_assistant_eval --split dev  --model qwen2.5:3b    # what the prompt was tuned on
python -m eval.run_assistant_eval --split test --model qwen2.5:3b    # held out, reported
```

The Ask screen takes a question in English or Arabic (`apps/api/app/services/assistant.py`).
A local model **reads** the question into a fixed form: what kind of question it is (best in a
group, one player, players like one player, a comparison, or none of these), and the sport,
gender, position group, ages, statistic and player names it mentions. The platform then
**answers** it with the services the other screens use, as the person asking. The model writes
no part of the answer, so the only thing to measure is how often it reads the question right.

A reading counts as right when everything that changes the answer is right. Both sides are
compared after the assistant's own defaults (no sport means football, and football means
boys and men), and names are compared ignoring case, spacing and order. There are 72 questions
with known readings (`apps/api/eval/assistant_questions.json`), a quarter of them in Egyptian
Arabic, in two halves of 36. The prompt was written against `dev`. `test` was written at the
same time, before any run, and was scored only after the prompt was final.

| | dev | **test (held out)** | seconds per question, median on test |
| --- | --- | --- | --- |
| qwen2.5:3b, first prompt | 11 of 36 (31%) | | 1.7 (on dev) |
| qwen2.5:7b, first prompt | 31 of 36 (86%) | | 18.9 (on dev) |
| **qwen2.5:3b, final** | 33 of 36 (92%) | **32 of 36 (89%)** | **1.9** |
| qwen2.5:7b, final | | 33 of 36 (92%) | 14.5 |

Three changes took the 3B model from 31% to 92% on dev:

1. **Consistency rules on its own reading.** A question with no player names cannot be about
   one player or a comparison, so it becomes "best in a group" when it names a statistic, a
   position, a sport, a gender or an age, and "none of these" otherwise. Two or more names make
   a comparison. These rules do not guess at the question; they make the model's reading agree
   with itself.
2. **Ages by fixed rule, not by the model.** "Under 16" means 15 and under, "U14" 13 and
   under, "over 16" 17 and over, "16+" 16 and over, and the Arabic forms (تحت، فوق، سنة, with
   Arabic digits) likewise. The model's commonest mistake on dev was "under 16" read as "aged
   15".
3. **Eight worked examples** in the prompt, written for it: none is a question from either half.

**The 3B model is the default, and the 7B is not, on purpose.** On the held-out half the 7B
gets one more question right and takes almost eight times as long. The 3B fits wholly in a
4 GB GPU; the 7B does not and runs half on the CPU. A question box that answers in two seconds
is used; one that takes fifteen is not. `OLLAMA_ASSISTANT_MODEL` changes it.

What it still gets wrong, on the held-out half (all four are visible on the screen, under "How
this was read", and every answer links to the screen where the filters can be set by hand):

- a statistic close to the one meant: "set up the most goals" read as key passes instead of
  assists; "busiest passers" as key passes instead of passes attempted;
- "most creative players aged 15" also narrowed to midfielders, which the question did not say;
- an Arabic name shortened ("فارس إسلام فؤاد" read as "إسماعيل فؤاد"), which then matches the
  wrong player or none. The screen says which name it looked for.

One mistake the scoring hid: it counted a football question read as "girls" as right, since
football registers boys and men only, but the screen answered it with an error. Trying the
screen found it ("مين أحسن هداف تحت ١٦ سنة"). The assistant now drops a gender read into a
sport that registers one, so the screen does what the scoring assumed.

Not measured: whether people phrase questions the way these 72 do. They were written by one
person who knew the system, so the real rate on a scout's own words is likely lower.

### Breakouts and late bloomers (added 2026-11-09)

The Ask screen also answers "who broke out this season" (the breakout detector's list) and
"who are the late bloomers" (the late-bloomer flags, for the roles that may see flags). Eight
new questions were added to each half before any run, a quarter of them in Arabic, so the set
is now 88.

These two are recognised **by rule, not by the model** (`TOPICS` in
`apps/api/app/services/assistant.py`): words like "breakout", "stepped up", "late bloomer",
"behind in growth", ظهر and تأخر, and only when no player is named. Teaching them to the
model was tried first, on dev only, and cost it old readings:

| on dev (44 questions) | the 36 old | the 8 new | all |
| --- | --- | --- | --- |
| model taught both, two new worked examples | 30 | 8 | 38 of 44 |
| the same, plus "scorers and players are not positions" | 30 | 8 | 38 of 44 |
| the same, the two examples placed first | 30 | 8 | 38 of 44 |
| model told of both, no new examples | 30 | 6 | 36 of 44 |
| **model unchanged, the two by rule** | **33** | **8** | **41 of 44 (93%)** |

So the model's prompt is unchanged, and so are its readings of the 72 old questions. On the
held-out half:

| qwen2.5:3b, on test | the 36 old | the 8 new | all | seconds per question, median |
| --- | --- | --- | --- | --- |
| before | 32 | | 32 of 36 (89%) | 1.4 |
| **after** | **32** | **5** | **37 of 44 (84%)** | **1.7** |

The overall rate fell because the new questions are harder for a rule than the old ones were
for the model, not because an old reading changed. The rule missed three held-out phrasings
whose words were not on its list: "who has made a big jump", "الاكتشافات الجديدة" (the new
discoveries) and "small for their age now but could grow into it". Those were left off on
purpose: the same person wrote both halves, and adding words seen only in the held-out half
would have made its score a dev score. A missed one falls through to the model, which reads it
as a best-in-a-group question or as none of these, and the screen says so under "How this was
read".

The timings above are on the GPU (`docker/docker-compose.gpu.yml`). On the CPU alone the same
run took a median of 8 to 11 seconds a question, and its held-out score was 30 of 36 instead
of 32: the model's arithmetic is not identical on the two, so a reported number names the
hardware it was measured on.

### Without the model: fixed rules (added 2026-11-11)

```bash
cd apps/api
python -m eval.run_assistant_eval --split dev  --reader rules
python -m eval.run_assistant_eval --split test --reader rules
```

When Ollama is not running, or `ASSISTANT_READER=rules` is set, the questions are read by word
lists and patterns instead (`apps/api/app/services/rule_reader.py`), so Ask still answers on a
machine where the model is missing or too slow. The rules fill in the same form and go through
the same cleaning and the same age and flag-list rules as the model's reading, and the screen
says "Question read by fixed rules".

The word lists were written from the field descriptions in the model's prompt and the dev
questions, without reading the held-out half.

| reader | dev (44) | test, held out (44) |
| --- | --- | --- |
| qwen2.5:3b, GPU | 41 | **37 (84%)** |
| fixed rules, first and only clean held-out run | 44 | **32 (73%)** |
| fixed rules, after one bug fix found on that run | 44 | 34 (77%) |

The dev score is perfect because the rules were written against those questions; it says
nothing about questions the rules have not seen. **32 of 44 is the held-out score to quote.**
Writing up its misses showed a bug, not a gap in the word lists: the word that introduces an
Arabic name, "بين" (between), was also matched at the end of "لاعبين" (players), so two
questions read the wrong words as a name. Matching it as a whole word fixed both. Because the
bug was found on the held-out half, 34 is no longer a clean held-out number, and it is shown
for what it is. No word was added after the test run.

Of the 10 misses left, 5 are the intent, 4 the statistic and 1 the position ("CDMs", a plural
code). Three are the same flag-list phrasings the model path misses too. The two that matter
most: "how much is Hossam Adel worth" and "what did the coach say about Ali Adel" are read as
questions about that player, so they get his card instead of "not a question these records
answer". No number is invented either way, and the reading is printed above the answer.

So the rules are a fallback for a demo, not a replacement for the model. Reading a question
takes under a millisecond; a whole request with Ollama stopped took about 4 seconds, measured
on the local stack.

### Professional league seasons (added 2026-11-20)

Ask now also answers "who leads a league season" on what FootyStats publishes per player
(decision 0009): goals, assists, goals per 90, assists per 90, minutes and appearances, for one
league and season, optionally one position group (FootyStats' own label for that season) and an
age range (age on the season's first day). The ranking is `apps/api/app/services/pro_leaders.py`.
Per 90 is ranked only from 450 minutes, and the answer says how many players that left out.
A statistic FootyStats does not publish for players (xG, shots, chances created, passes,
tackles, distance) is answered with that reason, not with a ranking of something else.

46 new questions were added before any run, 23 per half, 6 per half in Egyptian Arabic or mixed
Arabic and English, some misspelt ("premier leage", "premiere league"). Each is marked
`"tier": "pro"`, and the scorer now prints youth and pro separately.

**Read by rule, not by the model.** A question is about a league season when it names a league
or a season, or asks per 90 or for xG, and no player. The league, the season and the more
exact statistic (per 90, minutes, appearances, xG) are then read by rule (`pro_in` in
`apps/api/app/services/assistant.py`), on top of the reader's own statistic, position and the
age rule. The model's prompt and worked examples are unchanged, on purpose: the last time the
model was taught new kinds of question it lost three old readings on dev (the breakouts table
above), and leagues and seasons are a short list with fixed spellings, like ages. So the
model's readings of the 88 academy questions cannot have moved.

The rules were written from the dev questions and scored 67 of 67 on dev on their first run,
so nothing was tuned. Then the held-out half was run once:

| reader | dev, youth | dev, pro | **test, youth** | **test, pro (held out)** |
| --- | --- | --- | --- | --- |
| fixed rules, before | 44 of 44 | | 34 of 44 | |
| **fixed rules, after** | 44 of 44 | 23 of 23 | **34 of 44** | **21 of 23 (91%)** |
| **qwen2.5:3b, after** (Colab T4 GPU) | not run | not run | **37 of 44** | **12 of 23 (52%)** |

The youth score did not move, and the same ten academy questions are missed. Reading a
question by rule takes under a millisecond, the same as before. The two pro misses on the
held-out half:

- "Premier League 2022/23 top goalscorers": "goalscorers" as one word is in no word list, so no
  statistic was read and the answer asks which statistic.
- "مين صنع أكتر أهداف في الدوري المصري" (who made the most goals): "صنع أهداف" means assists,
  and was read as goals.

Both are left as they are: they were found on the held-out half. Also found while writing the
tests, not on either half: "سجل" (scored) is in no word list either.

**With the model reading (qwen2.5:3b), the held-out pro score is 12 of 23, much lower than
the rules' 21.** It was run once, on a free Google Colab T4 GPU (2026-11-21), because the
laptop it was first tried on (a 2012 Core i5 with no usable GPU) took 6.5 minutes for one
question. The seconds per question were not captured, and a Colab T4 is not the GPU the
earlier timings were measured on, so no speed is reported for it. The youth score is 37 of 44,
the same as before the change, as expected with an unchanged prompt.

Why the model does worse on pro questions: in 10 of the 11 pro misses it reads a position the
question never says, "forward" for scorers and "midfielder" for assists or passes ("Premier
League 2022/23 top goalscorers" read as forwards only). The rules read no position unless one
is named. The other miss is "هداف الدوري الإنجليزي موسم 2019/20", read as an academy
question. The same habit shows on the academy half ("most creative players aged 15" read as
midfielders only), so it is the model's, not the pro rules'.

The obvious fix is to take the position from the question's own words (the rule reader's
position list) for pro questions instead of from the model. It was found on the held-out half,
so it is not made here: it would have to be tried on dev, and a later held-out score would no
longer be clean. Until then the reading is printed under "How this was read", so a narrowed
answer says so on screen.

#### The position fix, scored on a fresh held-out set (added 2026-11-21)

The fix above is now made, for pro questions only: their position group comes from the
question's own words (`rule_reader.position_in`), never from the model. "Top scorers" is no
longer narrowed to forwards; "top scoring defenders" still means defenders. Academy questions
are untouched.

The first held-out half had already been scored for this change, so 23 new pro questions
(`test2` in `apps/api/eval/assistant_questions.json`, 6 in Arabic or mixed) were written and
committed **before** the fix. Each reader was then run once on them:

| on Colab T4 GPU, qwen2.5:3b | dev, youth (44) | dev, pro (23) | **test2, pro (held out)** | seconds per question, median |
| --- | --- | --- | --- | --- |
| model, with the fix | 40 | 23 | **23 of 23 (100%)** | 0.7 (test2), 0.8 (dev) |
| fixed rules, same code | 44 | 23 | **20 of 23 (87%)** | under 0.01 |

So with the model reading, the pro questions went from 12 of 23 to 23 of 23 on held-out
questions it was not tuned on. The rules' three misses are words not on their lists:
"goalscorer", "scored" and "جوانات" (Egyptian slang for goals). They were found on `test2`,
so they are left as they are.

Two caveats. 23 questions is a small set: 23 of 23 says the remaining error rate is low, not
zero. And the youth dev score here, 40 of 44, is one lower than the published 41 on the
earlier GPU. The academy path is unchanged by this fix, so the difference is the hardware (the
same effect as the CPU runs above). Two of those four youth misses are the same habit the fix
removed for pro questions ("top scorers aged 16 and over" read as forwards). Fixing it for
academy questions too is the next step; it needs a fresh academy held-out set first.

One more fix came after these runs. Typing a question on Colab showed that "هداف الدوري انجليزي
مهاجم" (the English league's top scorer, striker) was read as an academy question, because the
league words only knew the Arabic forms with the article (الإنجليزي). The league words now also
match انجليزي, إنجلترا and مكسيكي without it (test in `apps/api/tests/test_pro_leaders.py`). This
question was not in any eval split, and the held-out sets were not re-run after the change; the
rules still read all 67 dev questions right.

#### Review fixes, scored on a third held-out set (added 2026-11-22)

The first review found three faults that no eval question covered:

1. A nationality was read as a league. "Top Egyptian scorers in the Premier League" was answered
   about the Egyptian league, and a player named المصري (El-Masry, a common family name) was
   dropped from the question as if he were the league.
2. "Per 90" alone made a question a league question, though academy rankings are per 90 too.
   "Most goals per 90 under 16" went to the latest Premier League season.
3. A player whose FootyStats season is split across two ids, once merged, would be listed twice
   with part totals.

The fixes: league words now match only league names ("Egyptian Premier League", "الدوري
المصري", "الدوري الممتاز", "in Egypt"), never the nationality alone. A name is dropped only when
the whole of it is a league. Only a named league or season makes a question a league question.
A nationality word outside a league name keeps only Egypt-eligible players
(`Player.is_egypt_eligible`), with the reading field `egypt_eligible`. Entries for one player in
one season are added up before ranking (`pro_leaders.combine`).

`test3`, 23 fresh questions on exactly these cases (11 academy or named player, 12 league), was
written and committed before the fixes. The rules reader was run on it once:

| fixed rules | dev (67) | `test` (67) | `test2` (23) | **`test3` (23, held out)** |
| --- | --- | --- | --- | --- |
| after the review fixes | 67 | 55 (youth 34, pro 21) | 20 | **22 of 23 (96%)** |

The one miss is "stats for Youssef El-Masry": the rules read the name as "Youssef El", because
their name finder stops at a hyphen. That is an older limit of the rules' name finder, not this
change, and it is left as found. The dev, `test` and `test2` scores did not move. The model
(qwen2.5:3b) has not been run on `test3` yet; that needs the Colab T4 again.

### Arabic answers, governorates, and what was not used (added 2026-12-06)

- **A question in Arabic is answered in Arabic.** The assistant writes each sentence in both
  languages from the same service results (`apps/api/app/services/arabic.py`), so the numbers
  are the same. Text another service wrote (a population, a late-bloomer or breakout reason) is
  rewritten only by its fixed pattern. Anything else stays in English: the scouting report's
  summary, and the error messages from Explore and league leaders.
- **A governorate narrows a "best in a group" list** ("أحسن مهاجم في أسيوط"). It is read by
  rule for both readers. Only the list is narrowed; each percentile is still among the whole
  group. Several governorates, or an area such as الصعيد, narrow nothing and the answer says so.
- **What the records do not hold is said, not dropped**: speed, dribbling, headers, size and
  strength, the stronger foot, and left or right.

None of these is a field the eval scores, and the rules-reader scores did not move: dev 67,
`test` 55, `test2` 20, `test3` 22, the same on `main` and on this branch.

## Relative age audit

Children born early in the selection year are older, bigger and more mature than team-mates
born late in it, and youth selection follows that advantage (Cobley et al. 2009). The most
recent review of machine learning for talent identification asks that every model be audited
by birth quarter (Tang et al. 2026). Both evaluations now do it, with no extra command:

```bash
python -m ml.run_eval --seed-sweep 20260827 7 99 404 555 $(seq 1000 1014)
python -m ml.run_forecast_eval --seed-sweep 20260827 7 99 404 555
```

Birth quarter is the calendar quarter of the **stated** date of birth, because age groups run
on the calendar year (the cutoff FIFA youth competitions use) and the stated date is all a
deployment has. The code is `evaluation/fairness.py`.

**What is measured.** For each detector, per quarter: recall, and the false positive rate
among players who are not positive, which is the fairness question that matters (is a child
without the condition more likely to be flagged because of when they were born?). A
chi-square test on the false positives says whether the rate differs by quarter. A sweep adds
the confusion counts over all datasets before testing, rather than averaging rates.

**It needs 20 datasets, not 5.** A dataset flags about 14 players, so one seed has only a
handful of false positives per quarter and five seeds are not enough to see even a real bias.
The harness carries a control that is biased on purpose, `baselines.shortest_for_birth_year`,
which compares each child with everyone born in the same calendar year, the textbook source
of the relative age effect. Before growth timing, over 5 seeds it flagged nearly three times as
many Q4 children as Q1 (19 against 7) and the test still said p = 0.41; with growth timing it
flags 22 against 5 and five seeds are enough (p = 0.011). Over 20 seeds it is caught
decisively either way. That control is how the
audit's "no difference" verdicts earn trust: they mean something only while the control is
still caught.

**Results, false positive rate by birth quarter, counts pooled over 20 datasets:**

| detector | Q1 Jan-Mar (oldest) | Q2 | Q3 | Q4 Oct-Dec (youngest) | chi-square, p |
| --- | --- | --- | --- | --- | --- |
| late_bloomer v1 | 2.3% | 2.8% | 2.5% | 2.6% | 0.45, p = 0.93 |
| baseline: shortest for age | 5.2% | 6.3% | 4.9% | 5.8% | 2.09, p = 0.55 |
| fraud: age misrepresentation (v2, with performance) | 1.2% | 0.7% | 1.2% | 0.7% | 2.38, p = 0.50 |
| fraud: age misrepresentation (v1, growth only) | 4.0% | 2.6% | 2.3% | 2.4% | 6.38, p = 0.095 |
| duplicate v1 | 0.0% | 0.0% | 0.0% | 0.0% | 0.00, p = 1.0 |
| **control: birth-year cohort** | **1.4%** | **2.0%** | **3.5%** | **4.1%** | **17.92, p < 0.001** |

No detector shows a detectable difference by quarter, and the biased control does. The
growth-only age-fraud rule (v1) was the closest call (p = 0.095), with the pattern to watch: the
oldest quarter accused most (4.0% against about 2.4%), the direction a relative age effect
would push. With performance evidence (v2, 2026-10-16) the rule accuses fewer than half as
many children in every quarter, the oldest quarter is no longer singled out (1.2%, the same as
Q3; Q2 and Q4 0.7%), and p = 0.50. In the what-if where early maturers also outplay their age
group (see "Age misrepresentation, v2") it is 2.0%, 1.7%, 1.7%, 1.6%, p = 0.92. (Before
football skills: v2 1.5%, 0.7%, 1.4%, 1.4%, p = 0.31; the what-if 2.2%, 1.6%, 2.3%, 2.4%,
p = 0.53.) (Measured before result tampering was scored apart: v1 p = 0.12 and 3.9% against
2.5%; v2 p = 0.28; the what-if 2.2%, 1.5%, 2.2%, 2.4%, p = 0.52. `python -m ml.run_age_bands`
prints both rules' rows, with `--performance-follows-maturity` for the what-if.) Real academies over-select both early-born and early-maturing boys, so this is still
the detector to re-audit first on real data. Before growth timing the closest call was the late-bloomer
detector (p = 0.12, with no relative age pattern); it is now flat (p = 0.93). What keeps the
detectors clean is a design choice made for other reasons: the height reference is bucketed by
exact age at each measurement (`features.height_z`), not by birth year, so a December child is
compared with children of the same age rather than with older team-mates.

**Forecasts by quarter.** Cohort velocity MAE, under 18 at origin, mean of five seeds: Q1
0.89 cm, Q2 0.97, Q3 0.97, Q4 0.91, with a bias within 0.1 cm of zero in every quarter. The
oldest quarter is forecast slightly best, but the youngest is not the worst, and the gaps are
smaller than the seed to seed spread, so there is no relative age pattern to report.

**What this cannot say.** The generator draws birth dates uniformly, so the synthetic
population has no relative age effect of its own. That is what makes this a clean test of the
models: any difference between quarters would come from them, not from the data. It does not
show how they would behave on a real academy, where Q1 children are over-represented and a
detector trained on past selection decisions could learn the bias. Recall by quarter is also
too noisy to test (positives per quarter are small even pooled), so only the false positive
rate is tested. Maturation, the other half of that review's recommendation, is now in the
data (every child has a maturity timing, see Growth timing above), but no detector yet
estimates a child's maturity directly; that is the maturity-offset work still on the board.

## The late-bloomer backtest

```bash
python -m ml.run_backtest --seed-sweep 20260827 7 99 404 555
python -m ml.run_backtest --seed-sweep 20260827 7 99 404 555 --players 1000
python -m ml.run_backtest --seed-sweep 20260827 7 99 404 555 --players 1000 --attrition
```

The question the project exists to answer: when an academy would have released a late bloomer
for being small, would the system have flagged them? The backtest goes back to past dates,
gives the detector only the data that existed on each one, and finds each player's **decision
moment**, the first date on which they fall in the **size cut**: the shortest quarter of their
sex among players aged 12 to 16 and measured in the last six months. The size cut stands in
for current practice. `ml/backtest.py` has the full definition, and every constant in it was
fixed before the first run.

**Result**, pooled over the five reported seeds at 1000 players each (the larger population
gives tighter intervals; the default 212 is in brackets):

| at the moment of the size cut | flagged |
| --- | --- |
| late bloomers the system had measured 3+ times | **41%**, 35 of 86, CI 31 to 51% (60%, 12 of 20) |
| other small players measured 3+ times | **22%**, 31 of 140, CI 16 to 30% (26%, 8 of 31) |
| late bloomers measured fewer than 3 times | **0%**, 0 of 113 (0 of 20) |

So the sentence the project can defend is:

> Of the late bloomers a size-based cut would have released, the system flagged about four in
> ten of those it had measured at least three times, against about one in five of the other
> small players. It could not flag any it had measured fewer than three times, and that was
> more than half of them.

This sentence has been weakened twice by making the data more realistic, and both times the
old number is kept here. Before growth timing (2026-10-16) it read "about half, against about
one in six" (47% against 16%); before the boys-only change, 46% against 10%. The gap between
late bloomers and other small boys is still there and its intervals do not overlap, but it is
smaller than it was: early- and late-maturing ordinary boys now look like late bloomers some of
the time, as they would in a real academy.

The last clause is the main practical finding. The detector needs a growth rate, and a growth
rate needs history, so **a player who is measured once on arrival and cut a few months later
cannot be helped by any model**. The fix is operational rather than statistical: measure every
player at intake and every few months after. The coach logging screen exists for that.

### The figure

```bash
python -m ml.figure_late_bloomer           # writes docs/figures/late-bloomer.svg
```

![A late bloomer at the moment of the size cut](../docs/figures/late-bloomer.svg)

One player from the default dataset, picked by a fixed rule rather than by eye: of the planted
football late bloomers the size cut reached and the detector flagged at that moment, the one
whose age at the cut is closest to 14. The caption carries the pooled rates above, so the
example is never read as "the system catches them all".

Two honest limits are drawn on the figure itself. The synthetic data follows each player for
at most 40 months, so his readings stop at 16; the dashed line after them is the growth the
generator planted (the answer key), which a real deployment would not have. And he does not
become a giant: he ends 2.1 cm below the median for men aged 21. That is the point. He was in
the shortest quarter at 14 because his growth came late, not because he would stay small, and
a cut on height alone would have released an ordinary adult as a small child.

The two sizes disagree more than their intervals suggest they should (41% against 60%). The
detector's thresholds were tuned on 212-player datasets, where the cohort reference is built
from fewer children, and they transfer imperfectly to a larger population. Reported rather than
retuned; the larger figure is the one to quote.

### What this means for a backtest on real data

A real dataset has no answer key. The backtest then scores against what can be observed:
a player **caught up** if, a year or more after the cut, they sit at least 0.5 standard
deviations higher relative to their age group. On synthetic data the report checks that label
against the planted truth, and it fails:

| 'caught up' vs the planted truth, 1000 players x 5 | |
| --- | --- |
| median follow-up from the cut | 1.8 years |
| late bloomers the label finds | 9%, 15 of 172 |
| players the label finds who are late bloomers | 44%, 15 of 34 |

After under two years most late bloomers have not caught up yet, so the label misses most of
them, and every rate built on it describes the label rather than the system. The report prints
a warning when this happens. **A real-data backtest needs several years of follow-up**, which
means historical records going back four or five years, before its catch-up numbers mean
anything. The detection side (who was flagged at the cut) needs only the records up to the cut.

### Players who disappear

In real data the players released after a cut stop being measured, so they have no outcome,
and they are not a random sample. `--attrition` plants that effect: at the age-14 review, the
smaller a football player is for their age, the likelier they are to be released, and their
later rows are removed. At 1000 players x 5:

| | as generated | with release at 14 |
| --- | --- | --- |
| small players with an outcome | 87% | 70% |
| late bloomer recall, scored on everyone | 18% | 16% |
| late bloomer recall, scored on stayers only | 17% | 17% |
| players observed to catch up | 34 | 32 |

The effect we expected, a backtest on the stayers overstating recall, **did not appear**:
released late bloomers were flagged at about the same rate as the ones who stayed, so dropping
them left the rate where it was. What release did do is cost about one in six of the evaluable
players (410 down to 344). Before growth timing it also cost about a sixth of the observed
success stories (46 down to 38); with growth timing that loss did not appear (34 down to 32),
so that finding does not hold up and is no longer claimed. On real data, the risk to plan for
is fewer cases than the cohort size suggests. (With release, stayers-only recall was 15% and 33
players caught up until 2026-12-02, when the release draws got their own random stream; they
had been sharing the football skills' stream.) The report always prints how many
players have no outcome and how they compare with the rest.

### Running it on real data

```bash
python -m ml.export_db --out out/db_export     # refuses any path git would track
python -m ml.run_backtest --data-dir out/db_export
```

`export_db` writes the local database in the same format the generator does. It refuses to write
anywhere inside the repository that git would track, because on a machine with real data the
export is real data about children. Commit the numbers from the report, never the export.

## What the detectors actually do

All three are threshold rules over a handful of features, not trained models. That is a
deliberate v1: it is a floor for a real model to beat, it runs in milliseconds, and every
flag it raises comes with a sentence a coach can read, which the player profile screen
requires anyway.

- `detectors/features.py` builds per-player features from the JSON export. The two that do
  the work are `height_z`, how far a player sits from the median height for their **stated**
  age, and `maturity_mismatch`, which is `height_z - velocity_z`. Stated age throughout,
  because age fraud is a lie about the date of birth and using a true age, which a real
  deployment would not have, erases the thing being detected.
- `detectors/late_bloomer.py` flags adolescents who are below the cohort median and still
  growing fast. Height alone flags every short child in the academy; the pair is what
  separates a late maturer from a player who is simply short.
- `detectors/fraud.py` runs three independent rules: the arithmetic one, the age one (growth
  and performance), and, for table tennis, the mirrored-row one.
- `detectors/duplicate.py` blocks candidates on sex, sport and birth year, then matches on
  Arabic-normalised name containment plus a date-of-birth relation. It deliberately never
  reads `status` or `merged_into`.
- `detectors/baselines.py` is what every score is printed next to.

## Known limits

- **Age fraud: the youngest band is now reached, the oldest are missed.** Recall by stated
  age, over the 45 planted age-fraud cases in the five reported seeds (20-seed counts are in
  "Age misrepresentation, v2"):

  | stated age | 11 to 13 | 13 to 15 | 15 to 17 | 17+ |
  | --- | --- | --- | --- | --- |
  | v2 recall | **0.64 (9/14)** | 0.52 (11/21) | **0.00 (0/4)** | 0.17 (1/6) |
  | v1 recall | 0.14 (2/14) | 0.67 (14/21) | 0.50 (2/4) | 0.50 (3/6) |

  v2 reads performance, which reaches the 11 to 13 band; v1's paragraph below explains why
  growth alone could not. Above 15 v2 catches less than v1, because in the generator an older
  cheat's performance edge fades and the growth flag now needs corroborating. Over 20 seeds
  that is 9 of 28 and 3 of 20, against v1's 16 and 7. v1's text, kept for the record:

  The signal is a body further through maturity than the record allows. A boy claiming 11 to
  13 who is really two years older is only just starting his growth spurt, so his body does
  not yet contradict the record. When football included girls, who spurt about two years
  earlier, this band scored 0.50; with boys-only football it catches almost nothing. The older
  bands have too few cases (10 in all) to say much. Before growth timing the bands read 0.07,
  0.76, 1.00 and 0.67. Worth knowing before anyone claims this covers the youth tier: it starts
  at about 13.
- **An early maturer looks like an age cheat.** A boy who reaches his spurt a year early is
  big for his age and slowing down, which is the same signal as an older boy under a younger
  birth date. Since growth timing gave the synthetic data early maturers, the growth-only rule's
  false accusations roughly doubled (57 to 112 over 20 seeds) while its catches fell (92 to
  83). Growth data alone cannot separate the two. v2 adds performance and brings false
  accusations down to 36, but in the generator an early maturer plays like his age group, which
  real ones do not. In the what-if where they outplay it too, v2 makes 68 false accusations
  (82, and more than v1 among boys claiming 11 to 15, before football skills). Every age flag is a question for a reviewer,
  never a finding.
- **The cohort reference is built from the dataset itself**, planted cases included. At
  roughly 7% prevalence and using medians the effect is small, and it is the same problem
  any real deployment has, but it is not nothing.
- **The output score reads volume, not opponents.** Shots and key passes per minute, service
  winners and errors per set. A table tennis win rate would say more, but depends on who was
  across the table; the rating in `ml/rating` accounts for that and is not used here yet. The
  per-sport counts live in `features.OUTPUT_RATES`, not yet in the sport module files.
- **Girls are few, so everything learned about girls is thin.** Girls play table tennis only,
  about 5% of players. Cohort references and growth curves are per gender, so the girls' ones
  come from about a dozen children per dataset: forecast error is 1.96 cm for girls against
  0.89 for boys. Detector scores are not reported split by gender, and with this few girls a
  split would be mostly noise.
- **An invented table tennis win is invisible.** The mirrored-row rule needs the opponent's
  own row. A win over a registered player who never logged the match looks exactly like the
  one match in eight that only one side logs honestly, so it is not flagged, and the generator
  does not plant it. Catching it would take a pattern (several unconfirmed wins over stronger
  registered players) and a threshold that would also accuse honest players. Those wins
  already do not move the table tennis rating, which counts only confirmed matches.

## Layout

```
detectors/     late-bloomer, fraud, duplicate + the features they share   done
evaluation/    metrics, the scoring harness, the relative age audit       done
challengers/   XGBoost forecaster and isolation forest, scored against v1  done
               learned.py: supervised late-bloomer and age detectors       done
run_eval.py    CLI entry point                                            done
run_age_bands.py  the age rule v1 against v2, by stated age and birth quarter  done
pathway/       the chance an academy player turns pro, run_pathway_eval.py grades it  done
run_results_check.py  re-runs every published evaluation against this file  done
write_flags.py detector run that writes flags to the database             done
forecasting/   height forecasters + walk-forward harness                 done
backtest.py    the late-bloomer backtest, run_backtest.py is its CLI      done
export_db.py   database to JSON export, for running any harness on real data  done
rating/        table tennis ratings: Glicko-2 and the point rating          done
run_rating_eval.py  grades both against hidden ability                       done
similarity.py  player similarity, run_similarity_eval.py grades it             done
feedback.py    reviewers' decisions as training data; run_feedback_eval.py   done (null result)
estimates/     talent estimates (shrinkage by evidence), run_estimate_eval.py grades it   done
decisions/     who to measure next (integer program), run_measurement_eval.py grades it  done
identity/      one person, one record across sources (Fellegi-Sunter), run_identity_eval.py  done
pro/          pro tier: breakouts, finishing vs xG, trends, team gaps;
              run_pro_eval.py and run_gap_eval.py grade them;
              report.py, the scouting report, run_report_eval.py checks it   done
pro/age_curves.py  per-position age curves for professionals (delta method), the prediction
              test, run_age_curve_eval.py runs it, figure_age_curves.py draws it   done
assistant/     Ollama prompt + retrieval grounding                        TODO
artifacts/     trained models (gitignored)
```

`evaluation/` sits outside `detectors/` because the forecasting deliverable needs the same
scoring scaffolding with MAE and RMSE in place of precision and recall.

Model artifacts are gitignored (see repo `.gitignore`). Do not commit large binaries.
