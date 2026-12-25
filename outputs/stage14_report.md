# Stage 14 results: better player volume

Tested on 2018–2022 by the rules in [stage14_definitions.md](stage14_definitions.md), which were committed
first. 2023–2026 wasn't scored. To repeat: `python -m scripts.compare_prop_volume`.

**Two of the four stats passed: receiving yards and catches.** Rushing yards and passing yards failed, so
they stay as they are. The owner approved building the live version on December 25, 2026. It is
frozen in `stage14_models.json`, trained on 2017–2022, with a pull of 30 on volume: the lowest average
miss over all five test seasons.

## Every test

The gain is how much the average miss falls. Below zero is worse. Ideas 1 and 2 are judged on volume, and
the final miss must be no worse. Idea 3 is judged on the final number.

| Stat | Idea | Gain in volume (95% range) | Seasons won | Gain in final number (95% range) | Seasons won | Result |
|---|---|---|---|---|---|---|
| RB rushing yards | Less pulling | +0.0074 (-0.0047 to +0.0193) | 3 of 5 | -0.0417 (-0.0920 to +0.0066) | 1 of 5 | Dropped |
| RB rushing yards | Recent trends | +0.0245 (-0.0050 to +0.0536) | 3 of 5 | +0.1151 (-0.0197 to +0.2467) | 4 of 5 | Dropped |
| RB rushing yards | Quality of chances | unchanged | – | +0.0024 (-0.0319 to +0.0360) | 2 of 5 | Dropped |
| WR/TE receiving yards | Less pulling | +0.0054 (+0.0028 to +0.0079) | 5 of 5 | +0.0247 (-0.0005 to +0.0492) | 5 of 5 | **Kept** |
| WR/TE receiving yards | Recent trends | +0.0179 (+0.0112 to +0.0248) | 5 of 5 | +0.0702 (+0.0167 to +0.1261) | 5 of 5 | **Kept** |
| WR/TE receiving yards | Quality of chances | unchanged | – | -0.0081 (-0.0351 to +0.0189) | 2 of 5 | Dropped |
| WR/TE receptions | Less pulling | +0.0054 (+0.0029 to +0.0079) | 5 of 5 | +0.0013 (-0.0003 to +0.0028) | 5 of 5 | **Kept** |
| WR/TE receptions | Recent trends | +0.0149 (+0.0086 to +0.0213) | 5 of 5 | +0.0071 (+0.0030 to +0.0114) | 5 of 5 | **Kept** |
| WR/TE receptions | Quality of chances | unchanged | – | -0.0013 (-0.0035 to +0.0010) | 1 of 5 | Dropped |
| QB passing yards | Less pulling | -0.0056 (-0.0218 to +0.0105) | 2 of 5 | +0.0285 (-0.1058 to +0.1670) | 3 of 5 | Dropped |
| QB passing yards | Recent trends | -0.0026 (-0.0105 to +0.0053) | 2 of 5 | -0.0682 (-0.1460 to +0.0098) | 1 of 5 | Dropped |
| QB passing yards | Quality of chances | unchanged | – | -0.0433 (-0.1157 to +0.0306) | 2 of 5 | Dropped |

## How often each quarter beat our projection

Lowest quarter first, by last-8 average. 50% is ideal.

| Stat | Before | After what was kept | Final check |
|---|---|---|---|
| RB rushing yards | 44.6% / 52.5% / 51.3% / 54.9% | no change | Failed: no idea was kept |
| WR/TE receiving yards | 44.0% / 49.7% / 50.8% / 54.4% | 45.7% / 50.8% / 51.0% / 53.2% | Passed |
| WR/TE receptions | 45.1% / 49.3% / 51.5% / 54.1% | 47.0% / 50.6% / 51.6% / 52.6% | Passed |
| QB passing yards | 43.5% / 50.6% / 54.7% / 51.8% | no change | Failed: no idea was kept |

## How to read this

- **The gains are small.** The average miss falls by 0.095 receiving yards (26.949 to 26.854, 95% range
  0.036 to 0.156) and 0.008 catches (1.833 to 1.824, 0.004 to 0.013). Both won all 5 seasons.
- **The star bias shrinks but isn't gone.** It went from 54.4% to 53.2% for receiving yards and from 54.1%
  to 52.6% for catches. The lowest quarter improved more.
- **In the 2022 test alone, the one closest to the live version,** the top quarter stayed at 53.3% for
  receiving yards and went from 52.5% to 51.0% for catches. In 2021 the top quarter already beat us less
  than half the time, and moved further away, to 44.7% and 44.6%.
- **Recent trends did most of the work.** Less pulling gave 0.025 of the 0.095 yards.
- **Rushing trends came close:** the final miss fell by 0.115 yards and won 4 of 5 seasons, but volume won
  only 3 and both ranges include zero. It is judged on volume, so it was dropped.
- **Quality of chances helped no stat.**
- **The two that passed aren't separate evidence.** Both use targets, for the same players and games.
- The problem was found on the same seasons that tested the fix, so the real gain may be smaller.
