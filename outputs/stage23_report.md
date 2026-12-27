# Stage 23 results: a Role Score for running backs

By the rules in [stage23_definitions.md](stage23_definitions.md), committed first (ea9da60). Only 2018-2022 was scored,
each season predicted from earlier ones. 2023-2026 wasn't loaded, and no betting lines or prop credits were used.

**It passed all five parts of its rule.** The version is frozen in `stage23_models.json` as `props-v5`.

| Average miss, RB rushing yards | Player games | Before | After | Gain (95% range) | Seasons won |
|---|---|---|---|---|---|
| **Main group (decides it)** | 3,233 | 27.23 | 26.85 | +0.37 (+0.21 to +0.53) | 5 of 5 |
| Every back we project | 3,472 | 26.96 | 26.59 | +0.37 (+0.22 to +0.52) | 5 of 5 |
| Remaining backs, lead back out | 406 | 25.38 | 24.86 | +0.52 (+0.04 to +0.99) | 5 of 5 |
| Next back, lead back out | 271 | 27.19 | 26.43 | +0.76 (+0.12 to +1.39) | 5 of 5 |
| Main group, lead back plays | 3,008 | 27.28 | 26.93 | +0.36 (+0.19 to +0.52) | 5 of 5 |

For the main group, the low end of the range was above zero in 20 of 20 other random draws. Its gain by
season: 2018 +0.86, 2019 +0.29, 2020 +0.26, 2021 +0.41, 2022 +0.06.

| | Beat our number before | After (95% range) | Carries before | After | Real |
|---|---|---|---|---|---|
| **Main group** | 50.8% | 49.6% (48.0% to 51.2%) | 12.7 | 12.8 | 12.5 |
| Every back we project | 51.5% | 50.4% (48.8% to 52.0%) | 12.4 | 12.4 | 12.3 |
| Remaining backs, lead back out | 52.5% | 51.7% (46.9% to 56.5%) | 10.2 | 10.3 | 10.9 |
| Next back, lead back out | 55.7% | 53.5% (47.8% to 59.2%) | 11.4 | 11.5 | 12.4 |
| Main group, lead back plays | 51.3% | 50.0% (48.4% to 51.7%) | 12.8 | 12.8 | 12.6 |

## How to read this

- **It is a small gain:** about 0.4 yards on an average miss of 27. It was smallest in 2022.
- **It helps backups by telling them apart, not by raising them all.** When the lead back is out, we still project a little
  less work than they really get, and the next back still beats our number more than half the time.
- **It isn't a fresh test.** Stage 20 had already looked at backups on these seasons, and stage 17 found the same idea works
  for receivers on them, so the real gain may be smaller.
- The live code repeats the tested projections for four past weeks (`python -m scripts.check_live_props`).

To repeat: `python -m scripts.compare_back_role`.
