# "Not enough history" on the Player props page

Committed on December 29, 2026, before any game it covers. It only changes what the page shows. No projection, model, line or past pick changes.

## Who it covers

A wide receiver or tight end in an **expanded role** with **fewer than 8 targets in total over his last 8 games**. With fewer than 8 games played, it is
fewer targets than games, so under one a game either way. It covers his receiving yards and catches. The main group, running backs and quarterbacks aren't covered.

## What changes

- The page shows "Not enough history" instead of our number. His last-8 average and any line still show. A number set by hand still shows, because the owner chose it.
- The number is still logged, as before, in `predictions/props_log.csv`.
- **The choice is made before kickoff,** from the same earlier games the projection uses. It is saved in `predictions/props_hidden_log.csv`, an add-only log, for every
  expanded role receiver, shown or hidden. The last choice saved before kickoff counts, so nothing can be hidden or shown again once the game starts.
- It starts with games on **December 31, 2026**, Eastern time. Earlier results stay as they are.
- From then on, hidden numbers don't count anywhere on the Track record page, including the reviews of the two owner's adjustments.
- They are still graded in the background: `python -m scripts.check_hidden_props` prints them on their own line.

## Where 8 comes from

**It is a display choice, not a proven line.** It was picked on 2018–2022, with each season projected from earlier ones only.

- **The first test was thrown out after its results were seen.** It called a group too thin if its players averaged at least 25% more or less than our number, and it gave a cutoff
  of 24 targets. But our numbers aim for the middle result, and an average is pulled up by a few big games, so it was a poor test.
- **The second test** asked whether our number is closer than the player's own last-8 average:

| Targets, last 8 games | Player games | Gain, yards (95% range) | Gain, catches (95% range) |
|---|---|---|---|
| Under 8 | 219 and 217 | −0.33 (−1.01 to +0.35) | −0.02 (−0.08 to +0.04) |
| 8 or more | 733 and 736 | +0.66 (+0.16 to +1.16) | +0.06 (+0.02 to +0.10) |

Because the second test was chosen after seeing the first one's results, 8 can't be called proven.

Running backs showed no reason for a cutoff: with little recent work our numbers did no worse than their last-8 average, over few cases (22 for rushing, 88 for receiving).

## After the season

Use the background results to check whether 8 was the right cutoff. Don't change it before then.
