# Stage 11: player-value injuries

**Result: failed.** Scored on 2018 to 2022 only.
Each season is predicted from earlier seasons, with settings chosen from earlier seasons.

| Season | Log loss: chosen | Log loss: stage 11 | Spread miss: chosen | Spread miss: stage 11 |
|---|---|---|---|---|
| 2018 | 0.6290 | 0.6286 | 10.21 | 10.20 |
| 2019 | 0.6304 | 0.6319 | 10.32 | 10.32 |
| 2020 | 0.6006 | 0.6009 | 9.87 | 9.88 |
| 2021 | 0.6404 | 0.6423 | 11.03 | 11.01 |
| 2022 | 0.6199 | 0.6213 | 9.02 | 9.03 |
| all | 0.6242 | 0.6251 | 10.09 | 10.09 |

| Rule, fixed beforehand | Met? |
|---|---|
| Lower average log loss | no |
| Wins at least 4 of 5 seasons | no (1) |
| Average spread miss no worse | yes |

- **Log loss gain:** −0.0010 (95% range −0.0022 to +0.0002).
- **Spread gain:** +0.0019 points (95% range −0.0158 to +0.0194).
- **Several injuries in one group:** allowing them to count extra changed log loss by
  +0.0000 (95% range −0.0001 to +0.0001).

**Stage 11 is closed.** No more settings will be tried, and it isn't logged or shown.

A gain above zero is better. Passing only means it may be shown as a challenger that is
"not proven". It doesn't replace the chosen model.
