# Star ratings for player props: the rules

Committed on December 30, 2026, before any chance was worked out and before any result was looked at by star. The star rules are the
owner's decision. They haven't passed a test against real lines, and they never change because of results. A star rating isn't a bet
or a recommendation. No projection, log or Quick pick changes, and no prop credits are used.

## 1. The ranges

The chance comes from how far our own projections missed in the past. **It isn't a chance of beating sportsbooks.** A real line also holds
what sportsbooks know and we don't, so real chances are probably closer to 50% than the ones shown. We have no past sportsbook lines to check that with.

**What they learn from:** the 2018–2022 season-by-season projections of the version each stat uses now, with each player's real result.
They count the players who would get stars: the main group, and expanded role players who aren't stepping in for their team's main back or receiver.
Nothing from 2023 or later is used. The cornerbacks and top receiver adjustments aren't in those projections. Live, they move the whole range by the same percent.

**Version A, shared range.** It works in square roots, because bigger projections miss by more and a player can't go far below zero.
1. Center: a straight line from the square root of the projection to the square root of the result.
2. Width: a straight line from the square root of the projection to the usual size of the miss, never under a quarter of the average one.
3. Shape: every past miss divided by its width, kept as 201 evenly spaced percentiles.

**Version B, leaning range.** It starts from version A and adds two ridge regressions, with the penalty of 100 used all through this project. One moves the
center, and one makes the range wider or narrower, between half and twice as wide. The shape is then found again. Both use the same inputs:

| Input | What it is |
|---|---|
| Spread and total | our predicted margin for his team, and our predicted total |
| Matchup | what the opponent usually allows on each carry, target or pass, or to a QB's runs |
| Wind | the forecast, with indoors and missing ones as 0 |
| Depth of target | air yards on each target, or on each pass for a QB, in earlier games, newer ones counting more. Not used for rushing |
| Workload | our expected carries, targets, passes or runs |
| How much it varies | the spread of his carries, targets or passes over his last 8 games, divided by their average |
| Missing teammates | the extra share of work left by them. For QBs, whether the team's main receiver is out |
| Questionable | yes or no |

Both versions are built once, with these settings only. A bug would be fixed and reported, with both results shown.

**The test.** Projections start in 2018, so 2019 to 2022 can be tested, each with ranges learned from earlier seasons only. Because there are no past
sportsbook lines, each player is tested on stand-in lines, moved to the half point just above or equal to the whole number below them:
- 70%, 85%, 100%, 115% and 130% of our projection. For passing yards, which miss by less for their size: 85%, 92.5%, 100%, 107.5% and 115%.
- His last-8 average, which doesn't come from our projection.

A line that comes up twice for a player counts once, and each player counts the same however many lines he has.

**Which version is used, for each stat:** B only if its log loss is lower over all four seasons and in at least 3 of the 4. Otherwise A.

**How well the chances hold up.** For the side with the better chance, group by that chance: 50–55%, 55–60%, 60–65%, 65–70% and 70% or more. Compare the
average chance with how often it happened. If the version in use is off by more than 4 points in any group of a stat with 200 or more
cases, the work stops and the owner sees it. A case is one player and one line. The last-8 lines are also shown on their own.

The ranges in use then learn from all of 2018–2022 and are locked in `outputs/star_ranges.json`.

## 2. The chance, the side and the base stars

The line is the one the Player props page shows: the most common in the game's last save. On a whole-number line, the chance leaves out a push.
Our side is the one with the better chance, and exactly 50% goes with our projection. Before rounding: under 55% is 1 star, 55% to under 60% is 2,
60% to under 65% is 3, 65% to under 70% is 4, and 70% or more is 5. If the side differs from our projection, the page says so.

## 3. What adds or removes stars

- **Matchup:** half a star more if our label supports our side (Easier or Much easier for an over, Tougher or Much tougher for an under), and half a star less if it
  goes against it. For RB receptions, RB receiving yards and QB rushing yards it is shown and not scored.
