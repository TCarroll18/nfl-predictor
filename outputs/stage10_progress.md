# Stage 10 progress

For picking this up in a new conversation. The rules are in [CLAUDE.md](../CLAUDE.md).

**Stop and ask only if:** the free plan is missing a market, anything costs money, there is
a leak, a fix would change a rule or an existing model, or a test on 2023–2026 is next.

**Working rules:** one branch and pull request per phase. Merge only when all tests and a
GitHub dry run of the branch pass. Dry run `main` after merging, and revert the merge if it
fails. Print counts only: never a key, line or price.

## Phases

| Phase | Status |
|---|---|
| A. Save prop lines | In progress |
| B. Projections | Not started |
| C. Matchups | Not started |
| D. Chance of going over | Not started |
| E. Player-based game total | Not started |
| App: Player props page | Not started |

## Decisions

- **Source:** The Odds API, free plan. 4 credits a game. The code stops at 450 a month.
- **Where lines are:** `prop_lines.csv` in the private repo `nfl-props-data`.
- **When:** kickoffs from 12:30 to 2:00 PM ET are saved once, on the day, from 11 AM ET.
  Others are saved from noon ET, within 18 hours of kickoff, and not again within 2 hours.
- **Baseline:** the average and the median of the player's last 8 games.

## Waiting on the owner (not blocking)

- A read-only token for `nfl-props-data` in Streamlit's secrets, as `PROPS_READ_TOKEN`, so
  the website can show lines.
