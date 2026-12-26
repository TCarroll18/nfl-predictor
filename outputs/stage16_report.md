# Stage 16 results: player experience

Tested on 2018–2022 by the rules in [stage16_definitions.md](stage16_definitions.md), which were committed
first. 2023–2026 wasn't scored. To repeat: `python -m scripts.compare_prop_experience`.

**Receiving yards passed and catches failed.** The owner approved it for receiving yards on December 26,
2026. It is frozen in `stage16_models.json` as `props-v3`, trained on 2017–2022. Catches keep `props-v2`.

| Stat | Average miss before | After | 95% range for the gain | Seasons won | Other draws above zero | Result |
|---|---|---|---|---|---|---|
| Receiving yards | 26.854 | 26.822 | +0.0031 to +0.0610 | 5 of 5 | 20 of 20 | **Passed** |
| Catches | 1.8243 | 1.8227 | -0.0007 to +0.0039 | 4 of 5 | 0 of 20 | Failed |

## Years 1–2 and veterans

| Stat | Group | Player games | Average miss | Beat our number | Real targets | Our targets |
|---|---|---|---|---|---|---|
| Receiving yards | Years 1–2 | 1,605 | 27.619 to 27.529 | 53.5% to 50.7% | 6.12 | 5.90 to 6.17 |
| Receiving yards | Veterans | 6,222 | 26.657 to 26.640 | 49.3% to 49.6% | 6.24 | 6.31 to 6.25 |
| Catches | Years 1–2 | 1,605 | 1.775 to 1.771 | 53.3% to 49.7% | 6.12 | 5.91 to 6.17 |
| Catches | Veterans | 6,222 | 1.837 to 1.836 | 49.7% to 50.4% | 6.24 | 6.31 to 6.25 |

How often each quarter by last-8 average beat our number, lowest first:

- Receiving yards: 45.7% / 50.8% / 51.0% / 53.2%, then 45.7% / 50.4% / 50.5% / 52.7%
- Catches: 47.0% / 50.6% / 51.6% / 52.6%, then 46.9% / 50.2% / 51.5% / 52.7%

## How to read this

- **The gain is small:** about 0.03 yards a player. Young receivers gain the most, and veterans drop a little.
- **Most of it is being young, not the trend.** The weight is about 1% of the team's targets, whatever
  his recent trend is.
- **The evidence is weaker than it looks.** The pattern was found on 2018–2022, the seasons that tested
  it, and this was the second idea tried on them that day. Recent production, the first, isn't used.

## The same pattern in 2008–2017

In a separate check of 2008–2017 player stats, receivers in years 1–2 gained 107% of their last-8 yards
after a jump in targets (last 3 at least 1.5 above last 8), and veterans 98%. In 2018–2022 it was 105% and
94%. The owner supplied these numbers. The check isn't part of the test, and this repo's code doesn't repeat it.

## The tag

The Player props page marks these players "Rising young receiver": WR or TE, in years 1–2, with last-3
targets at least 1.5 above their last-8 average. It is information only.
