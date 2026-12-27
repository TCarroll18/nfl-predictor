# Stage 20: backup running backs, and easier matchups

Two ideas that came from looking at live results on December 27, 2026 (the first six graded games). Those
results choose nothing here. Written and committed before anything is run. One version of each, with no
retuning. Only 2018-2022 is scored, each season predicted from earlier ones. 2023-2026 isn't loaded.

**Pass rule, for each test:** a lower average miss, better in at least 4 of 5 seasons, and a 95% bootstrap range for
the gain, drawing whole games, that excludes zero. The owner decides whether a pass goes live.

## A. Backup running backs (RB rushing yards)

- **Lead back:** of the running backs who played for the team in its last 4 games, the one with the highest usual share
  of its carries. This is the share the live model already uses.
- **He is out** if he can't play, by the same pregame rosters and injury reports as the live model: Out, Doubtful, on
  reserve, or no longer on the team. After 4 games without him he no longer counts, because the others' recent
  shares then show the change.
- **First question:** in those games, do the remaining backs beat our current projection more than half the time?
- **New inputs:** two, in the part of the model that predicts a back's share of the carries. Both are the lead back's usual
  share, and zero when he plays. One is for the **next back** (the highest usual share among the available backs), and
  one is for **every other back**. The model learns from earlier seasons how much of the missing carries each picks up,
  on top of what it already adds for missing teammates. Everything else, including settings, stays the same.
- **Judged on** every running back we'd project (main group and expanded role) in games with the lead back out.
  All projected running backs together must also have an average miss that is no higher.

## B. Easier matchups

- **Was this already answered? No.** Stage 10 tested five new matchup inputs, and all failed. It never tested the label
  itself, and its notes say so.
- **Easier** means the labels the site calls Easier and Much easier, with the live cutoffs. The label comes
  from the model learned on earlier seasons only. The cutoffs were set from the labels' own spread on 2018-2022, not from results.
- **First question:** do main group players with an easier label beat our current projection more than half the time?
- **Correction:** multiply an easier player's projection by one number for each stat. It is the number that would have given the lowest
  average miss for easier players in earlier seasons' predictions. For 2018, the only earlier season is 2017, so
  it comes from the 2018 model's own numbers for 2017. Other labels aren't changed.
- **Judged on** main group players with an easier label, for each of the seven stats on its own. With seven tests, one could
  pass by luck, so the report says how many passed.
