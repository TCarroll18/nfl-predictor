# Stage 25 data check: 2013–2017 can't be tested without leaks

Done on December 28, 2026, after the rules in [stage25_definitions.md](stage25_definitions.md) were committed (8804f6c).
**The check failed, so the test stopped. Nothing was scored.** 2023–2026 wasn't loaded.

| Needed for 2013–2017 | Result |
|---|---|
| Injury reports | Fine. All have times, and only one was changed after kickoff |
| Depth charts | Mostly there. 2014 has 534 team weeks, against about 600 in other seasons. They have no dates |
| Wind forecasts | Fine, about 195 games a season |
| Snap counts | Start in 2013. There are none for 2012, so there is no complete season to learn 2013 from |
| **Reserve lists** | **Leak.** In 2013–2015, 63% to 71% of the backs, receivers and tight ends listed on reserve played that same week (1,375 of 1,996), so the lists were filled in later. In 2016 it was 10 of 1,351, and in 2017 and 2018 none |
| **Our own spread and total** | **Missing.** They start in 2017, so a model that uses them can't predict any season before 2018 |
| **Role Scores** | **Leak.** They learned from the results of 2013–2017 |

The reserve lists matter most. They decide who counts as out, which is what this idea is about.

2018–2022 has none of these problems, but it is where the pattern was found.
