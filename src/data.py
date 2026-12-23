"""Load NFL games and clean them up for modeling."""

import nflreadpy as nfl
import pandas as pd

# range() stops before its end value, so this covers 2015 through 2026.
SEASONS = list(range(2015, 2027))

# Teams that moved. Using one code per franchise lets its rating carry over.
MOVED_TEAMS = {"OAK": "LV", "SD": "LAC", "STL": "LA"}

COLUMNS = [
    "game_id",
    "season",
    "game_type",
    "week",
    "kickoff",
    "away_team",
    "away_score",
    "home_team",
    "home_score",
    "neutral_site",
    # The quarterbacks who started. They are only certain near kickoff.
    "away_qb_id",
    "home_qb_id",
    "away_qb_name",
    "home_qb_name",
    # Days since each team's last game.
    "away_rest",
    "home_rest",
    # Moneylines are only for the betting benchmark, never a model input.
    "away_moneyline",
    "home_moneyline",
]


def clean_games(schedule, keep_unplayed=False):
    """Return played games in kickoff order, with one row per game.

    Live predictions also need the games that haven't been played yet.
    """
    games = schedule.copy()
    if not keep_unplayed:
        games = games.dropna(subset=["home_score", "away_score"])

    games["home_team"] = games["home_team"].replace(MOVED_TEAMS)
    games["away_team"] = games["away_team"].replace(MOVED_TEAMS)
    games["neutral_site"] = games["location"] != "Home"

    # Order matters: Elo must see games in the order they were played.
    # game_id settles the order of games that kick off at the same time.
    games["kickoff"] = pd.to_datetime(
        games["gameday"].astype(str) + " " + games["gametime"]
    )
    games = games.sort_values(["kickoff", "game_id"]).reset_index(drop=True)

    return games[COLUMNS]


def load_games(seasons=SEASONS):
    """Download the schedules and return the cleaned games."""
    schedule = nfl.load_schedules(seasons).to_pandas()
    return clean_games(schedule)
