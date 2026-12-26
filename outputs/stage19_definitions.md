# Stage 19: three new player props

Written and committed on December 26, 2026, before any stage 19 code or result. Only seasons before 2023
are loaded for the test. 2023-2026 isn't scored, and this week's results aren't used. No existing
projection changes.

## The stats

| Stat | Who | Name in the code |
|---|---|---|
| RB receptions | RB | `rb_receptions` |
| RB receiving yards | RB | `rb_receiving_yards` |
| QB rushing yards | QB | `qb_rushing_yards` |

Real lines for all three are already in the lines we save, because sportsbooks don't split those
markets by position. So nothing new is requested and no credits are spent. Lines aren't used in the test.

## Who qualifies (the main group)

- **RB receptions and receiving yards:** a running back with at least 4 earlier games and a last-8 average of
  2 or more targets.
- **QB rushing yards:** the starting QB, with at least 4 earlier games, as for passing yards. In past
  games the starter is the first to drop back. Live, he is the QB in the logged pick, and he gets no
  projection while his team shows "QB unconfirmed".
- Players who didn't play are left out. A QB counts as having played if he threw a pass.
- Expanded role running backs are reported separately and don't count toward the rule, as in stage 10.

## RB receptions and receiving yards

The stage 10 method for WR/TE, fitted on running backs only: the team's expected targets x his share of
them x his catch rate (or yards per target), then the middle result. The inputs are the same: the team's and
opponent's volume and efficiency, our spread and total, wind, his own share and efficiency, missing
teammates, whether he starts and whether he is Questionable. Three are added to the share step:

- his average snap share over his last 8 games
- his average snap share over his last 3 games
- our spread, because teams that are behind throw to backs more

Settings to choose from: the stage 10 ones for WR/TE.

## QB rushing yards

Projected in three parts, from play-by-play, then added up:

1. **Designed runs:** expected number x yards on each. Sneaks count here.
2. **Scrambles:** expected number x yards on each.
3. **Kneel-downs:** expected number x the average yards on each. Sportsbooks count these, so we do too.

The three add up to the official carries in every game checked in 2013, 2017, 2020 and 2022. The result
being predicted is the official rushing yards, kneel-downs included.

- **His own record:** the number of each per start and the yards on each run, over his earlier starts only,
  with newer starts counting more. Both are pulled toward the average starter's in the training seasons.
- **The opponent:** the yards starting QBs gained on designed runs and scrambles against it, a running
  average that moves 10% toward each new game and a third of the way back to average each season.
- **Inputs to each step (ridge regression, penalty 100):** designed runs and scrambles use his own number,
  the opponent, our spread, our total and wind. Kneel-downs use his own number, our spread and our total.
  Yards on each run use his own and the opponent.
- The sum is then turned into the middle result, as for every other stat.

Settings to choose from: newest start counts 0.10, 0.20 or 0.30, and the pull is worth 8, 4 or 2 average
starts (and 10 runs for each of those starts, for yards on each run). Most cautious first.

## How seasons are predicted

As in stage 10: each season from 2018 to 2022 is predicted from 2017 to the season before it. Settings for
each season are the ones with the lowest average miss in the earlier test seasons, and 2018 uses the most
cautious. Every input uses only what was known before kickoff.

Before scoring, a leak check changes every result from one week on. No row for that week or earlier
may change.

## The pass rule, for each stat on its own

On 2018-2022, in the main group, against **both** the average and the median of his last 8 games:

- a lower average miss
- better in at least 4 of 5 seasons
- a 95% bootstrap range for the gain that excludes zero, drawing whole games

It runs once. A stat that fails is left out, and no other version is tried. For information only, the report
also shows 20 other random draws, and QB rushing against his last 8 starts, because a QB's last 8 games can
include ones he came into as a backup.

## If one passes, and the owner approves

- It is frozen on 2017-2022 as `props-new-v1`, logged before kickoff, and shown on Player props with the same
  labels.
- The Track record page grades it with its own start date, by the rules in CLAUDE.md.
- It stays out of Quick picks until it has 100 graded results.

These seasons have been used to test many ideas, so one stat could pass by luck.
