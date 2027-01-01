# 0018: The club home page, on the real Egyptian league

## Context

The Egyptian league in the platform was synthetic, under real clubs' names, and it put Al Ahly near
the bottom. No free source publishes this league's player statistics (minutes, assists, defending),
and FootyStats' Egyptian league needs a paid plan. Results, tables, squad lists and the top scorers
are public.

## Decision

1. **Use what is public, and rate nobody.** `data/pipelines/egypt` takes tables, squads and top
   scorers from Wikipedia, birthdays from Wikidata, and matches from TheSportsDB. It writes nothing
   unless the matches rebuild the published table exactly.
2. **Real and made-up never share a club.** Real clubs get rows of their own. The synthetic ones are
   renamed "(demo)" when the real league is loaded.
3. **New record types, no database change** (`packages/shared/sports/football.json`): team results,
   match result, squad listing. A statistic nobody published is absent, never zero.
4. **The page** (`/club`): where the club stands, up to three weak spots (the bottom third of the
   league, the rule of decision 0003), and where to look. A club short of goals is shown the league's
   listed scorers and the clubs that score most; one that concedes too many, the clubs that concede
   least and their defenders. Nobody in those lists is ranked as a defender.
5. **Who sees it.** Scouts and federation staff: every club. A coach: the club they work for, its
   squad, and which clubs to look at, but not other clubs' players.

## Consequences

- The data stays on the machine that fetched it, outside the repository, and is as old as the last
  fetch. The page shows the day of the last match counted.
- Twelve matches is a short season. A weak spot is a place to look first, not a verdict.
- Birthdays are known for about a third of the players. Smouha has no published squad list. A player
  two clubs list is left out of both.
- Fixtures are in `league.json` but not in the database: a `match` needs a score. They got a
  table of their own in decision 0021.
- A licensed feed with player seasons replaces the lists with real candidates (decision 0003).
