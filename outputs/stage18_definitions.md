# Stage 18: a total that knows about missing players

Written and committed on December 26, 2026, before any stage 18 code or result. Only seasons before
2023 are loaded. 2023-2026 isn't scored, and this week's results aren't used.

## The idea

New total = the current total (stage 12, `total-v2`) + an adjustment for missing players. The current
total knows about injuries only once they have changed a team's results.

## The two inputs

1. **Missing offense:** receivers, tight ends, backs and linemen. No QBs, because the QB change input
   already covers them.
2. **Missing defense:** the defensive front and the secondary.

Each is added up across both teams. One player counts as three numbers multiplied together:

- **His usual snap share:** his average share of his side's snaps, over the games he played among his
  team's last 16. There is no 50% cutoff.
- **How likely he is to miss the game:** 1 if he is Out, Doubtful or on a reserve list, 0.30 if he is
  Questionable, and 0 otherwise. These are the win model's numbers. The last injury report from before
  kickoff overrides the reserve list. Game-day inactives aren't used.
- **The fade:** 0.85 for each game his team has played since he last played. So a new absence counts
  fully, and one from five games ago counts 0.44. The total model's team averages move 15% toward each
  new result, so this is how much of the old results is still in them.

So an input of 2.0 means about two full-time players newly missing. A player who has left the team
doesn't count.

## What it is learned from

- The misses of the current total, each made from earlier seasons only. 2018-2022 are the saved stage 12
  totals. 2016 and 2017 are made by the same code, with its adjustment learned from 2006 to the season before.
- 2016 is the first season, because older rosters don't show who was on a reserve list at the time.
  Snap counts from 2015 are used only as history.
- To predict a season, the adjustment is learned from 2016 to the season before it. So 2018 has only
  two seasons to learn from.
- It is the stage 12 method: a ridge regression with a penalty of 100, not tuned. Each input is compared
  with its average, so an average number of missing players moves nothing.

## Checks before the test

- The code must repeat the saved stage 12 totals.
- Changing the snaps and results of later games must not change any earlier game's inputs.

## The pass rule

Only the version with both inputs can pass. It replaces the current total only if, on 2018-2022, all of
these are true:

- its average miss is lower than the current total's
- it is better in at least 4 of 5 seasons
- the 95% bootstrap range for its gain excludes zero
- the low end of that range is also above zero in 20 of 20 other random draws

It runs once. If it fails, the current total stays and no other version is tried.

## Reported for information only

Each input alone, how many points each moves the total, whether each moves it the expected way (offense
down, defense up), and the average miss in games it moves by a point or more.

## These seasons aren't fresh

A separate check, made before these rules, already saw these seasons. It found about +1.05 points for
each missing defender and -0.90 for each missing offensive player in 2018-2022, but nothing in 2013-2017.
So the idea was partly suggested by the seasons it is tested on, and a pass here is weaker evidence than
usual. The report must say so.

## If it passes

- It becomes `total-v3`, learned on 2016-2022 and frozen. It is the only total shown, and the score uses
  it. The current total is still logged in the background.
- A card gets a short line when missing offense or missing defense moves the total by a point or more,
  such as "Missing defenders: +3 points".
- Winners, spreads and player projections never change because of it.
