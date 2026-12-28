# Quick picks: the rules

Set on December 25, 2026, before any list was saved or graded. They don't change because of results.
The minimum gap below was added later that day, also before any list was saved.

## The two lists

Both only hold games that haven't kicked off. Each update saves them twice: once for today's games
(Eastern time) and once for the rest of the week.

- **Most confident winners:** up to 5 picks with the highest win chance.
- **Biggest differences from the market:** up to 10 spreads, totals and player props in one list,
  largest score first.

**Score** = the gap between our number and the market's, before rounding, divided by our average miss
for that kind of number on 2018–2022:

| Spread | Total (stage 12) | Rushing yards | Receiving yards | Receptions | Passing yards |
|---|---|---|---|---|---|
| 10.0880 | 10.8256 | 27.2270 | 26.9492 | 1.8327 | 60.8551 |

Going down that ranking, a row is skipped if its game already has 2 or its player already has 1. If
fewer qualify, the list is shorter.

A high score isn't evidence that we're right. In the 2023–2026 backtest, bigger spread and total gaps
weren't right more often. Player props have never been tested against real lines.

## What is left out

From both lists: games where either QB is unconfirmed, numbers with no line, and picks or lines more
than 24 hours old.

From the differences only: expanded role players, numbers exactly on the line, totals borrowed from
the market, and totals and props in outdoor games until both forecasts, wind and rain, are saved and
under 24 hours old. Spreads and winners don't use the weather, so they don't wait for it.

**Players stepping in for a main starter** are left out of rushing yards and receiving yards, starting
with games that kick off after this rule was added on December 28, 2026. They are the expanded role players
whose team's main back or receiver is out. On 2018–2022 they beat our number 62% of the time for rushing
yards and 56% for receiving yards. The expanded role rule above has left them out since the first list, so
no list changes. They are still logged, and graded on the Track record page.

**Receivers with the missing cornerbacks boost,** from December 28, 2026, must clear the minimum gap below on the same side of the line
with their boosted and unboosted numbers, so the boost can't create a pick by itself. This was the owner's decision. Past lists don't change.

**Players adjusted because their team's top receiver has just gone out,** also from December 28, 2026, must clear it without that adjustment too,
and without the cornerbacks boost if they have both. This was the owner's decision as well.

**Small gaps** are left out of the differences too: anything the site already calls Toss-up or Small.
A gap exactly on the cutoff stays in, as on the other pages.

| Spread | Total | Rushing yards | Receiving yards | Receptions | Passing yards |
|---|---|---|---|---|---|
| under 2 | under 2 | under 5 | under 5 | under 0.4 | under 12 |

The owner added this on December 25, 2026, after seeing the page with that morning's numbers. The
reason: on a day with few games, the list filled up with gaps like half a point, and the site can't
call the same gap both "Toss-up" and one of the biggest differences. **No list had been saved or
graded when this was added,** so no result could have influenced it.

## Saving and grading

- `predictions/quick_picks_log.csv` is add-only. The page shows that saved list.
- For a player prop, the public file never holds the line, a price, the gap, the score or the rank,
  because the line could be worked out from them. It holds when the line was saved, so the website
  can find it in the private repo. Rows are sorted by game and then player name, so their order says
  nothing about the ranking.
- Only **today's** list is graded: the last one saved before each game, against the line on that list.
- Winners are right or wrong, beside the betting favorite in the same games. Differences are
  win-loss-push. Players who didn't play are left out.
- Each percentage has a 95% range that treats one game's rows as linked, and says "Too early to
  judge" under 100 results.

## Reasons

Each row's reason comes from saved data. A total names the weather or the quarterbacks only if they
explain a third of the gap or more. (Missing players were added to those on December 26, 2026, when the
total began to count them. The ranking rule didn't change.) A prop names what moved it only if that is a tenth of the
player's recent workload and efficiency or more. It never depends on the line, because the reason is
public.

For a prop, the page shows a different reason: whatever explains the most of the gap from the line,
on our side. The gap is made of how far his recent workload and efficiency are from the line, plus
what injuries, the expected game script, the opponent and the wind each add. The page works this out
when it opens and never saves it, because it depends on the line. The owner asked for this on December 25, 2026, after
the first lists were saved and before any was graded. It only changes the wording, not which rows are
listed, their order or how they are graded.

"Recent workload and efficiency" was called "usual role" until later that day. Rows saved before then
keep the old words.
