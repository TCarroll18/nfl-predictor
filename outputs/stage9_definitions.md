# Stage 9: four signals, defined before testing

Each idea says where the betting market might be off. These definitions and the pass
rule were committed before stage 9's code calculated any result. They stay fixed.

## Definitions

All games count, including playoffs and neutral sites, except where noted. A push (the
result lands exactly on the line) is left out of the record.

1. **Wind (`wind`): under the total.** Outdoor stadiums in the US only. Stadiums with a
   roof that opens don't count. The forecast is the National Weather Service's GFS MOS,
   from Iowa State University's archive, at the nearest airport with forecasts since
   2006. Use the last one issued at midnight or noon UTC at least 8 hours before
   kickoff, and its value nearest 90 minutes after kickoff (the earlier one if tied).
   The signal is on at 13 knots or more, which is 15 mph to the nearest whole number.
2. **Special teams (`special_teams`): the better team against the spread.** A team's
   rating is a recency-weighted average of its net EPA per game on every kickoff, punt,
   field goal and extra point. The latest game has 10% of the weight. Ratings start at 0
   in 2006 and move one third back to 0 between seasons. The signal is on when the gap
   between the teams is in the top 20%.
3. **New QB (`new_qb`): under the total.** Either team's starter hasn't started for it
   yet this season. A team's first game of the season doesn't count. Past games use the
   schedule's starters through 2022, and the first QB to drop back from 2023.
4. **Run matchup (`run_matchup`): the favored team against the spread.** This is the
   run measure from the win model: how often each offense's runs succeed plus how often
   the other defense allows it, with 6% of the weight on the latest game. The signal is
   on when the gap is in the top 20%.

Both top-20% cutoffs come from every 2006-2022 game, and don't use results.

## How the special teams version was chosen

Two versions were compared on 2006-2022 results before this file was written. The
project owner reported that an average of the last 8 games was weaker: 52.1%, against
53.8% for the weighted average. The better one was kept, so its 2006-2022 record is
flattering and isn't independent evidence.

## The test

The four signals are tested once on 2023 to December 21, 2026, after approval. For each:

- the record, its 95% range (Wilson), and the 52.4% needed to break even at -110
- how often all games went under, for comparison

A signal is labeled **passed** only if both are true. Otherwise it is **not proven**.

- On 2023-2026, its record beats 52.4% in a one-sided exact test, at the 5% level after
  Holm's correction for testing four ideas.
- On 2006-2022, its record was also above 52.4%.

All four are tracked from now on, whatever the result. The test only sets their label.
"Not proven" doesn't mean an idea is false: the samples are small, so a real but modest
edge would usually be missed.

## Limits

- 2023-2026 was used to report earlier stages, so it isn't untouched. The ideas may also
  be widely known from those seasons.
- The data doesn't say when its betting lines were recorded.
- Past starters are only certain near kickoff.
