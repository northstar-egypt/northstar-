# 0021: The next opponent page

Date: 2026-12-26. Status: accepted.

## Problem

A club asks the same thing every week: who do we play, and how do we beat them? The club page
(decision 0018) had the results to say something about it, but not the fixtures.

## Decision

1. **A `fixture` table** (migration 0016): the day and the two clubs. A `match` needs a score.
2. **The page** (`/club/next`): what stands out about the opponent, good and bad, each with its
   number; the two clubs side by side; results against the clubs both have played; the last matches.
   A club is weak or strong at something by the rule of decision 0003, the bottom or top third.
3. **Chances of each result** are shown because they beat the simple guesses on this league
   (`ml/README.md`), with that record beside them. Under 40 league matches none are given.
4. **Who sees it.** Whoever may open the club's page. A coach also gets the next
   opponent's published squad list: names, positions and listed goals of adults. It is public, and
   knowing the opponent is the point of the page. The players' files stay closed to them, and so
   does every other club's list (decision 0018).

## Consequences

- It says that a club concedes away from home, not how: nobody publishes shots or line-ups for free.
- It is as fresh as the last fetch. Matches played since are counted and mentioned.
- Rest days count league matches only. Cup and African matches are not on record.
- The source gives fixtures two rounds ahead.