- **One star less** for each of these:
  - The best saved price for our side, among sportsbooks with that line in the last save, is worse than −130. Exactly −130 is fine.
  - He is Questionable.
  - The most common line moved away from our side between the game's first and last saves: down for an over, up for an under, by any amount.
- **If the stat uses version B,** the matchup half star and the Questionable star are skipped, because its range already counts them.
- A scored prop always has 1 to 5 stars.

## 4. Skip (0 stars)

- He is stepping in for his team's main back or receiver: expanded role, with that player out. This goes for every stat.
- His own team's QB is unconfirmed.
- There is no line, no saved price for our side, or the line was saved more than 24 hours before the rating.
- "Not enough history", and "may rest" once that is live.

## 5. Tags, tracked and never scored

- **Big disagreement:** our chance is 75% or more.
- **Last-8 disagrees:** his last-8 average is on the other side of the line.
- **Corner boost** and **Top receiver out:** the projection has that adjustment.
- **Low-volume back:** a running back with fewer than 12 carries a game over his last 8.

## 6. Saving and grading

- Ratings, chances and tags are saved only in the private repo, in an add-only log. They never go in this repo or a workflow's output.
- The last rating saved before kickoff counts, and is never changed. If the page has a newer projection or line than the rating, it says "Not rated yet".
- The record starts with the first game after launch. Each star level shows its record, win rate, break-even and 95% range, drawing whole games and never
  narrower than the usual one. Half stars go with the whole star below. The same goes for each tag, overs and unders, and the stars without the matchup half star.
- Break-even is the average over the sportsbooks with that line, for our side, as in the rest of the props record. Pushes and players who didn't play are left out.
- Expanded role players are counted on their own line. Under 100 decided results is "Too early to judge".
- Week 16 is a look back only. Its ratings are rebuilt afterward, never count in the record, and no rule changes because of it.

## 7. The owner's decisions after the first range test

Recorded on December 30, 2026, after the 2019–2022 range test and before looking at Week 16 or any other result by star. The test stopped the work by its
own rule: chances were more than 4 points too high for passing yards at 70% or more (4.01 points), and for QB rushing at 65–70% (5.6) and 70% or more (5.0).
The numbers are in `outputs/star_results.json`. **No range or star cutoff was adjusted.** Version B is used for rushing yards and QB rushing, and A for the rest.

- **Passing yards** are rated, with a note that their highest chances ran about 4 points high.
- **QB rushing yards** show "Not rated", and count as Skip in the filter. Their rating is still saved privately, to check after the season.
- **RB receptions and RB receiving yards** are rated, with a note that their higher chances may run high. On the last-8 lines alone, two of their groups were nearly 5 points
  too high. That didn't count toward stopping.
- **No percentage is shown for the chance.** The project's rule stays: no chance of going over a line is shown until it has been tested on real lines. The site shows the
  stars, his likely range, which way he leans, and what added or removed stars, and says that stars rank how strong the case is. The chance is saved privately. Showing it can
  be looked at once each star level has 100 graded picks against real lines.
- **Order:** most stars first, then the higher chance, without showing it. Skip comes last.
- **Unconfirmed QB:** that QB and his teammates are Skip. His opponents aren't.

## 8. Added before launch

Recorded on December 30, 2026, **after** seeing the Week 16 look back. These only track results. No star, range, cutoff or side changed.

- **Flipped side**, a new tag: his range leans the other way from our projection. A projection exactly on the line has no side to flip. Tracked and never scored.
- **Top picks:** the record also shows 4★ and 5★ together, counting half stars above 4.
- **The record starts with the game on December 31, 2026.** The first ratings are saved after launch, so nothing earlier can count.
- **An extreme input was checked, and left alone.** In testing, version B's biggest move for rushing yards was 31.1 points, for a back whose team had lost five backs since the
  season before. His missing teammates' usual shares added up to 125% of the team's carries, more than any earlier player the ranges had learned from. The math was right.
