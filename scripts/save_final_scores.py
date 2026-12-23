"""Save the final scores and lines of logged games, as a backup for the dashboard.

The dashboard downloads them itself, and uses this file if it can't. Nothing
is predicted here, and no accuracy is calculated.

Run from the project folder: python -m scripts.save_final_scores
"""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import LOG
from src.lines import find_finished

FINAL_SCORES = Path("predictions/final_scores.json")


def main():
    update_config(cache_mode="off")
    log = pd.read_csv(LOG)
    seasons = [int(season) for season in sorted(log["season"].unique())]
    schedule = nfl.load_schedules(seasons).to_pandas()
    finished = find_finished(schedule[schedule["game_id"].isin(log["game_id"])])
    FINAL_SCORES.write_text(json.dumps(finished, indent=1) + "\n")
    print(f"Saved the final scores and lines of {len(finished)} games to {FINAL_SCORES}.")


if __name__ == "__main__":
    main()
