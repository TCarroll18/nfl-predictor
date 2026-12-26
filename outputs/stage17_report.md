# Stage 17 results: Role Score, and teams out of the race

Tested on 2018–2022 by the rules in [stage17_definitions.md](stage17_definitions.md), which were committed
first. 2023–2026 wasn't scored. To repeat: `python -m scripts.compare_prop_role`.

**Part A, the Role Score, passed for receiving yards and catches. Part B, the late-season factor, failed for
both.** The version with Part A is frozen in `stage17_models.json` as `props-v4`.

| Stat | Part | Average miss before | After | 95% range for the gain | Seasons won | Other draws above zero | Result |
|---|---|---|---|---|---|---|---|
| Receiving yards | A | 26.8219 | 26.7532 | +0.0118 to +0.1274 | 4 of 5 | 20 of 20 | **Passed** |
| Receiving yards | B | 26.7532 | 26.7531 | -0.0003 to +0.0004 | 5 of 5 | 0 of 20 | Failed |
| Catches | A | 1.8243 | 1.8192 | +0.0003 to +0.0099 | 4 of 5 | 20 of 20 | **Passed** |
| Catches | B | 1.8192 | 1.8193 | -0.0001 to +0.0000 | 1 of 5 | 0 of 20 | Failed |

Part A's gain by season:

- Receiving yards: 2018 +0.109, 2019 +0.083, 2020 +0.113, 2021 +0.049, 2022 -0.008
- Catches: 2018 +0.012, 2019 +0.009, 2020 +0.009, 2021 -0.006, 2022 +0.003

## Part A by group

| Stat | Group | Player games | Average miss | Beat our number |
|---|---|---|---|---|
| Receiving yards | Years 1–2 | 1,605 | 27.529 to 27.491 | 50.7% to 50.3% |
| Receiving yards | Veterans | 6,222 | 26.640 to 26.563 | 49.6% to 49.9% |
| Receiving yards | Left last game injured | 104 | 23.914 to 24.150 | 41.3% to 38.5% |
| Receiving yards | Part B players | 92 | 21.098 to 21.098 | 52.2% to 52.2% |
| Catches | Years 1–2 | 1,605 | 1.775 to 1.770 | 53.3% to 51.2% |
| Catches | Veterans | 6,222 | 1.837 to 1.832 | 49.7% to 50.0% |
| Catches | Left last game injured | 104 | 1.631 to 1.636 | 46.2% to 41.3% |
| Catches | Part B players | 92 | 1.439 to 1.453 | 58.7% to 56.5% |

How often each quarter by last-8 average beat our number, lowest first:

- Receiving yards: 45.7% / 50.4% / 50.5% / 52.7%, then 46.6% / 50.7% / 50.2% / 52.3%
- Catches: 47.0% / 50.6% / 51.6% / 52.6%, then 47.4% / 50.3% / 50.6% / 53.0%

## How to read this

- **The gain is small, and smaller than the prototype's:** 0.07 yards, not 0.21. The version in use already
  had recent trends and experience.
- **It isn't a fresh test.** The prototype was scored on 2018–2022 before this, which is why the idea was
  tried. Several other ideas have been tried on these seasons too, so one could pass by luck.
- **Catches passed narrowly,** and their top quarter moved slightly further from 50%.
- **Receiving yards were slightly worse in 2022,** the most recent season tested.
- **Leaving out a game he left injured didn't help.** Those players were already falling short of our number,
  and did so a little more often. There are only 104, so this isn't certain, and the rule was
  fixed before the test, so it stays. The Player props page warns about it.

## Part B

After 13 games, for the 3rd to 5th receivers by recent targets on a team winning under 35%. In a separate check
of 2007–2022, these players gained 109% of their recent yards (±8). **That check included the test seasons,
2018–2022.** Here it covered only 92 of 7,827 projections, and changed almost nothing. The factor's weight was
learned from 105 games in 2013–2017. With so few players, a real effect could easily fail.

## Leaks

Before scoring, every result from week 15 of 2021 on was scrambled, and most players were taken out of those
games. None of the 19,370 rows through that week changed. Teammates are ranked from who played in the
team's last 4 games and could play before kickoff, never from who then played.
