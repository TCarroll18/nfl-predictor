# When one sportsbook is out of step with the others: the measuring rules

Committed on December 30, 2026, before any case was counted. Only the number of saved rows, books and saves had been looked at: Week 16
has 16 games and 6 sportsbooks, and 13 of those games were saved more than once.

This is a measurement of sportsbooks, not of us. It uses none of our projections, and never changes a model, a projection or a pick. It isn't
betting advice. Lines and prices stay in the private repo. Only totals are shown. It uses only lines we save anyway, so it costs no credits.

**Changed later on December 30, 2026: the passing cutoff is 7 yards instead of 3, for games from December 31, 2026 on.** The owner asked for this
after seeing Week 16's results, but before any game in the main result. At 3 yards, 52% of Week 16's passing lines were out of step, against 6% to 9%
for the other stats. The aim was about 1 in 10. Counting each sportsbook and prop once, 6 yards gave 20%, 7 gave 12% and 8 gave 6%, so 7 is the closest.
It was chosen only from how often gaps that size happen. Which side won at 7 yards wasn't looked at. The other cutoffs didn't change, and Week 16 keeps
its original 3-yard cutoff and numbers.

## What counts as out of step

- **A prop** is one player and one stat in one game: rushing yards, receiving yards, receptions or passing yards.
- **A sportsbook's line** needs both an over and an under price. If a sportsbook has several for a prop in one save, use the one whose prices are
  closest, or the lower one if tied, as in `outputs/line_moves_rules.md`.
- **The others' line** is the median of the other sportsbooks' lines in the same save. At least 3 others are needed.
- **Out of step:** the sportsbook's line is at least 3 yards, or at least one full catch, from the others' line, before rounding. For passing
  yards it is at least 7 yards from December 31, 2026 on, and 3 before then. No other cutoff is tried.
- Only lines saved before kickoff count. Two sportsbooks can be out of step on the same prop, and each is a case.

## What is measured

- **The side the others favor:** over if the sportsbook's line is below theirs, under if it is above.
- **The result:** the player's real stat against the out-of-step sportsbook's own line. Pushes are counted separately and left out of the win rate.
  Players who didn't play, or whose stats aren't out, are left out and counted.
- **Break-even:** the win rate needed at that sportsbook's saved price for that side, averaged over the decided cases.
- **Moving toward the others:** compare the sportsbook's line with its own last line saved before kickoff. It moved toward the others' earlier line,
  away from it, or not at all. Cases with no later line from that sportsbook are left out and counted. Because a gap can also close from the other side,
  the same is counted for the others' line: toward the sportsbook, away, or no change.

## What is reported

- **Each case once.** The same gap often shows in both saves, so the main count uses the first save where that sportsbook was out of step on that prop.
- Also separately, for each game's first save and its last save. A game saved only once counts as a first save.
- The number of cases, props and games, by stat and by sportsbook, beside how many lines were checked.
- The win rate, the break-even rate, the difference, and the share that moved toward the others. Each has a 95% range that draws whole games
  (10,000 draws, seed 0). A win rate's or a share's range is never narrower than the usual one, because a few games can look far too certain.

## When it can be judged

- **Week 16 is an early look** and is always reported on its own. Games from December 31, 2026 on are the main result, if tracking goes on.
- Under 100 decided cases or 30 games, it is "too early to judge". This goes for every row.
- Otherwise it is judged once, after the season's last game. We say the others' side did better than break-even only if the 95% range for the
  difference is above zero. The main result is also shown without Week 18, when teams may rest starters.
- The stat and sportsbook rows are only descriptions. None is picked out as a finding, because with this many rows one can look good by luck.
