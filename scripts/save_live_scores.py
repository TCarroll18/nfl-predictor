"""Log the scores for the latest win predictions, if predict_live couldn't.

predict_live already does this. This is the backup. It reads the win log but
never changes it, skips games that have kicked off, and pushes to GitHub.

Run from the project folder: python -m scripts.save_live_scores
"""

import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import LOG, check_code_is_committed, load_schedule, save_scores
from src.inputs import load_plays
from src.live_scores import FIRST_AVERAGE_SEASON


def main():
    check_code_is_committed()
    log = pd.read_csv(LOG)
    log = log[log["logged_at_utc"] == log["logged_at_utc"].max()]
    season, week = int(log["season"].iloc[0]), int(log["week"].iloc[0])

    print("Downloading fresh data...")
    update_config(cache_mode="off")
    games, _ = load_schedule()
    plays = load_plays(range(FIRST_AVERAGE_SEASON, season + 1))
    # Use only what had been played when the win predictions were logged.
    started = games[games["kickoff_utc"] <= pd.Timestamp(log["logged_at_utc"].iloc[0])]
    finished = started[
        started["home_score"].notna() & started["game_id"].isin(plays["game_id"])
    ]
    upcoming = games[games["game_id"].isin(log["game_id"])]
    save_scores(week, log, finished, upcoming, plays)


if __name__ == "__main__":
    main()
