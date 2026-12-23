# 0016. One case per player, shared by a scouting organisation

Status: decided 2026-12-22 by the project lead.
Date: 2026-12-22

## Context

The app could find a player and show about twenty cards about them on one long page, and then stopped. Nobody could
write down what they saw at a match or what was decided, a shortlist was private to one scout, and
the scout's menu was nine pages in no order.

## Decision

1. **A scout's job is four steps: Find, Watch, Check, Decide.** The menu shows them, and each
   step's pages are tabs. No page was removed.
2. **A player being scouted has one case per organisation** (`scout_case`): who found them and
   how, each match report, and each decision with its reason (`scout_case_entry`). Saving a player
   opens it. The organisation's scouts and federation staff share it. Its coaches and every other
   organisation do not see it. The private shortlist note stays private.
3. **The step is worked out, never set.** Fewer than three match reports: watch. Three, but an open
   question about the record: check. Otherwise: decide. "Keep watching" sends the case back to
   watch until there is a new report. Three is a working rule, not a measured one. A scout may
   decide at any step, and the audit row records what was still open.
4. **Entries are only added.** A changed mind is a new decision under the old one.
5. **The questions come from the record**: an age or statistics flag that is not settled (or was
   confirmed), a possible second record, and whether the age check has enough height readings.
   "Cannot tell yet" is its own answer, never shown as fine.
6. **The player's file is four tabs**: how they play, similar players, body and tests, the record.
   Football comes first, because size is not ability.

## Consequences

- Migration 0013 adds two tables and opens a case for every player already on a shortlist.
- Every read goes through `access.may_view`: a withdrawn consent hides the case and it is counted.
  How a player was found is hidden with analytics consent, because it is a talent claim.
- Merging two records joins their cases, and undoing the merge parts them. A report added between
  the two stays with the case it was written in.
- A match report is one scout's opinion. No model reads it, and nothing is averaged.
- Match video is not linked to a player yet, so a report does not point at a clip. TODO.
