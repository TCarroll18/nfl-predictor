# Stage 9: results for the four signals

No signal passed. All four are labeled "not proven" and are still tracked.

## 2006-2022

These are the seasons the ideas came from, so good records here are expected and don't
prove anything. The definitions were committed first and are in
[stage9_definitions.md](stage9_definitions.md).

| Signal | Record (wins-losses-pushes) | Rate | 95% range |
|---|---|---|---|
| Wind: under | 246-197-4 | 55.5% | 50.9% to 60.1% |
| Special teams: better team | 473-418-25 | 53.1% | 49.8% to 56.3% |
| New QB: under | 230-189-9 | 54.9% | 50.1% to 59.6% |
| Run matchup: better team | 449-447-20 | 50.1% | 46.8% to 53.4% |
| *Every game's under, for comparison* | 2270-2234-72 | 50.4% | 48.9% to 51.9% |

- Breaking even takes 52.4%. Every signal's range includes it, so none is clearly
  profitable even here.
- **The run matchup can't pass.** The rule also needs a 2006-2022 record above 52.4%.
- **Two special teams versions were compared before the definition was fixed.** An
  average of the last 8 games was weaker. Before the definitions were committed, the
  project owner reported 52.1% for it and 53.8% for the weighted average. The committed
  code gives the same 52.1% (463-426-27), but 53.1% for the weighted average. The reason
  for that difference isn't known, and nothing was changed to match it. Because the
  better version was kept, its record here is flattering.
- Four of the 3,271 outdoor US games had no archived forecast, so they have no wind signal.

## The test: 2023 to December 21, 2026

This ran once, on 1,079 games, with everything fixed beforehand. The adjusted p-value
corrects for testing four ideas (Holm), and had to be below 0.05.

| Signal | Record (wins-losses-pushes) | Rate | 95% range | p-value | Adjusted | Label |
|---|---|---|---|---|---|---|
| Wind: under | 60-36-2 | 62.5% | 52.5% to 71.5% | 0.029 | 0.117 | Not proven |
| Special teams: better team | 63-47-4 | 57.3% | 47.9% to 66.1% | 0.176 | 0.527 | Not proven |
| New QB: under | 52-68-1 | 43.3% | 34.8% to 52.3% | 0.981 | 1.000 | Not proven |
| Run matchup: better team | 110-104-3 | 51.4% | 44.7% to 58.0% | 0.639 | 1.000 | Not proven |
| *Every game's under, for comparison* | 520-552-7 | 48.5% | 45.5% to 51.5% | | | |

- **Wind came closest.** Alone it would have passed, but with four ideas, one looking
  this good by luck is fairly likely (about 12%).
- **The new QB idea did worse than break-even** after looking good on 2006-2022.
- **Special teams was on in about 11% of games, not 20%.** Its cutoff was fixed from
  2006-2022, and gaps that big have become rarer. The cutoff stays as it is.
- "Not proven" doesn't mean false. These samples would usually miss a modest edge.
