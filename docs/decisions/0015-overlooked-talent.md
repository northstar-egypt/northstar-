# 0015. Overlooked talent replaces late bloomers in the app

Status: decided 2026-12-22 by the project lead.
Date: 2026-12-22

## Context

The scout's home, the coach's dashboard, Ask and search listed "late bloomers": players short for
their age and still growing fast. That rule reads height and nothing else, and height is not
football. A model that reads football already existed (`ml/pathway`), and no player's profile or
home screen used it.

## Decision

1. **The app lists overlooked talent.** The top tenth of academy outfield players on match
   statistics for their age and position (`ml/detectors/overlooked.py`). Height is not an input.
2. **Players whose recorded age is in doubt are left out**, because an older boy under a younger
   birth date looks like a standout. The coach's reminder to measure height now serves this check.
3. **Overlooked means on nobody's shortlist.** A player leaves the scout's list when any scout
   saves them. Who saved them is never shown, but someone who sees the flag on a profile and not on
   the list can work out that somebody did.
4. **A place on the list is not a case.** Each run withdraws undecided flags of players no longer
   in the top tenth. Flags a person has decided or commented on stay.
5. **The late-bloomer flag is retired, not deleted.** Old rows are kept and never shown. The
   detector, its evaluation and its published numbers stay in `ml/` as graded work.

## Consequences

- No schema change: `Flag.type` is text.
- Results are in `ml/README.md`, "Overlooked talent".
- Goalkeepers are never listed: the records hold no goalkeeping statistic.
- The public story screen (`/story`) still tells the late-bloomer backtest. It needs its own change.
