# Stage 17: a Role Score for receivers, then a late-season factor

Committed on December 26, 2026, before any stage 17 code was written. WR and TE only. Receiving yards are
compared with `props-v3` and catches with `props-v2`, the versions in use.

## Part A: Role Score

A receiver's expected targets, from 12 inputs. All come from his earlier games:

| Input | Definition |
|---|---|
| Target share: last game, last 3, last 8 | his targets divided by his team's, averaged over those games |
| Snap share: last game, last 3, last 8 | his share of offensive snaps, averaged over those games |
| Targets per snap | his targets in his last 8 divided by his offensive snaps in them |
| Air yards share | his share of his team's air yards, averaged over his last 8. 0 if the team had none |
| Recent yards | receiving yards per game over his last 8 |
| Tight end | 1 for a TE, 0 for a WR |
| Young | 1 in his first two seasons, as in stage 16 |
| Team's usual targets | the team rating the model already uses |

- Games count only if he played. If he has fewer than 3 or 8, the ones he has are used. Games with no snap
  count, which means all of 2012, are skipped in the snap inputs.
- **Learning:** weighted ridge regression with a pull of 100, as in the other steps, on the targets he then
  had. It learns from the main group (at least 4 earlier games and 4 targets a game over his last 8) in
  2013–2017. Rows with a missing input are left out of learning. Later, a missing input counts as average.
- **The weights are then fixed.** For rows in 2017, which the full model learns from, the score uses weights
  from 2013–2016, so it never grades games it learned from.
- **In the model:** the score divided by the team's usual targets joins the share-of-targets step as one new
  input. How much the model trusts it is learned from earlier seasons, starting with 2017, like every
  other input. Nothing else changes.

**Left his last game injured.** If play-by-play names him as injured in his last game, and his snap share in
it was under 75% of his average over the 8 games before, that game is left out of all his Role Score inputs.
The game before it becomes his last game. He is matched by team and shirt number.

## Part B: team out of the race

One more input to the Role Score, 1 when all of these are true and otherwise 0:

- His team has played at least 13 regular-season games this season.
- It has won under 35% of them. A tie is half a win.
- He ranks 3rd, 4th or 5th in targets per game over his last 8, among his team's RBs, WRs and TEs.

**Who is ranked:** those who played for the team in any of its last 4 games, minus anyone Out, Doubtful, on
reserve or off its roster before kickoff. Who then played is never used. A receiver who isn't in that
group doesn't get the factor. Ties go to the higher last-8 yards, then the player ID.

The Role Score is learned again with this input, on the same 2013–2017 games. It is compared with Part A,
and only for a stat where Part A passed.

## Passing

Each part and each stat is judged on its own, on the stage 10 main group in 2018–2022. Every season is
predicted from earlier seasons, with the settings and pulls already chosen for it. All four must be true:

1. The average miss in the final number is lower.
2. It is lower in at least 4 of 5 seasons.
3. The 95% range for the gain excludes zero. It draws whole games (seed 0).
4. The low end of the range is also above zero in 20 other random draws (seeds 1 to 20).

If Part A fails for a stat, that stat stops there. Nothing is tuned or tried again after the results.
Also reported: how often each quarter by last-8 average beats our number, and years 1–2 beside veterans.

## No information from the game being predicted

Before anything is scored, a test scrambles the results of a game and every later one, and checks that no
input changes. Another checks that the live code gives the same inputs as the test code.

## Read the result with care

- **Part A isn't a fresh test.** A separate prototype, trained on 2013–2017, was already scored on
  2018–2022. It beat trends plus experience by 0.21 receiving yards (95% range 0.15 to 0.26, 5 of 5 seasons),
  mostly from last-game snap share. That is why it is being tried.
- **Part B's check included the test seasons.** In 2007–2022, these players gained 109% of their recent
  yards (±8). It covers only about 1% of the test projections, so a real effect could easily fail.
- Several ideas have now been tried on 2018–2022, so one could pass by luck.
- This week's results aren't used, and 2023–2026 isn't scored.
