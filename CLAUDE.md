# NFL Game Predictor

A portfolio project that predicts the winner of NFL games. I'm building it to
learn and to show employers, so I need to be able to explain every part of it.

## How to work with me
- Explain your plan before writing code, and keep each change small.
- When there's a real choice (features, models, metrics), give me the options
  and let me decide.
- After each change, explain what it does and why in plain language.
- Prefer simple, readable code over clever code.
- Don't commit or push unless I ask. The GitHub workflow may commit and push its own
  prediction, reason, rating, score, last-run, forecast, signal, player result and quick picks files.

## Setup
- macOS, Python virtual environment in `.venv`
- Activate: `source .venv/bin/activate`
- Install: `python -m pip install -r requirements.txt`
- Data comes from `nflreadpy`. It returns Polars tables, so convert them with
  `.to_pandas()`. Don't use `nfl_data_py`, which is deprecated.

## Modeling rules
- No data leakage: features for a game may only use information available
  before kickoff. Rolling stats must exclude the game being predicted.
- Split by time, never randomly: train on older seasons, test on newer ones.
- Always compare against the baseline of picking the home team every time.
- Report accuracy and log loss, including when the results are disappointing.
- Betting lines are only a benchmark, never a model input.
- All choices between features, models and settings, in every stage, use seasons
  before 2023. Results from 2023–2026 are reported, never used to choose.
- From stage 3 on, a new model must beat the best earlier model on pre-2023
  seasons, including original Elo, not just a refitted version of it.
- In stage 5, a model replaces the default (original Elo + QB) only if, on
  2018–2022, it has a lower average log loss, wins at least 4 of 5 seasons, and
  the 95% bootstrap range for its gain excludes zero. If several pass, take the
  lowest log loss. The stage 4 challenger stays a challenger.
- Stage 5 chose model (a), logistic regression with all seven inputs, on
  2018–2022. It stays the chosen model whatever the final test on 2023–2026
  shows. That test runs once, and no model is changed because of it.
- In stage 8, the margin comes from the chosen model's win chance, so it never
  contradicts the pick. The win model itself doesn't change.
- The stage 8 total model passes only if, on 2018–2022, its average miss is lower
  than both the average of all earlier seasons since 2015 and the average of the
  previous 267 games. Against the first of these, it must also win at least 4 of 5
  seasons, with a 95% bootstrap range for its gain that excludes zero.
- If the total model fails, show the market's total and a score built from our
  margin and that total, labeled "Score uses the betting market's total". Log
  which total was used. Those totals and scores never count as our model's
  predictions in the track record.
- Stage 8 is tested on 2023–2026 once, after it is frozen, committed and approved.
  Both frozen models, the margin and the total, stay whatever that test shows. If
  the total did no better than both simple averages, the How it works page says so.
- Automatic runs may log picks without anyone confirming the QBs. Corrections come
  only from `qb_overrides.csv` and apply to that week only. A QB in real doubt with
  no correction is still logged, but shown as "QB unconfirmed". Real doubt means the
  sources disagree, he is Questionable, he isn't on the active roster, or he is on
  the injury report with no final status and didn't practice fully. Not starting the
  last game isn't enough.
- An invalid correction is ignored and its team shown as "QB unconfirmed". The other
  picks are logged, and the run shows as failed. A corrected QB who is Out, Doubtful
  or on reserve is replaced by the next available QB, shown as "QB unconfirmed".
- `player_status_overrides.csv` sets a player's status by hand, for news the injury file doesn't have yet.
  Status is only Out or Active, for that week only, and QBs aren't allowed: they go in `qb_overrides.csv`. It
  feeds everything that uses injuries, and those players show "Set by hand". A bad row is ignored with a
  warning and never blocks or fails the update. It never changes a game that has started.
- `hand_projections.csv` replaces a player's number on the Player props page only, for one week, shown as "Set
  by hand" beside the model's. The model's number is still the one logged, graded and used in Quick picks. Set
  one before kickoff only, never change it after, and never work it out from the betting line.
- Never log a prediction after kickoff, or edit or delete a logged one.
- Never label anything as a bet or recommend one.
- Cards show "Our side" of the market's spread and total, such as "Eagles +6.5". It is always the
  side the Track record page grades, from the numbers before rounding, and is never called a play.
- Stage 9 signals are called "tracked signals". They are separate from the models, and
  no model uses them. Their definitions are fixed in `outputs/stage9_definitions.md`.
  All four are tracked whatever the 2023–2026 test shows. That test runs once, and only
  sets each label: "passed" or "not proven".
