# A boost for receivers when the opponent is missing two or more starting cornerbacks

Committed on December 28, 2026, before anything was calculated. **This is the owner's decision. It hasn't passed our usual test,** and it isn't
tested here: there is no pass or fail. The idea came from an outside check that covered these same seasons, so 2018–2022 can't confirm it.
It isn't a precedent, and no other cutoff, share or cap is tried.

## When it applies

To WR and TE receiving yards and receptions, for everyone we project, main and expanded role, when the opponent is missing two or more
starting cornerbacks. All of this must be known before kickoff:

- **A cornerback** is a player listed as CB in the snap counts of his last game. If they only say DB, he must be a CB on that week's roster.
- **A starter** averaged 60% or more of his team's defensive snaps, over the games he played for that team this season. There must be at
  least 3 of those, and one of them must be among the team's last 4 games this season. A game counts as played with one defensive snap.
- **Missing** means Out, Doubtful or on a reserve list, as in the rest of our injury inputs, including statuses set by hand. Questionable
  doesn't count, and neither does a player who is no longer on the team.

## The size

From 2018–2022, using the projections in use (`props-v4`), each season projected from earlier seasons only. Yards and catches separately:

1. For players facing two or more missing corners: average actual ÷ average projected.
2. The same for all other WRs and TEs we projected.
3. The first divided by the second, minus 1, is the full boost. **Use half of it, never below 0% or above 10%.**

Players who didn't play are left out, as always. Both numbers are rounded to a tenth of a percent, saved in `outputs/corner_boost.json` and locked.
2023–2026 isn't used, and neither are betting lines.

## What it changes

- The boosted number replaces the normal one on the site, in the log and in the record, as version `props-v6`. Players without the boost
  keep their number and version. QB passing yards, the win chance, spread, totals and every other stat don't change.
- The breakdown shows what it adds. The matchup label doesn't change.
- The unboosted number is still logged, in `predictions/props_unboosted_log.csv`, for the same players.
- **Quick picks:** a boosted player must clear the minimum gap on the same side of the line with both numbers, so the boost can't create a
  pick by itself. Without the unboosted number, he is left out. Past picks don't change.
- It never changes a game that has started.

## The review

Both numbers are graded on these props only, for the players who played, whether or not they had a line. After 50 graded player games (one player in one
game, even if he has both stats), show the owner the average miss of both, for yards and catches separately. For each stat where the unboosted number
has the lower average miss, recommend switching back.
