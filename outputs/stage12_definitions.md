# Stage 12: a total that knows about weather and QB changes

Written and pushed before any stage 12 result was calculated. Only seasons before 2023 are
loaded. 2023-2026 isn't scored.

## The idea

New total = stage 8 total + an adjustment for wind, rain and QB changes.

## What the adjustment is learned from

It is learned from the misses of a base total: the real total minus the base total. The base
total for every game comes only from earlier games, so these are errors we really would have made.

- **2018-2022:** the base is the saved stage 8 total, unchanged. Each season was predicted from
  earlier seasons.
- **2006-2017:** stage 8 never predicted these, so the same method is run for them, one season at
  a time. It has the same six inputs and the same nine settings to choose from. Each season's
  weights and settings come only from earlier seasons, starting in 2002. League averages start in
  2000 and ratings in 2001. (1999 has no kickoff times.) Two old games
  with no play data are left out.
- **Check:** the same code must repeat the saved 2018-2022 stage 8 totals before anything else runs.

Three small differences for 2006-2017:

- The base learns from 2002 on. The saved stage 8 totals learned from 2016 on.
- Six older domes were added to the list of domes, because they had closed by 2016.
- A few fixed numbers were chosen on later seasons: how fast EPA and QB ratings change, and the
  starting rating for a new QB. They are the frozen ones used everywhere else in the project.

To predict a season, the adjustment is learned from every season from 2006 to the one before it.

## The three inputs

1. **Wind:** forecast speed above 10 mph, so 10 mph or less counts as zero. It is the same forecast
   as the stage 9 wind signal.
2. **Rain:** the chance of rain, 0 to 100, in the six-hour forecast period that includes the middle
   of the game (90 minutes after kickoff). If the forecast is for snow, it is zero. In 2006-2009 the
   type is sometimes missing. Then it is rain above 32°F.
3. **QB change:** each starter's rating minus his team's recent average, as in the win model, added
   up for both teams. Below zero means worse QBs than usual. Past games use the schedule's starters.

Every forecast was issued at least 8 hours before kickoff. The amount of rain is saved but not used.
Snow and cold get no adjustment, because there are too few games.

Weather only counts outdoors in the US. Each input is compared with its average in the games that
have it. So an average game, a dome, or a game with no forecast gets no weather adjustment.

It is a ridge regression with a penalty of 100, as in the other models. That isn't tuned, and neither
is anything else here.

## The pass rule

Only the version with **all three inputs together** can pass. It replaces the stage 8 total only if,
on 2018-2022 compared with the stage 8 total, all of these are true:

- its average miss is lower
- it is better in at least 4 of 5 seasons
- the 95% bootstrap range for its gain excludes zero

If it fails, the stage 8 total stays, and no other version is tried.

## Reported for information only

- Wind, rain and QB change on their own, and how many points each moves the total.
- The average miss on only the games it is about: a forecast of 13+ knots (15 mph), a 50%+ chance of
  rain or snow, or a QB making his first start for his team that season (not in its first game).
  That is 361 of 1,372 games, counted without looking at results. (An earlier count of 344 sometimes
  used the rain period that ended before the game.)

## Player projections

Rain is tested separately in each of the four stage 10 stats. The input is the same, with zero
indoors or with no forecast, as stage 10 does for wind. It is added to the team's volume and to the
player's efficiency. Settings for each season are the ones stage 10 already chose.

A stat keeps rain only if, on 2018-2022 in the main group, its average miss is lower, it wins at
least 4 of 5 seasons, and its 95% range (drawing whole games) excludes zero. There are four tests,
so one could pass by luck.
