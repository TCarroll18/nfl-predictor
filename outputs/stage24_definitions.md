# Stage 24: a separate bump when a star is out

Committed on December 27, 2026, before any stage 24 code was run. The question came from Bijan Robinson and Drake London
being out today. Nothing from this season, and no betting line, is used in the test or chooses a setting.

**Now:** the model works out each player's part of his missing teammates' work, and passes on one learned fraction of it,
whoever is missing.

**The change:** one more input in the share step. It is the same part, but counting only missing **stars**:

- **Running back:** averaged 15 or more carries over his last 8 games.
- **Any RB, WR or TE:** averaged 8 or more targets over his last 8 games.

The average is over games he played, up to his last one for this team. A star is missing by the rule the model already
uses: he played for the team in its last 4 games and is Out, Doubtful, on reserve or off its roster before kickoff.
The input is zero when no star is out. The model learns from earlier seasons how much more, or less, of a star's work
is passed on. The 15 and 8 were set before any result and aren't tuned. Everything else stays the same.

## Three tests, each on its own

| Stat | Star | Compared with |
|---|---|---|
| RB rushing yards | 15+ carries | `props-v5` |
| WR/TE receiving yards | 8+ targets | `props-v4` |
| WR/TE receptions | 8+ targets | `props-v4` |

Only 2018–2022 is scored, each season predicted from earlier ones, with the settings already chosen. A stat passes only if
all of these are true:

1. For the players we project (main group and expanded role) with a star out, the average miss is lower.
2. It is lower in at least 4 of 5 seasons.
3. The 95% range for that gain excludes zero, drawing whole games (seed 0). The low end is also above zero in 20 other
   random draws (seeds 1 to 20).
4. For everyone we project in that stat, the average miss is no higher.
5. Projected work goes up on average for the players in part 1. A pass by lowering them would be the opposite of the idea.

One version, with no retuning. A stat that fails keeps its current version. The owner sees every result before anything
goes live.

Also reported: work projected and real, and how often players beat our number, for everyone with a star out and for the
teammate with the biggest part of his work.

## Read the result with care

- Stages 20 and 23 already studied backup running backs on these seasons, so a pass is weaker evidence than usual.
- Few games have a star out, so a real effect could fail.
- With three tests, one could pass by luck.
- Before anything is scored, a test scrambles a week's results and every later one, and checks that the new inputs don't change.
