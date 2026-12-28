# Do prop lines move toward our projections? The measuring rules

Committed on December 28, 2026, before the late lines for Giants at Lions were saved. **The other 12 Week 16 games with two saves had
already been counted by then,** by nearly the same method, so Week 16 is only an early look.

**Updated the same afternoon, still before those late lines were saved.** It added the comparison with a player's last-8 average, the hours
between saves, missing late lines, and separate lines for Thursday games and Week 18. Of these, only the hours had been looked at for Week 16.

This is a measurement. It never changes a model, a projection or a pick, and it isn't betting advice. Lines and prices stay in the
private repo. Only totals are shown.

## What counts

- **A prop** is one player and one stat in one game, for all seven stats.
- **Early and late lines:** the same sportsbook's first and last lines saved before kickoff, at least 2 hours apart. If a
  sportsbook has several lines for a prop in one save, use the one whose over and under prices are closest, or the lower one if tied.
- **A missing late line:** for games from December 31, 2026 on, the last line must come from the game's late save (from noon for 1:00 PM
  games). If that save didn't happen before kickoff, the game's late line is marked missing. It is counted and left out, and the
  early line is never used in its place. No line saved at or after kickoff ever counts.
- **Hours between saves:** worked out for every prop, from the times of its early and late lines, and kept with its result in a private file.
- **Our number:** the last projection logged before the early line was saved, or in the same run (up to 5 minutes after). It must
  be active then. Later projections are never used.
- **Our side:** above or below the average early line of the sportsbooks that have both lines. A prop exactly on it is left out.
- **The last-8 average's side:** the same, using the player's average over his last 8 games, as saved in the same row as our number.
- **The move:** the average change across those sportsbooks. It is toward us, away from us, or none.

## What is reported

- **Main result:** games that kick off from January 1, 2027 on, Eastern time, through the end of the season. Main group only.
- **Week 16,** with Giants at Lions, is reported on its own and never joins the main result. Neither does any other game before January 1.
- **Thursday games** are on their own line and never join the main result, because their saves are only about 6 hours apart.
- **Week 18** is also on its own line, since teams may rest starters. The main result is shown with and without it. The one that is
  judged includes it, because without it there can't be 30 games.
- The expanded role group is shown separately.
- The median hours between saves, for each of these groups, and the number of games with a missing late line.
- Toward, away and no change, by prop and by game, by stat and by model version. A game counts for the way most of its moved
  props went.
- The share of moved props that went toward us, with a 95% range that draws whole games (10,000 draws, seed 0).
- The same for our overs and our unders separately. We are mostly under, so lines drifting down in general would look like moves toward us.

## Compared with the last-8 average

A line could move toward our number only because we both follow a player's recent games. So the same count is made for his last-8 average:

- Only props whose line moved, and where both our number and the last-8 average have a side.
- The share that moved toward us, the share that moved toward the last-8 average, and the difference, with a 95% range that draws whole games
  (10,000 draws, seed 0).
- The props where the two are on opposite sides, by themselves, because only those can tell the two apart.

We say our number did better than the last-8 average only if the range for the difference is above zero. If it isn't, that is said
beside the main result, even if lines moved toward us.

## When it can be judged

Once, after the season's last game. Under 30 games or 100 moved props, it is "too early to judge". Otherwise, we say lines move toward us only
if the 95% range is above 50%, and the share is above 50% for overs and for unders. Price changes with no change in the line count as no change.
