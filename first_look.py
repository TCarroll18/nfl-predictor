"""First look at NFL game data: how often does the home team win?"""

import nflreadpy as nfl

# range() stops before its end value, so this covers 2015 through 2026.
SEASONS = list(range(2015, 2027))

# nflreadpy returns a Polars table, so convert it to pandas.
games = nfl.load_schedules(SEASONS).to_pandas()

# Keep games that have been played, and drop neutral-site games
# (such as Super Bowls), where neither team is really at home.
games = games.dropna(subset=["home_score", "away_score"])
games = games[games["location"] == "Home"].copy()

# A tie is not a home win, because the scores are equal.
games["home_win"] = games["home_score"] > games["away_score"]

print(f"Number of games: {len(games)}")
print(f"Overall home win rate: {games['home_win'].mean():.1%}")

print("\nHome win rate by season:")
by_season = games.groupby("season")["home_win"].agg(games="count", home_win_rate="mean")
print(by_season.to_string(formatters={"home_win_rate": "{:.1%}".format}))

print("\n5 most recent games:")
columns = ["gameday", "away_team", "away_score", "home_team", "home_score", "home_win"]
recent = games.sort_values(["gameday", "gametime"], ascending=False).head(5)
print(recent[columns].to_string(index=False))
