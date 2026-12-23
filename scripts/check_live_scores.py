"""Check that the live totals match the stage 8 test on past games.

It pretends several past weeks haven't been played and runs the live code. It
compares predictions with predictions, so nothing is scored.
Run from the project folder: python -m scripts.check_live_scores
"""

import nflreadpy as nfl
import pandas as pd

from scripts.check_live_inputs import WEEKS
from scripts.predict_live import load_schedule
from scripts.run_stage5_test import LAST_SEASON
from scripts.run_stage8_test import PREDICTIONS
from src.inputs import load_plays
from src.live import split_games
from src.live_scores import load_frozen, predict_live_totals


def main():
    saved = pd.read_csv(PREDICTIONS).set_index("game_id")["total_model"]
    frozen = load_frozen()
    games, _ = load_schedule()
    schedule = nfl.load_schedules(True).to_pandas()
    stadiums = dict(zip(schedule["game_id"], schedule["stadium_id"]))
    plays = load_plays(range(2014, LAST_SEASON + 1))
    games = games[games["home_score"].notna()].reset_index(drop=True)

    worst = 0
    for season, week in WEEKS:
        is_week = (games["season"] == season) & (games["week"] == week)
        just_before = games[is_week]["kickoff_utc"].min() - pd.Timedelta(minutes=1)
        finished, upcoming = split_games(games, just_before)
        totals = pd.Series(predict_live_totals(finished, upcoming, stadiums, plays, frozen))
        # Later days that week had seen earlier results in the test, so only the
        # first day's games must match exactly.
        first_day = upcoming["kickoff"].dt.normalize() == upcoming["kickoff"].min().normalize()
        gaps = (totals - saved[totals.index]).abs()
        first = gaps[list(upcoming[first_day]["game_id"])].max()
        worst = max(worst, first)
        print(f"{season} week {week}: first day {first:.1e}, whole week {gaps.max():.3f} points")
    if worst > 1e-6:
        raise SystemExit("The live totals don't match the test.")
    print("The live totals match the stage 8 test.")


if __name__ == "__main__":
    main()
