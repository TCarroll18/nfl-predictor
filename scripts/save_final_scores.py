"""Save the final scores of logged games, as a backup for the dashboard.

The dashboard downloads scores itself, and uses this file if it can't. Nothing
is predicted here, and no accuracy is calculated.

Run from the project folder: python -m scripts.save_final_scores
"""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import LOG

FINAL_SCORES = Path("predictions/final_scores.json")


def find_scores(log, schedule):
    """Return {game: [away score, home score]} for logged games that are over."""
    games = schedule[schedule["game_id"].isin(log["game_id"])]
    games = games.dropna(subset=["home_score", "away_score"])
    return {
        game.game_id: [int(game.away_score), int(game.home_score)]
        for game in games.itertuples()
    }


def main():
    update_config(cache_mode="off")
    log = pd.read_csv(LOG)
    seasons = [int(season) for season in sorted(log["season"].unique())]
    scores = find_scores(log, nfl.load_schedules(seasons).to_pandas())
    FINAL_SCORES.write_text(json.dumps(scores, indent=1) + "\n")
    print(f"Saved {len(scores)} final scores to {FINAL_SCORES}.")


if __name__ == "__main__":
    main()
