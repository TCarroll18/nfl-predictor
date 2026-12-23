"""The stage 8 test: score the frozen margin and total once on 2023-2026.

Run from the project folder, in this order:
    python -m scripts.run_stage8_test check   (checks games and inputs, scores nothing)
    python -m scripts.run_stage8_test final   (the real test, which runs once)

Neither model may be changed afterward, whatever the result.
"""

import json
import sys

import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.compare_stage8 import (
    ALL_EARLIER,
    FIRST_AVERAGE_SEASON,
    FROZEN,
    LIKELY,
    MARKET,
    METHODS,
    MODEL,
    RECENT,
    build_tables,
    miss,
    show,
    summarize,
)
from scripts.predict_live import git
from scripts.run_stage5_test import (
    CHOSEN,
    FIRST_TEST_SEASON,
    GAMES_PLAYED,
    LAST_DATE,
    LAST_SEASON,
    frozen_models,
)
from src.evaluate import bootstrap_range, win_rate_range
from src.scores import make_score, predict_margin, predict_total

RESULTS = OUTPUTS / "stage8_test_results.json"
PREDICTIONS = OUTPUTS / "stage8_test_predictions.csv"

NOTES = [
    "All games count, including ties and neutral sites.",
    "Starters are the first QB to drop back, as in the stage 5 test.",
    "The chosen model's win chances were already tested on these seasons in stage "
    "5, so the margin isn't a completely untouched test. The total is.",
    "2026 is a partial season, through December 21.",
]


def predict(tables, history, frozen):
    """Predict every test game with the frozen models, beside the benchmarks."""
    table = tables[frozen["total"]["update_weight"]]
    test = table[table["season"] >= FIRST_TEST_SEASON]
    win_chance = frozen_models()[CHOSEN](test)

    def earlier_average(column):
        """Average of all seasons from 2015 to the one before each game's."""
        averages = {
            season: history[
                history["season"].between(FIRST_AVERAGE_SEASON, season - 1)
            ][column].mean()
            for season in test["season"].unique()
        }
        return test["season"].map(averages)

    return test.assign(
        win_chance=win_chance,
        margin_model=predict_margin(win_chance, frozen["margin"]["points_per_log_odds"]),
        margin_all_earlier=earlier_average("margin"),
        margin_recent_267=test["recent_margin"],
        margin_market=test["spread_line"],
        total_model=predict_total(test, frozen["total"]),
        total_all_earlier=earlier_average("total"),
        total_recent_267=test["recent_total"],
        total_market=test["total_line"],
    )


def check_games(predicted):
    """Stop unless these are stage 5's games and win chances, with nothing missing.

    It compares predictions with predictions, and looks at no results.
    """
    saved = pd.read_csv(OUTPUTS / "stage5_test_predictions.csv").set_index("game_id")
    if len(predicted) != GAMES_PLAYED or set(predicted["game_id"]) != set(saved.index):
        raise ValueError("These aren't the same games as in the stage 5 test.")
    gap = (predicted.set_index("game_id")["win_chance"] - saved[CHOSEN]).abs().max()
    if not gap < 1e-6:
        raise ValueError(f"Win chances differ from the stage 5 test by up to {gap}.")
    columns = [f"{what}_{name}" for what in ["margin", "total"] for name in METHODS]
    missing = predicted[columns].isna().sum()
    if missing.any():
        raise ValueError(f"Missing values:\n{missing[missing > 0]}")
    for game in predicted.itertuples():
        home_is_pick = game.win_chance >= 0.5
        away, home = make_score(home_is_pick, game.margin_model, game.total_model)
        if away == home or (home > away) != home_is_pick:
            raise ValueError(f"The score contradicts the pick in {game.game_id}.")


