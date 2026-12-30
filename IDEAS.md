# Ideas

Things to try later. Any new model must be chosen on seasons before 2023, and the
2023–2026 results may not be used to choose it.

- **Faster update speed for the total model.** The fastest speed tried for team
  averages (0.15) did best on 2018–2022, so a faster one, such as 0.20 or 0.30, might
  do better. The frozen model stays as it is. A new version would need new games to
  test it, because 2023–2026 has been used.
- **A spread built from player projections.** Test a spread built from player projections,
  without our spread or prop lines as inputs.
- **Receivers who left their last game injured.** Stage 17 leaves that game out of their Role Score. On
  2018–2022 these players came in below our numbers (they beat us 39% of the time in yards and 41% in
  catches, over 104 games), so the rule may push them too high. It stays as committed, because changing
  it now would be tuning on the results. A new rule would need its own definition, written down first.
- **A bigger bump when a star is out.** *Tested as stage 24, all three failed* ([results](outputs/stage24_report.md)). For
  rushing yards it came close: with a back averaging 15 or more carries out, the main backup beat our number 60.7% of
  the time on 2018–2022, but the gain's range included zero. Don't try other cutoffs on those seasons. After the season,
  look at the same group using only games graded live. On December 28, 2026 the owner chose a small adjustment for a top
  receiver who has just gone out ([rules](outputs/top_receiver_rules.md)). It hasn't passed our usual test.
- **Missing cornerbacks and receivers' projections.** *Checked, no gain found.* The idea was to raise opposing
  receivers when starting cornerbacks are out. The owner checked it outside this project on December 27, 2026. It
  wasn't tested here, so there is no report or code for it. On December 28, 2026 the owner chose a small boost for games with two or
  more starting cornerbacks out ([rules](outputs/corner_boost_rules.md)). It hasn't passed our usual test.
- **The spread for yards and catches per throw (for Tuesday, December 29, untested).** Receiver projections use our
  predicted total for this part, but not our spread, so a team's expected points only partly reach it. Checked on
  2018–2022 with the existing season-by-season projections, nothing fitted or changed:
  - It isn't a bug. The per-throw part takes off 0.04 yards for each extra point in our total, and that weight was
    below zero in all five seasons. A likely reason: the team's own yards per throw is a separate input that already
    rises with scoring, so the total trims the overlap.
  - Projections fit well for teams we expect to score 19 to 26, or more than 26. **Weak spot:** under 19, receivers beat
    our yards 47.5% of the time (95% range 44.2% to 50.8%), and under half the time in every season.
  - A hint for the spread: favorites by 3 to 7 gained 8.51 yards per target against our 8.18, and underdogs by 7 or
    more gained 7.38 against our 7.51. The same seasons would be used to test it, so a pass would be weaker evidence.
    It needs its own definition first, one version, and no betting lines.
- **Do our totals run low for indoor games? (stage 22, stopped before any test)** The live total already adjusts for
  this, so stage 22 stopped, as its instructions said. Compared with an outdoor stadium, the frozen stage 8 model
  adds 3.4 points for a fixed dome and 2.3 for a roof that opens, learned from 2016–2022. That is separate from the
  weather adjustment. A read-only comparison on 2018–2022 followed, with nothing fitted for use, no betting lines and
  no 2023–2026 games. It rebuilt the live total season by season, from earlier seasons only:
  - Totals ran 1.2 points low indoors (95% range −0.1 to +2.6) and 1.0 high outdoors (0.1 to 1.8). Domes were 0.3 low
    (−1.6 to +2.3), and roofs that open 2.1 low (0.2 to 3.9).
  - The models for those seasons added only about 1.9 points for a dome and 0.3 for a roof that opens, because they had
    fewer seasons to learn from. The live amounts are 1.5 and 2.0 points bigger, which would cover most of the gap. That
    isn't proof, because the live amounts were learned partly from these same games.
  - So a correction learned from those older misses could count the same thing twice in the live total.
  - **Decided December 27, 2026:** no indoor correction. The live total already adds about 3.4 points for fixed domes
    and 2.3 for retractable roofs.
  - **To check after the season:** does the live total run high or low at retractable-roof stadiums? Use only games
    graded live. There will be few of them, so show the number of games and the 95% range.
- **Freezing overs, 85°F unders, and Denver, Giants and Buffalo unders.** *Checked, didn't hold up.* The owner checked
  these outside this project on 2006–2022, and they didn't hold up across both periods. They weren't tested here, so
  there is no report or code for them.
- **Holiday games and prop lines (for next season).** Every game gets an early and a late save of its prop lines, but early
  afternoon Thursday games, such as Thanksgiving's, get only one, because there is no Wednesday evening update. Friday to
  Sunday holidays aren't affected. An extra update the evening before would fix it, for 4 credits a game.
- **A second receiver going out after the top one (for after the season).** The top receiver adjustment only looks at a team's
  top receiver, picked from players in its last 4 games, and only if he played in one of the last 2. So one who has missed 2 or 3
  games still counts as the top receiver, and if the second receiver (also 7+ targets a game) then goes out, nothing is
  adjusted. After 4 missed games the second receiver takes over. Found on December 28, 2026, and left as it is by the owner's decision,
  because it follows the [committed rules](outputs/top_receiver_rules.md). Changing it would need its own rules, written down first.
- **"Missing teammates" above 100% in the leaning range (for after the season).** The star ratings' range for rushing yards leans down when
  teammates are missing. That input adds up the missing backs' usual shares of the carries, so it can pass 100% when several leave at once,
  such as over an offseason. It happened in 5 of 3,290 player games on 2018–2022, with a highest value of 133%. In testing it caused the
  biggest move, 31.1 points, for a new back in Washington's first game of 2020. Decide whether to cap it, share it out differently, or leave
  it. It isn't a bug, and the ranges stay locked. A change needs its own rules, written down first, and no live results to choose it.
- **Projections for regular third receivers (untested).** The Player props page shows receivers averaging 4 or more targets over
  their last 8 games, and backups moving into a starting spot because a teammate is out. A regular third receiver under 4 targets
  is in neither group. Example from December 28, 2026: the Lions' Isaac TeSlaa played 65% of snaps the week before but averages about 1.9
  targets, so he isn't shown, while a deep backup would be if Amon-Ra St. Brown were out. Our tests only judged players with 4 or more
  targets, so this needs its own test on 2018–2022, with who counts and the pass rule written down first. Also check how often
  books have lines for these players, without using the lines in the test.
- **A "middle result" step that shrinks with the projection (for after the season).** The last step of a receiving yards projection turns
  an average into a middle result, because a few big games pull averages up. It multiplies by 1.057 and takes a flat 8.3 yards off
  everyone. That is small at 60 yards, but it wipes out small projections: 8 yards becomes 0.3. Test a version whose cut shrinks with the
  projection, for all receivers, not only backups. It needs its own rules, written down first. Until then,
  expanded role receivers with few recent targets show ["Not enough history"](outputs/not_enough_history_rules.md).
