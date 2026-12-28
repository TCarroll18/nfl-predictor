# Stage 25: a boost for replacements when the main player is out

Committed on December 28, 2026, before any stage 25 code was run.

**Where the idea came from.** On December 28, a read-only check of 2018–2022 found that players stepping in for a team's
main receiver or main back were projected too low, by about 5 yards on average. When only role players were out, the
receivers' gap was about 1 yard. So the pattern was found on five of the seasons tested here. A simplified check of 2012–2017, done
outside this project, also found these players projected too low, but with only a small, unproven accuracy gain.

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

## The test

RB rushing yards (against `props-v5`), WR/TE receiving yards and WR/TE catches (against `props-v4`), each on its own. The seasons are
2013 to 2022, each predicted from earlier ones only. A stat passes only if all of these are true:

1. For the players who get the boost, the average miss is lower.
2. It is lower in at least 7 of 10 seasons.
3. The 98% range for that gain excludes zero, drawing whole games (10,000 draws, seed 0).
4. It is also lower in 2013–2017 on its own.
5. For everyone we project in that stat, the average miss is no higher.

One version, with no retuning. 2023–2026 isn't scored, and no betting lines or prop credits are used.

## First: can 2013–2017 be tested without leaks?

Before anything is scored, each part of the current versions is checked for each season from 2013 to 2017:

- **The data exists:** player stats, snaps, injury reports, weekly rosters, depth charts and wind forecasts, for that season and
  for at least one earlier season to learn from.
- **Our own spread and total exist,** made from earlier seasons only.
- **Nothing in the model learned from that season or a later one,** including the Role Scores.
- **The settings used** weren't chosen on that season or a later one.

If any of these fails, the test stops there and nothing is scored. The owner decides what to do next.

## If a stat passes

It is logged in the background on live games first. Nothing shown on the site is replaced. The report repeats where the
pattern was found.