- The Track record page counts only the last prediction logged before kickoff, against
  the line saved with it, never a later one. If that prediction has no saved spread and
  total, the game is left out of those results. A game with no line when logged is left
  out of the comparison with the market.
- Against the line, a push is shown but left out of the percentage. A tied game still
  counts for the spread and total. Overtime counts. If our number is exactly on the
  line, it has no side and no result.
- Gaps from the market are grouped as under 2, 2 to 4 (including both) and more than 4
  points, before rounding, and labeled Toss-up, Lean and Strong. The labels describe
  the gap, so pages must say that in the backtest Strong ones weren't right more often.
  Strong is compared with Toss-up using a 95% range for the difference, and is too early
  to judge until both have 100 decided games. A line that moves past our number moved toward it.
- Every live percentage shows its number of games and 95% range, and says "Too early to
  judge" under 100 decided games. Results against the line also show 52.4%, the
  break-even rate at -110 odds.
- The 2023–2026 backtest against the line uses these same rules and the saved stage 8
  test predictions. It runs once, is labeled a backtest, and nothing is tuned to it.
- Stage 10 projects player stats. It is separate from the win, margin and total models,
  which never use it. It may use our saved wind forecasts and our own spread and total,
  an exception to the rule that forecasts aren't used in models. Prop lines and prices
  are a benchmark, never an input.
- Every stage 10 choice uses seasons before 2023. Its one-time test on 2023–2026 stays on
  hold and only covers games through December 21, 2026. It runs once, after everything is
  frozen, committed and approved.
- Live player projections are graded for games from December 24, 2026 on, Eastern time. Never
  use live results to change the frozen models.
- Grading uses the last projection logged and the last line saved before kickoff. It covers
  our average miss beside the last-8 average and the line, on the same players, and how often
  the result landed on our side. Players who didn't play and players with no line are left
  out, pushes are counted separately, and the expanded role group is shown separately.
- Player prop gaps are Small, Medium or Large, before rounding, and Medium includes both ends:
  5 to 10 yards for rushing and receiving, 0.4 to 0.8 for receptions, 12 to 24 for passing
  yards. Strong plus counts as Plus, and Strong minus as Minus. Pages call these matchups Much easier,
  Easier, Average, Tougher and Much tougher, because they rate the opponent and not the line.
- Break-even for props is the average over the books with that line, at the saved prices.
  Ranges draw whole games and are never narrower than the usual one. Under 100 decided results
  is "Too early to judge".
- The Player props box at the top of the Track record page adds up every stat for the main
  group, by these same rules. The expanded role group's record is a separate line in it.
- A stage 10 market passes only if, on 2018–2022, its average miss is lower than both the
  average and the median of the player's last 8 games. Against each, it must win at least
  4 of 5 seasons, with a 95% bootstrap range for its gain that excludes zero. The bootstrap
  draws whole games. A failed market is left off the Player props page, which says why.
- Only the main group counts toward that: at least 4 earlier games, and a last-8 average of
  8+ carries (RB) or 4+ targets (WR/TE), or the starting QB. Players who didn't play are
  left out.
- The expanded role group is players below that cutoff who move into a starting spot
  because a teammate ahead of them on the depth chart is Out, Doubtful or on reserve, using
  only pre-kickoff information. It is reported separately and never counts toward the rule.
- In past games, stage 10's starting QB is the first to drop back. Live, it is the QB in the
  logged pick.
- A stage 10 matchup idea is kept only if, added to what was kept before it, it lowers the
  average miss on 2018–2022, wins at least 4 of 5 seasons, and its 95% range excludes zero.
- From December 31, 2026, every game's prop lines are saved twice: early, the evening before (noon for Thursday games), and late, after noon
  for games up to 3:30 PM, at 2:47 PM on weekends for later afternoon games, and at 6:07 PM for night games. Nothing is saved after kickoff.
  A game without its late save is marked as missing it. Pages show when lines were saved. The cap is 450 credits a month.
- Whether lines move toward our projections is measured by `outputs/line_moves_rules.md`, judged once after the season, and never
  used to change a model.
- Don't show a chance of going over a prop line until it has been tested on real lines.
- **Star ratings** rank how strong the case is for one side of each prop line, from 1 to 5, or Skip, by `outputs/star_rules.md`, with ranges locked in
  `outputs/star_ranges.json`. The star rules, including the matchup half star, are the owner's decision on December 30, 2026, and haven't passed a test against real lines. Never
  change a range or cutoff because of results. They change no projection and aren't used in Quick picks.
