"""Check that the live code matches the stage 5 code on past games.

For several past weeks, it pretends the week hasn't been played yet and runs the
live code. It then compares the inputs and predictions with the ones stage 5
saved. It compares predictions with predictions, so nothing is scored.

Run from the project folder: python -m scripts.check_live_inputs
"""

import pandas as pd

from scripts.predict_live import load_schedule
from scripts.run_stage5_test import CHALLENGER, CHOSEN, DEFAULT, LAST_SEASON, OUTPUTS
from src.inputs import ALL_INPUTS, fix_starters, load_plays
from src.live import keep_finished_games, load_settings, predict, split_games
from src.players import FIRST_PLAYER_SEASON, load_snaps, load_statuses
from src.qb import FIRST_HISTORY_SEASON

# (season, week): season openers, midseason, the end of the season and playoffs.
WEEKS = [(2023, 1), (2023, 19), (2024, 1), (2024, 12), (2025, 1), (2025, 17), (2026, 8), (2026, 15)]

# Each live column, and the stage 5 column it must match.
COLUMNS = {name: name for name in ALL_INPUTS} | {
    "chosen_home_prob": CHOSEN,
    "default_home_prob": DEFAULT,
    "challenger_home_prob": CHALLENGER,
}


def main():
    saved = pd.read_csv(OUTPUTS / "stage5_test_predictions.csv").set_index("game_id")
    settings = load_settings()
    schedule, _ = load_schedule()
    plays = load_plays(range(FIRST_HISTORY_SEASON, LAST_SEASON + 1))
    snaps = load_snaps(range(2015, LAST_SEASON + 1))

    # Pretend the real starters were confirmed before each game.
    played = schedule.dropna(subset=["home_score", "away_score"])
    played = played[
        (played["season"] < 2023) | played["game_id"].isin(saved.index)
    ].reset_index(drop=True)
    games = fix_starters(played, plays)
    statuses = load_statuses(range(FIRST_PLAYER_SEASON, LAST_SEASON + 1), games)

    worst = 0
    for season, week in WEEKS:
        is_week = (games["season"] == season) & (games["week"] == week)
        just_before = games[is_week]["kickoff_utc"].min() - pd.Timedelta(minutes=1)
        started, upcoming = split_games(games, just_before)
        finished = keep_finished_games(started, upcoming, plays, snaps)
        live = predict(finished, upcoming, plays, snaps, statuses, settings)
        live = live.set_index("game_id")
        expected = saved.loc[live.index]
        gaps = {
            name: (live[name] - expected[column]).abs().max()
            for name, column in COLUMNS.items()
        }
        biggest = max(gaps, key=gaps.get)
        worst = max(worst, gaps[biggest])
        print(f"{season} week {week}: {len(live)} games, biggest gap {gaps[biggest]:.1e}")
    if not worst < 1e-6:
        raise SystemExit("The live code does NOT match stage 5.")
    print("The live inputs and predictions match stage 5.")


if __name__ == "__main__":
    main()
