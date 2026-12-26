# Stage 16: does player experience improve receivers' projections?

Committed on December 26, 2026, before the idea was tested. Receiving yards and catches, WR and TE only.

## Why

The owner's finding, not yet checked here: in 2018–2022, first- and second-year receivers whose last-3
targets were 1.5 or more above their last-8 average gained 105% of their last-8 yards in the next game,
and veterans 94%. In 2008–2017 it was 107% and 98%.

## The idea

One idea, made of two inputs that are added together to the share-of-targets step:

1. **Young:** 1 if he is in his first two NFL seasons, otherwise 0. That is the season minus his rookie
   season in nflverse's player list, when it is 0 or 1. It is known before every game.
2. **Young × recent trend:** the same, times his recent trend in share of targets (his last 3 games
   minus his last 8). The model already has that trend for everyone, so this lets it count differently
   for young players.

- The trend uses his share of the team's targets, not the count, because that is what the step predicts.
- More expected targets raise both yards and catches. The efficiency step doesn't change.
- The weights are learned from earlier seasons. Settings, pulls and the other inputs stay the same.
- Only information from before the game is used. Nothing after 2022, and no line, is used.

## Passing

Each stat is judged on its own against the version in use (`props-v2`), on the main group in 2018–2022.
Every season is predicted from earlier seasons, starting with 2017. All three must be true:

1. The average miss in the final number is lower.
2. It is lower in at least 4 of 5 seasons.
3. The 95% range for the gain excludes zero. It draws whole games, with the usual random draw (seed 0).

**Also reported, but not part of passing:**

- The range with 20 other random draws (seeds 1 to 20). If any of them includes zero, the result is
  called fragile.
- Years 1–2 and veterans separately: the average miss, and how often they beat our number.
- How often each quarter of players by last-8 average beats our number.

If a stat fails, it keeps `props-v2`, and nothing else is tried.

## Read the result with care

- The pattern was found on 2018–2022, the seasons that test it.
- It is the second idea tested on these seasons today. The first, recent production, failed for
  receiving yards and barely passed for catches. It isn't in use and isn't part of this test.
- This week's results aren't used, and 2023–2026 isn't scored.
