# Stage 14: the rules for testing better player volume

Set on December 25, 2026, and committed before any of the three ideas was tested.

## Why

On 2018–2022, the stage 10 projections gave the top quarter of players too little volume (carries,
targets or passes) and the lowest quarter too much. The top quarter beat our number 54–55% of the
time in rushing yards, receiving yards and catches, and 52% in passing yards.

**Known before the tests, so read the results with care:**

- The problem was found on 2018–2022, the same seasons that test the fix.
- Most of it had gone by the 2022 test, which learned from five seasons. The live version learned
  from six, so it may not need fixing. The top quarter beat our number this often:

| | 2018 test (1 season) | 2022 test (5 seasons), 95% range |
|---|---|---|
| Rushing yards | 56.0% | 54.4% (48% to 61%) |
| Receiving yards | 61.6% | 53.3% (48% to 59%) |
| Catches | 60.3% | 52.5% (48% to 57%) |
| Passing yards | 56.2% | 51.7% (41% to 62%) |

- Even the best flat correction for each quarter, chosen with hindsight, would lower the average miss
  by only 0.11 rushing yards, 0.11 receiving yards, 0.006 catches and 0.25 passing yards.

## How each idea is tested

- Each stat is tested on its own, on the stage 10 main group in 2018–2022. That makes 12 tests, so
  one could pass by luck.
- Every season is predicted from earlier seasons only, starting with 2017. The share weight and
  efficiency pull are the ones stage 10 phase B used for that season. Nothing after 2022 is loaded.
- Ideas are tested in order. Each is added to what was kept before it for that stat.
- Inputs use only a player's earlier games. No prop line, live result or current line is used.

## The ideas

**1. Less pulling.** How far a player is from average counts more or less depending on his record.

- *Length* is games / (games + 8). *Steadiness* is 1 minus the spread (standard deviation) of his
  share in his last 8 games divided by its average, and never below 0.
- RB, WR and TE: two inputs join the share model, (his share − the average for his position) ×
  length, and the same × steadiness. The average comes from the seasons being learned from.
- QB: three inputs join the team passes model. They are his average passes in his last 8 starts minus
  his team's expected passes, and that number × length and × steadiness. Length counts starts, and
  steadiness uses his passes. A start is a game where he was the first to drop back.
- The general pull on volume (the ridge penalty) can be 100, as now, 30 or 10. For each season it is
  the one with the lowest average miss in volume on earlier test seasons, and 100 for 2018. The
  pull on efficiency stays 100. If idea 1 is dropped, the pull goes back to 100.

**2. Recent trends.** The average of his last 3 games minus the average of his last 8.

- RB, WR and TE: for his share of offensive snaps, and for his share of carries or targets. Both join
  the share model. Games without a snap count are skipped.
- QB: for passes, in starts only. It joins the team passes model.

**3. Quality of chances.** One input joins the efficiency model. Older games fade and small samples
are pulled to average, the same way as the efficiency numbers.

- WR and TE: average target depth (air yards per target). QB: average pass depth.
- RB: the share of his carries that start inside the opponent's 10-yard line.
- These are recorded facts, with no model behind them. Expected yards, expected catches and catch
  probability aren't used, because it isn't confirmed which seasons their models learned from.

## Keeping an idea

| | Judged on | Must also be true |
|---|---|---|
| Ideas 1 and 2 | Average miss in volume | The average miss in final yards or catches is no higher |
| Idea 3 | Average miss in final yards or catches | |

What it is judged on must be lower than before the idea, in at least 4 of 5 seasons, with a 95%
range for the gain that excludes zero. The range draws whole games.

## The final check, for each stat

Players are split into quarters by their last-8 average in that stat, over all of 2018–2022. For each
quarter, count how often the result beat our projection, before rounding, on the same players.

The new version replaces the old one only if at least one idea was kept, the top and bottom quarters
both end up closer to 50%, and neither middle quarter is more than 2 percentage points further from
50% than before.

## What happens next

- All results are shown to the owner before anything goes live, including what failed.
- Stats that pass get a new frozen version, `props-v2`. The others don't change. The old version stays
  logged in the background, and the Track record page gives the date of the change.
- If nothing passes, the projections stay, and the How it works page says so.
- 2023–2026 isn't scored.