- Ratings, their chances and tags are saved only in the private repo's `star_log.csv`, and the page never shows a chance. Showing it can be looked at once each
  star level has 100 graded picks. QB rushing yards show "Not rated", because their chances ran 5 to 6 points high in testing. Their rating is still saved.
- The Track record page grades the last rating saved before kickoff, from the game on December 31, 2026 on. Week 16 is a look back only and never counts.
  "Top picks" are 4★ and 5★ together. "Flipped side" tags a pick whose range leans the other way from our projection. Both are tracked and score nothing.
- The star step must never stop lines or projections from saving. The projection scripts only load the star code after everything else is saved.
- Prop lines, their prices and the API key never go in this repo or a workflow's output.
  The workflow may commit the public props files.
- Stage 11 is a challenger: a copy of the chosen model with a player-value injury input in
  place of missing regulars. The chosen model, its margin and the total never change
  because of it.
- Stage 11 may be shown and logged only if, on 2018–2022, it beats the chosen model on
  average log loss, wins at least 4 of 5 seasons on log loss, and its average spread miss is
  no worse. It is then labeled a challenger that is "not proven". Its 95% bootstrap range is
  always reported, but this rule doesn't need it to exclude zero.
- Passing that rule never replaces the chosen model. That would still need the stage 5 rule,
  including a 95% range that excludes zero.
- Stage 11 was tested on 2018–2022, failed and is closed. Don't try more settings.
- If stage 11 fails, it isn't logged or shown, and the How it works page says so.
- Stage 11 settings are picked for each season from earlier seasons only. The frozen setting
  is then picked on 2018–2022. It never uses 2023 or later, its live predictions aren't
  scored, and they stay off the Track record page. Any later test needs approval first.
- In stage 11, a player's usual snap share is the median of his recent games, so a game he
  left early doesn't lower it. The chosen model keeps its average. Past weekly depth charts
  have no dates, so stage 11 uses the previous week's chart.
- Stage 12 adds a weather and QB adjustment to the stage 8 total. Its inputs are fixed in
  `outputs/stage12_definitions.md`: forecast wind, forecast rain and QB changes. This is an
  exception to the rule that forecasts aren't used in models. Snow and cold are kept separate
  from rain, and get no adjustment.
- The stage 12 total replaces the stage 8 total only if the version with all three inputs, on
  2018–2022, has a lower average miss than stage 8, is better in at least 4 of 5 seasons, and
  has a 95% bootstrap range for its gain that excludes zero. Each input alone is reported but
  can't pass. 2023–2026 isn't scored.
- The adjustment is learned only from misses of totals that used earlier games only.
- If stage 12 passes, it is the only total shown, the score uses it, and the stage 8 total is
  still logged in the background. If it fails, the stage 8 total stays, with a short warning on
  rainy or windy games. Show one total, never two. The winner and spread never change because
  of it, and the player projections keep using the stage 8 total.
- The Track record page keeps one live total record, with the date any new total took over.
- Stage 12's total passed on 2018–2022 and is frozen in `outputs/stage12_total.json`. Stage 18 now adds to it. The Track
  record page counts the last total logged before kickoff, with the line saved with it.
- A card says what moved the total in one short line: weather when it lowers the total by a
  point or more, and a QB change of a point or more only when a team has a new starter.
- Rain isn't used in any player projection. It passed only for receiving yards, where the
  owner left it out: the gain was too small to justify changing a frozen projection.
- Stage 14 tests better player volume in three steps, fixed in `outputs/stage14_definitions.md`: less
  pulling to average, recent trends, then quality of chances. Each stat is tested on its own.
- Ideas 1 and 2 are kept only if, on 2018–2022, they lower the average miss in volume, win at least 4
  of 5 seasons with a 95% range that excludes zero, and leave the final average miss no worse. Idea 3
  is judged the same way on the final number.
- A stage 14 version replaces the current one for a stat only if the top and bottom quarters of players
  also beat our projection closer to 50% of the time, and neither middle quarter moves more than 2
  percentage points further away. The owner sees every result before anything goes live.
- Stage 14 passed for receiving yards and catches and is closed. That version is frozen in
  `outputs/stage14_models.json`. Passing yards keep the stage 10 version, as rushing yards did until stage 23. The replaced
  version is still logged in the background, in `predictions/props_old_log.csv`, and never shown.
