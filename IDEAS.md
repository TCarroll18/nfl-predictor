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
- **A Role Score for running backs.** The same idea as stage 17, for rushing yards: predict carries from his
  share of carries and snaps in his last game, last 3 and last 8. Learn it on 2013–2017 and test it once
  on 2018–2022.
- **Missing cornerbacks and receivers' projections.** *Checked, no gain found.* The idea was to raise opposing
  receivers when starting cornerbacks are out. The owner checked it outside this project on December 27, 2026. It
  wasn't tested here, so there is no report or code for it.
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
  weather adjustment. Still untested: whether those amounts are enough. That would compare our predicted and actual
  totals for indoor and outdoor games on 2018–2022, with no betting lines, and 2023–2026 isn't scored.
- **Freezing overs, 85°F unders, and Denver, Giants and Buffalo unders.** *Checked, didn't hold up.* The owner checked
  these outside this project on 2006–2022, and they didn't hold up across both periods. They weren't tested here, so
  there is no report or code for them.
