# Stage 23: a Role Score for running backs

Committed on December 27, 2026, before any stage 23 code was run. RB rushing yards only, compared with `props-v1`, the
version in use. The question came up because Bijan Robinson is out today, but no result from this season is used.

## The score

A back's expected carries, from 10 inputs. All come from his earlier games:

| Input | Definition |
|---|---|
| Carry share: last game, last 3, last 8 | his carries divided by his team's, averaged over those games |
| Snap share: last game, last 3, last 8 | his share of offensive snaps, averaged over those games |
| Carries per snap | his carries in his last 8 divided by his offensive snaps in them |
| Recent yards | rushing yards per game over his last 8 |
| Young | 1 in his first two seasons, as in stage 16 |
| Team's usual carries | the team rating the model already uses |

- **The rules for games are the ones from stage 17:** only games he played count, the ones he has are used if there are
  fewer than 3 or 8, and a last game he left injured is left out.
- **Learning:** ridge regression with a pull of 100, on the carries he then had, in 2013–2017. It learns from backs with
  at least 4 earlier games and **4 carries a game** over their last 8. That is lower than the main group's 8, so that
  it also learns from backups, who this is for.
- **The weights are then fixed.** Rows in 2017 use weights from 2013–2016, so it never grades games it learned from.
- **In the model:** the score divided by the team's usual carries joins the share-of-carries step as one new input. How
  much the model trusts it is learned from earlier seasons. Everything else stays the same, including the settings
  and what the model already adds for missing teammates.

## Passing

Only 2018–2022 is scored, each season predicted from earlier ones. All five must be true:

1. For the main group, the average miss in rushing yards is lower.
2. It is lower in at least 4 of 5 seasons.
3. The 95% range for the gain excludes zero. It draws whole games (seed 0). The low end is also above zero in
   20 other random draws (seeds 1 to 20).
4. For every back we project (main group and expanded role), the average miss is no higher.
5. For the remaining backs when the lead back is out, as defined in stage 20, the average miss is no higher.

One version, with no retuning after the results. If it fails, nothing changes. If it passes, the owner sees the results
before anything goes live.

Also reported: carries projected and real, and how often players beat our number, for the main group, the remaining backs
when the lead back is out, and the next back.

## Read the result with care

- **This isn't a fresh test.** Stage 20 already looked at backups on these seasons, and stage 17 found that the same idea
  works for receivers on them. A pass is weaker evidence than one on new games.
- Before anything is scored, a test scrambles a week's results and every later one, and checks that no input changes.
- 2023–2026 isn't loaded, and no betting lines or prop credits are used.