- Stage 18 tested counting missing players in the total, by `outputs/stage18_definitions.md`. **It failed
  its rule** on 2018–2022: a gain of 0.06 points, a 95% range of −0.01 to +0.12, 4 of 5 seasons, and 0 of
  20 other draws above zero. The owner chose to use it anyway on December 26, 2026 (`total-v3`, frozen in
  `outputs/stage18_total.json`). Always describe it that way, never as passed. It isn't a precedent, and
  no other setting is tried.
- The stage 18 total is the only total shown, and the score uses it. It is logged in
  `predictions/total_injury_log.csv`. The stage 12 total (`total-v2`) is still logged in the background, in
  `predictions/total_log.csv`, and the Track record page compares the two.
- After the stage 18 total's first 100 finished live games, by kickoff, if its average miss is higher than
  the stage 12 total's on the same games, switch back by setting `in_use` to false in
  `outputs/stage18_total.json`. Games that already showed the stage 18 total keep it in the record.
- A card says when injuries on both teams together move the total by a point or more, such as "Missing
  defenders: +3 points".
- Stage 16 tested whether a receiver is in his first two seasons, by `outputs/stage16_definitions.md`.
  It passed for receiving yards (`props-v3`) and failed for catches. It is closed.
- Stage 17 tested a Role Score for receivers, then a factor for teams out of the race, by
  `outputs/stage17_definitions.md`. The Role Score passed for receiving yards and catches, which both use
  `outputs/stage17_models.json` (`props-v4`). The late-season factor failed for both and isn't used. It is
  closed. `props_old_log.csv` logs the version each stat used before: `props-v3` for receiving yards and
  `props-v2` for catches.
- Stage 20 tested raising backup running backs and easier matchups, by `outputs/stage20_definitions.md`. Backups
  failed. Only RB receiving yards passed for matchups, by lowering them, and the owner left it out. It is closed.
- Stage 23 tested a Role Score for running backs, by `outputs/stage23_definitions.md`. It passed for RB rushing
  yards, which use `outputs/stage23_models.json` (`props-v5`). It is closed. `props_old_log.csv` logs `props-v1`
  for rushing yards.
- Stage 24 tested a separate bump when a star is out (15+ carries or 8+ targets), by `outputs/stage24_definitions.md`.
  It failed for rushing yards, receiving yards and catches, and isn't used. It is closed. Don't try other cutoffs.
- Stage 25 tested one boost for players stepping in when their team's main back or receiver is out, by
  `outputs/stage25_definitions.md`. It failed for rushing yards, receiving yards and catches, and isn't used, live or in the
  background. It is closed. Don't test replacements again on 2018–2022. Data before 2016 can't show who was on reserve at the
  time, so don't use it to decide who was out.
- **Missing cornerbacks boost (`props-v6`):** WR/TE receiving yards go up 2.4% and catches 2.5% when the opponent is missing two or more starting
  cornerbacks, by `outputs/corner_boost_rules.md`, locked in `outputs/corner_boost.json`. This was the owner's decision on December 28, 2026.
  **It hasn't passed our usual test,** and the idea came from an outside check covering these same seasons. Always describe it that way. It
  isn't a precedent, and no other setting is tried. The unboosted number is logged in `predictions/props_unboosted_log.csv`. Quick picks need
  both numbers to clear the minimum gap. After 50 graded player games, show the owner both average misses, and recommend switching back
  (`in_use` to false) for a stat where the unboosted one is lower.
- **Top receiver out (`props-v7`):** when a team's top WR/TE (7+ targets a game, played in one of its last 2 games) is Out, Doubtful or on reserve,
  its other WR/TEs go up (main group: yards 3.9%, catches 3.0%; expanded role: 10.2% and 7.9%) and its QB's passing yards go down 2.1%, by
  `outputs/top_receiver_rules.md`, locked in `outputs/top_receiver.json`. This was the owner's decision on December 28, 2026. **It hasn't passed our
  usual test,** stages 24 and 25 failed on related ideas, and these seasons have been studied before. Always describe it that way. It isn't a
  precedent, and no other setting is tried. If the cornerbacks boost also applies, multiply the two. `predictions/props_unadjusted_log.csv` logs
  the number with neither. Quick picks need every number to clear the minimum gap. Review it after 50 graded player games, like the boost.