def season_ranges(predicted, what):
    """The model's gain over each benchmark in every season, with 95% ranges."""
    ranges = {}
    for season, games in predicted.groupby("season"):
        own = miss(games[f"{what}_{MODEL}"], games[what])
        ranges[str(season)] = {}
        for name in [ALL_EARLIER, RECENT, MARKET]:
            gain = miss(games[f"{what}_{name}"], games[what]) - own
            low, high = bootstrap_range(gain)
            ranges[str(season)][name] = {"gain": float(gain.mean()), "low": low, "high": high}
    return ranges


def check_likely_range(predicted, what, size):
    """How often the result landed inside the frozen 8-in-10 range."""
    inside = miss(predicted[f"{what}_{MODEL}"], predicted[what]) <= size
    low, high = win_rate_range(inside)
    return {
        "points_either_way": size,
        "expected": LIKELY,
        "share_inside": float(inside.mean()),
        "low": low,
        "high": high,
        "by_season": {
            str(s): float(x) for s, x in inside.groupby(predicted["season"]).mean().items()
        },
    }


def build_report(predicted, frozen):
    report = {}
    for what in ["margin", "total"]:
        report[what] = {
            **summarize(predicted, what),
            "gain_by_season": season_ranges(predicted, what),
            "likely_range": check_likely_range(
                predicted, what, frozen[what]["likely_range"]
            ),
        }
    gains = report["total"]["model_gain_over"]
    # Decided before the test: this is what the How it works page must report.
    report["total_beat_both_simple_averages"] = bool(
        gains[ALL_EARLIER]["gain"] > 0 and gains[RECENT]["gain"] > 0
    )
    return report


def show_report(report):
    for what in ["margin", "total"]:
        show(what, report[what])
        print("By season, the model's gain (95% range):")
        for season, gains in report[what]["gain_by_season"].items():
            text = ", ".join(
                f"{name} {g['gain']:+.2f} ({g['low']:+.2f} to {g['high']:+.2f})"
                for name, g in gains.items()
            )
            print(f"  {season}: {text}")
        print("8-in-10 range:", json.dumps(report[what]["likely_range"]))
    print("\nTotal beat both simple averages:", report["total_beat_both_simple_averages"])


def load_test():
    frozen = json.loads(FROZEN.read_text())
    history, tables = build_tables(LAST_SEASON, LAST_DATE)
    predicted = predict(tables, history, frozen)
    check_games(predicted)
    return predicted, frozen


def check():
    predicted, _ = load_test()
    print(f"Games by season: {predicted.groupby('season').size().to_dict()}")
    print(f"Last game: {predicted['kickoff'].max().date()}")
    print("Same games and win chances as the stage 5 test, and nothing is missing.")
    print("No predicted score ties or contradicts a pick. Nothing was scored.")


def check_is_on_github():
    """The frozen models and this script must be public before the results."""
    if git("status", "--porcelain").strip():
        sys.exit("Commit everything first.")
    commit = git("rev-parse", "HEAD").strip()
    branch = git("branch", "--show-current").strip()
    if not git("ls-remote", "origin", f"refs/heads/{branch}").startswith(commit):
        sys.exit("Push this commit to GitHub first.")
    return commit


def final():
    if RESULTS.exists():
        sys.exit("The stage 8 test has already been run. It only runs once.")
    commit = check_is_on_github()
    predicted, frozen = load_test()
    report = {
        "last_game_date": LAST_DATE,
        "code_commit": commit,
        "notes": NOTES,
        **build_report(predicted, frozen),
    }
    RESULTS.write_text(json.dumps(report, indent=2) + "\n")  # save before showing
    columns = ["game_id", "season", "week", "away_team", "home_team", "win_chance",
               "margin", "total"]  # fmt: skip
    columns += [f"{what}_{name}" for what in ["margin", "total"] for name in METHODS]
    predicted[columns].to_csv(PREDICTIONS, index=False)
    show_report(report)


def main():
    modes = {"check": check, "final": final}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit("Choose one: check or final.")
    modes[sys.argv[1]]()


if __name__ == "__main__":
    main()
