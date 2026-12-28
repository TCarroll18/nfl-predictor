# An adjustment when a team's top receiver has just gone out

Committed on December 28, 2026, before anything was calculated. **This is the owner's decision. It hasn't passed our usual test.** There is no
pass or fail here. Related ideas already failed on these same seasons: a bigger bump when a star is out (stage 24) and a boost for replacements
(stage 25). 2018–2022 has been studied many times, so it can't confirm this one. The question came from Amon-Ra St. Brown being Questionable
tonight. It isn't a precedent, and no other cutoff, share or cap is tried.

## When it applies

All of this must be known before kickoff:

- **The top receiver** is the WR or TE with the most targets a game among those who played for the team in its last 4 games and are still on
  its roster. Targets a game is the average of his last 8 games played, as elsewhere on the site.
- He averages **7 or more**, and played in **at least one of the team's last 2 games**.
- He is now **Out, Doubtful or on a reserve list,** as in the rest of our injury inputs, including statuses set by hand. Questionable doesn't count.

## What it changes

Projections for his teammates, in five groups:

| Group | Stats | Limits |
|---|---|---|
| WRs and TEs in the main group | receiving yards, receptions | 0% to +15% |
| WRs and TEs in an expanded role | receiving yards, receptions | 0% to +15% |
| The starting QB | passing yards | −10% to 0% |

Running backs, QB rushing, the win chance, spread and total don't change.

## The size

From 2018–2022, with each season projected from earlier seasons only by the versions in use: `props-v4` for receivers, without the missing
cornerbacks boost, and `props-v1` for passing yards. For each group and stat:

1. Average actual ÷ average projected, when the team's top receiver is out by the rule above.
2. The same for the same kind of player when he isn't.
3. The first divided by the second, minus 1, is the full effect. **Use half, inside the limits.** If it points the other way, use 0%.

Players who didn't play are left out. The numbers are rounded to a tenth of a percent, saved in `outputs/top_receiver.json` and locked. Each full
effect is shown with its number of games and a 95% range that draws whole games (10,000 draws, seed 0). The range doesn't change the size.
2023–2026 isn't used, and neither are betting lines.

If the missing cornerbacks boost also applies, the two are multiplied.

## Versions and logs

- An adjusted projection is version `props-v7`, whether or not it also has the cornerbacks boost. The others keep their number and version.
- `predictions/props_unadjusted_log.csv` keeps the number with neither adjustment, for every `props-v7` player.
- `predictions/props_unboosted_log.csv` keeps the number without the cornerbacks boost, as now. If both apply, that is the number with only
  this adjustment, so each one can be judged alone.
- **Quick picks:** an adjusted player must clear the minimum gap on the same side of the line with the number shown and with the
  numbers from both files, so an adjustment can't create a pick by itself. If one is missing, he is left out. Past picks don't change.
- It never changes a game that has started.

## The review

After 50 graded player games (one player in one game, even with two stats), show the owner the average miss with and without this adjustment, for each stat,
on these props only, whether or not they had a line. The number with it leaves out the cornerbacks boost. For each stat where the one
without it is lower, recommend switching back.
