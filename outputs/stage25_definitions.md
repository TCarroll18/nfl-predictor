# Stage 25: a boost for replacements when the main player is out

Committed on December 28, 2026, before any stage 25 code was run.

**Where the idea came from.** On December 28, a read-only check of 2018–2022 found that players stepping in for a team's
main receiver or main back were projected too low, by about 5 yards on average. When only role players were out, the
receivers' gap was about 1 yard. So the pattern was found on five of the seasons tested here.

## Who gets it

- **He moves into a starting spot** because a teammate ahead of him is out, by the rule the model already uses for
  "expanded role" (`moving_up`), whatever his usual work.
- **His team's main player is out.** For rushing yards, that is the running back with the most carries a game. For
  receiving yards and catches, it is the wide receiver or tight end with the most targets a game. Averages are over his last 8 games
  played, up to his last one for this team. He is main if his average is higher than that of every
  available teammate at those positions. There is no fixed cutoff.
- **Out** is what the model already uses: he played for the team in its last 4 games, and is Out, Doubtful, on reserve or off its
  roster before kickoff.

## The change

One more input in the share step: 1 for these players, and 0 for everyone else. The model learns one boost to the
share of the work from earlier seasons. Yards per carry, yards per target and catch rate stay the same. So do all other
inputs and settings.

## The test (option A)

The first version of these rules asked for 2013–2022. That test never ran, because 2013–2017 can't be tested without leaks
([stage25_data_check.md](stage25_data_check.md)). The rules below replaced it on December 28, 2026, before any test code was written.

RB rushing yards (against `props-v5`), WR/TE receiving yards and WR/TE catches (against `props-v4`), each on its own. The seasons are
2018 to 2022, each predicted from earlier ones only. A stat passes only if all of these are true:

1. For the players who get the boost, among those we project (main group and expanded role), the average miss is lower.
2. It is lower in 5 of 5 seasons.
3. The 98% range for that gain excludes zero, drawing whole games (10,000 draws, seed 0).
4. For everyone we project in that stat, the average miss is no higher.

It runs once, in one version, with no retuning. 2023–2026 isn't scored, and no betting lines or prop credits are used. Before
anything is scored, a test scrambles a week's results and every later one, and checks that the new input doesn't change.

**The pattern was found on these same seasons, so even a pass is weak evidence.** Live games would be the real test.

## If a stat passes

It is logged in the background on live games first. Nothing shown on the site is replaced. The report repeats where the
pattern was found.

## If a stat fails

It is written up and not used. Replacements aren't tested again on 2018–2022.
