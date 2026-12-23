"""Compare the saved 2023-2026 test predictions with the betting lines, once.

This is a backtest for the Track record page. It makes no predictions and chooses
nothing. The counting rules are in CLAUDE.md, and the code is the same as for live
games. The results are saved, and never replaced.

Run from the project folder:
    python -m scripts.run_line_backtest check    (checks the data, shows no results)
    python -m scripts.run_line_backtest final    (runs once)
"""

import json
import sys
from pathlib import Path

import pandas as pd

from scripts.run_stage8_test import check_is_on_github
from src.lines import COLUMNS, add_results, average_miss, summarize

PREDICTIONS = Path("outputs/stage8_test_predictions.csv")
STAGE8_RESULTS = Path("outputs/stage8_test_results.json")
RESULTS = Path("outputs/line_backtest.json")
SAVED_NAMES = {"spread": "margin", "total": "total"}  # the spread was saved as "margin"


def list_games(saved, what):
    """Return the saved predictions in the same form as live games."""
    name = SAVED_NAMES[what]
    games = pd.DataFrame(
        {
            "game_id": saved["game_id"],
            "what": what,
            "ours": saved[f"{name}_model"],
            "line": saved[f"{name}_market"],
            "actual": saved[name],
            "final_line": None,  # the data has one line per game, so no movement
        }
    )
    return add_results(games[COLUMNS])


def load_games():
    """Load both sets of games, and check they are the ones stage 8 was tested on."""
    saved = pd.read_csv(PREDICTIONS)
    if saved["game_id"].duplicated().any():
        sys.exit("A game is listed twice.")
    stage8 = json.loads(STAGE8_RESULTS.read_text())
    games = {what: list_games(saved, what) for what in SAVED_NAMES}
    for what, name in SAVED_NAMES.items():
        miss, before = average_miss(games[what]), stage8[name]["average_miss"]
        same = (
            miss["games"] == stage8[name]["games"]
            and abs(miss["ours"] - before["model"]) < 1e-6
            and abs(miss["market"] - before["market"]) < 1e-6
        )
        if not same:
            sys.exit(f"The {what} predictions don't match the stage 8 test.")
    return games, stage8["last_game_date"]


def check():
    games, last_date = load_games()
    print(f"{len(games['spread']):,} games, through {last_date}.")
    print("Same games and average misses as the stage 8 test.")
    print("Nothing was compared with the line.")


def final():
    if RESULTS.exists():
        sys.exit("The backtest has already run, and it only runs once.")
    commit = check_is_on_github()
    games, last_date = load_games()
    report = {"last_game_date": last_date, "code_commit": commit}
    report |= {what: summarize(games[what]) for what in games}
    RESULTS.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


def main():
    steps = {"check": check, "final": final}
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit("Choose one: check or final.")
    steps[sys.argv[1]]()


if __name__ == "__main__":
    main()