- **"Not enough history":** from games on December 31, 2026 on, expanded role WRs and TEs with fewer than 8 targets in their last 8 games (fewer
  targets than games if they have played fewer than 8) show that instead of a number, by `outputs/not_enough_history_rules.md`. The cutoff was picked
  after a first test was thrown out: always call it a display choice, not a proven line. The choice is saved before kickoff in
  `predictions/props_hidden_log.csv`, and the last one before kickoff counts. The number is still logged, never counts on the Track record page, and is
  graded only by `scripts/check_hidden_props.py`. Don't change the cutoff before the season ends. Then check whether 8 was right.
- The "Left last game injured" tag marks a receiver or running back whose last game is left out of his Role Score. It is
  information only.
- From December 28, 2026, rushing and receiving yards show a "Stepping in for a main starter" warning on expanded role
  players whose team's main back or receiver is out (most carries or targets a game). It says how often such players beat our
  number on 2018–2022: 62% for rushing yards and 56% for receiving yards. They stay out of Quick picks. It never changes a projection.
- The "Rising young receiver" tag marks a WR or TE in his first two seasons whose last-3 targets are 1.5
  or more above his last-8 average. It is information only, and never changes a projection or a ranking.
- Stage 19 added RB receptions, RB receiving yards and QB rushing yards, by
  `outputs/stage19_definitions.md`. All three passed on 2018–2022 and are frozen in `outputs/stage19_models.json`
  (`props-new-v1`). The QB test ran twice because of a bug, and the report shows both runs. They run slightly high:
  players beat them about 46% of the time, and pages say so.
- They have their own files: `predictions/props_new_log.csv`, `props_new_details.json` and
  `prop_new_results.json`. They never change the first four stats. A QB shown as "QB unconfirmed" gets no
  rushing projection.
- They are graded for games from December 26, 2026 on, Eastern time. That date was set before that night's
  8:00 PM kickoff. Bengals at Colts, earlier that day, never counts, because its projections were never logged.
  They are graded by the same rules, and count in the
  Player props box, which says when they joined. Their gaps are Medium from 0.3 to 0.6 for RB receptions,
  3 to 6 for RB receiving yards and 2 to 4 for QB rushing yards. Both ends are included.
- They stay out of Quick picks until they have 100 graded results. Adding them then needs approval.
- Quick picks, the first page, ranks numbers we already log. Its rules are fixed in
  `outputs/quick_picks_rules.md`, set before the first list and never changed because of results.
  It always says that bigger gaps haven't been right more often in our testing, and its
  differences leave out gaps the site calls Toss-up or Small.
- The public quick picks log never holds a prop's line, price, gap, score or rank. Its rows are
  sorted by game and then player name, so their order doesn't show the ranking.
- The Track record page grades only today's quick picks: the last list saved before each game,
  against the line on that list.
- Don't score 2023–2026 again until the final model is chosen, after the model
  comparison stage (stage 5).

## Roadmap
1. Elo ratings: home win probability for every game
2. EPA team efficiency
3. QB and rest features. Weather is left out: the data has recorded conditions,
   which aren't known before kickoff, and many readings are missing. Real pregame
   forecasts may be used for the stage 9 signals, stage 10 and stage 12, but not in the
   win model.
4. Player availability and position matchups. Use past player stats, past snap
   counts and pregame injury reports to build a small number of position-group
   scores per team, then test whether they improve on the team-level model using
   seasons before 2023. Never use a game's own snap counts or stats to predict
   that game.
5. Logistic regression vs. XGBoost, tested season by season
6. Comparison with betting lines
7. Streamlit dashboard, with predictions logged before kickoff
8. Predicted margin, total and score, compared with the betting lines
9. Tracked signals: four ideas about where the betting market might be off
10. Player props: projections compared with lines saved before kickoff
11. Player-value injuries, as a challenger to the chosen model (failed and closed)
12. A total that accounts for forecast wind, forecast rain and QB changes
14. Better player volume: less pulling to average, recent trends and quality of chances (there is no 13)
16. Player experience, for receivers in their first two seasons
17. Role Score: a receiver's expected targets from his recent snaps, targets and yards
18. Missing players in the total (failed its rule, used by the owner's decision)
19. Three more player props: RB receptions, RB receiving yards and QB rushing yards
20. Backup running backs and easier matchups (nothing used)
23. Role Score for running backs, for rushing yards (21 and 22 stopped before any test)
24. A bigger bump when a star is out (failed)
25. A boost for replacements when the main player is out (failed)
