# 0012. A match table, and match insights built on it

Status: approved 2026-12-09 (the schema change, by the project lead); first version built the same day.
Date: 2026-12-09

## Context

The platform stored team seasons (`team_season_stat`) but not single matches. Two things need
matches:

- **Match insights**: cards that say, after every match, where a team is clearly better or worse
  than expected (for example "defence better than expected over the last 5 matches") and how
  sure we are. "Expected" has to know each opponent and each venue, so it needs match rows.
- **Match analysis from video** (planned): events detected from a fixed camera need a match to
  belong to.

FootyStats' match rows hold per-team totals (goals, xG, shots, possession, attacks, corners,
cards, goal minutes), not event locations, so the first version of insights works on those.

## Decision

1. A sport-agnostic `match` table (docs/schema.md, "Match"): when, competition and season, the
   two clubs, the score, the source and its id. Each side's statistics are JSON validated by the
   sport module's `teamPeriods` (`football.team_match.v1`). A new match statistic is a config
   change, as for players and team seasons.
2. The FootyStats loader writes every completed match. The synthetic Egyptian league writes the
   matches it already simulated, without drawing anything extra, so no published number moves.
3. Expectations come from a walk-forward team rating (`ml/pro/team_rating.py`), graded on real
   Premier League results (ml/README.md, "Team rating, match by match").
4. Cards (`ml/pro/insights.py`) are shown only past fixed cut-offs, and each quotes how often
   cards of its kind carried on in a test on real seasons (ml/README.md, "Match insights"). A
   kind that did not carry on says it describes the past only.
5. Scouts and federation staff see them (`/insights`), the same rule as team gap analysis.

## Not decided yet

- Video events (`match_event`) do not point at `match` yet; that comes with the video pipeline.
- Player match insights need per-player match data, which FootyStats does not give.
