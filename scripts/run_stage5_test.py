"""The final test: score the frozen models once on 2023-2026.

Run from the project folder, in this order:
    python -m scripts.run_stage5_test rehearse   (practice on 2022, saves nothing)
    python -m scripts.run_stage5_test check      (check 2023-2026, scores nothing)
    python -m scripts.run_stage5_test final      (the real test, which runs once)

No model may be changed afterward, whatever the result.
"""

import json
import sys

import numpy as np
import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.predict_live import check_code_is_committed, git
from src.candidates import fit_challenger, fit_default, fit_logistic, to_probability
from src.data import load_games
from src.evaluate import (
    betting_baseline,
    bootstrap_range,
    calibration_table,
    games_to_score,
    home_team_baseline,
    home_wins,
    log_loss_per_game,
    score,
)
from src.inputs import ALL_INPUTS, FIRST_RATING_SEASON, build_inputs

FIRST_TEST_SEASON = 2023
LAST_SEASON = 2026
LAST_DATE = "2026-12-21"  # the same last game as in stages 1 and 2
GAMES_PLAYED, GAMES_SCORED = 1079, 1046
RESULTS = OUTPUTS / "stage5_test_results.json"

CHOSEN = "Chosen: logistic, all inputs"
DEFAULT = "Default: Elo + QB"
CHALLENGER = "Stage 4 challenger"
ELO = "Original Elo"
HOME = "Always home"
BETTING = "Betting favorite"

NOTES = [
    "Original Elo and Elo + EPA were already scored on these seasons in stages 1 "
    "and 2 (log loss 0.6282 and 0.6290), as were always home and the betting "
    "favorite. So this isn't a completely untouched test.",
    "The 2025-2026 injury data has no update times, so it can't be confirmed that "
    "those statuses were posted before kickoff. This affects the chosen model and "
    "the challenger.",
    "16 of the 2,158 team-games have no injury report. For those, the missing-player "
    "input uses only the reserve lists.",
    "2026 is a partial season, through December 21.",
]


def frozen_models():
    """Return the three models with their weights from 2016-2022."""
    final = json.loads((OUTPUTS / "final_model.json").read_text())["inputs"]
    live = json.loads((OUTPUTS / "live_settings.json").read_text())
    qb_weight = live["default"]["qb_weight"]
    extra = live["challenger"]["inputs"]

    def default_log_odds(games):
        return games["elo_log_odds"] + qb_weight * games["qb_change"]

    def add(games, column, values):
        return games[column] / values["typical_change"] * values["weight"]

    return {
        CHOSEN: lambda games: to_probability(
            sum(add(games, name, values) for name, values in final.items())
        ),
        DEFAULT: lambda games: to_probability(default_log_odds(games)),
        CHALLENGER: lambda games: to_probability(
            default_log_odds(games)
            + add(games, "missing_regulars", extra["missing_total_total"])
            + add(games, "run_matchup", extra["matchup_run_success"])
        ),
    }


def predict(test, models):
    """Add a prediction from every model and both baselines."""
    first_season = test["season"].min()
    past_games = load_games(list(range(FIRST_RATING_SEASON, first_season)))
    predictions = {name: model(test) for name, model in models.items()}
    return test.assign(
        **predictions,
        **{
            ELO: test["home_win_prob"],
            HOME: home_team_baseline(test, past_games),
            BETTING: betting_baseline(test),
        },
    )


METHODS = [CHOSEN, DEFAULT, CHALLENGER, ELO, HOME, BETTING]


def check_test_games(test, saved):
    """Stop unless these are the same games and earlier predictions as before.

    This compares predictions with predictions. It looks at no results, except
    to leave out ties.
    """
    if len(test) != GAMES_PLAYED or set(test["game_id"]) != set(saved["game_id"]):
        raise ValueError("These aren't the same games as in stages 1 and 2.")
    scored = games_to_score(test)
    if len(scored) != GAMES_SCORED:
        raise ValueError(f"Expected {GAMES_SCORED} scored games, not {len(scored)}.")

    saved = saved.set_index("game_id").loc[test["game_id"]]
    earlier = {ELO: "home_win_prob", HOME: "home_baseline_prob", BETTING: "betting_prob"}
    for name, column in earlier.items():
        gap = np.abs(test[name].to_numpy() - saved[column].to_numpy()).max()
        if not gap < 1e-6:
            raise ValueError(f"{name} predictions differ from stage 2 by up to {gap}.")

    missing = scored[ALL_INPUTS + METHODS].isna().sum()
    if missing.any():
        raise ValueError(f"Missing values:\n{missing[missing > 0]}")
    return scored


def compare_losses(scored, name, other):
    """Return how much lower `name`'s log loss is than `other`'s."""
    home_won = home_wins(scored)
    gains = log_loss_per_game(scored[other], home_won) - log_loss_per_game(
        scored[name], home_won
    )
    low, high = bootstrap_range(gains)
    return {"gain": float(gains.mean()), "low": low, "high": high}


def build_report(scored):
    return {
        "games_scored": len(scored),
        "main_comparison_chosen_vs_original_elo": compare_losses(scored, CHOSEN, ELO),
        "secondary_comparisons": {
            f"chosen_vs_{name}": compare_losses(scored, CHOSEN, name)
            for name in [DEFAULT, CHALLENGER, BETTING]
        },
        "overall": {name: score(scored[name], scored) for name in METHODS},
        "by_season": {
            str(season): {
                "games_scored": len(group),
                "methods": {name: score(group[name], group) for name in METHODS},
            }
            for season, group in scored.groupby("season")
        },
        "calibration": {
            name: calibration_table(scored[name], home_wins(scored))
            for name in METHODS
            if name != HOME
        },
    }


def show(report):
    print(f"\nGames scored: {report['games_scored']} (no ties or neutral sites)")
    print(pd.DataFrame(report["overall"]).T.round(4).to_string())
    for season, values in report["by_season"].items():
        print(f"\n{season} ({values['games_scored']} games):")
        print(pd.DataFrame(values["methods"]).T.round(4).to_string())
    print("\nLog loss gain for the chosen model (above zero is better):")
    gaps = {"MAIN: vs. original Elo": report["main_comparison_chosen_vs_original_elo"]}
    gaps |= report["secondary_comparisons"]
    for label, gap in gaps.items():
        print(f"  {label}: {gap['gain']:+.4f} ({gap['low']:+.4f} to {gap['high']:+.4f})")
    print("\nCalibration, by the favorite's chance:")
    for name, table in report["calibration"].items():
        print(f"  {name}")
        print(pd.DataFrame(table).round(3).to_string(index=False))


def rehearse():
    """Train on 2016-2021 and score 2022, which stage 5 already used."""
    games = build_inputs(2022)
    training, test = games[games["season"] < 2022], games[games["season"] == 2022]
    models = {
        CHOSEN: fit_logistic(training),
        DEFAULT: fit_default(training),
        CHALLENGER: fit_challenger(training),
    }
    report = build_report(games_to_score(predict(test, models)))
    show(report)

    # The comparison predicted 2022 the same way, so the scores must match.
    saved = json.loads((OUTPUTS / "stage5_results.json").read_text())["models"]
    names = {CHOSEN: "(a) Logistic, all inputs", DEFAULT: DEFAULT, CHALLENGER: CHALLENGER}
    for name, saved_name in names.items():
        gap = report["overall"][name]["log_loss"] - saved[saved_name]["log_loss"]["2022"]
        if abs(gap) > 1e-6:
            raise ValueError(f"{name} doesn't match the comparison's 2022 score.")

    # The frozen files must hold exactly what fitting on 2016-2022 gives.
    refitted = {
        CHOSEN: fit_logistic(games),
        DEFAULT: fit_default(games),
        CHALLENGER: fit_challenger(games),
    }
    for name, frozen in frozen_models().items():
        if not np.allclose(frozen(games), refitted[name](games), atol=1e-6):
            raise ValueError(f"The frozen {name} model doesn't match 2016-2022.")
    print("\nRehearsal passed. The frozen models match 2016-2022. Nothing was saved.")


def load_test_games():
    games = build_inputs(LAST_SEASON, LAST_DATE)
    test = predict(games[games["season"] >= FIRST_TEST_SEASON], frozen_models())
    saved = pd.read_csv(OUTPUTS / "stage2_predictions.csv")
    return test, check_test_games(test, saved)


def check():
    test, scored = load_test_games()
    print(f"Last game: {test['kickoff'].max().date()}")
    print(f"Games played: {len(test)}. Games to score: {len(scored)}.")
    print(f"By season: {scored.groupby('season').size().to_dict()}")
    print("Missing values among the scored games:")
    print(scored[ALL_INPUTS + METHODS].isna().sum().to_string())
    print("Same games and same Elo, home and betting predictions as stage 2.")
    print("Nothing was scored or saved.")


def final():
    if RESULTS.exists():
        sys.exit("The final test has already been run. It only runs once.")
    check_code_is_committed()
    test, scored = load_test_games()
    report = {
        "last_game_date": LAST_DATE,
        "code_commit": git("rev-parse", "HEAD").strip(),
        "notes": NOTES,
        **build_report(scored),
    }
    RESULTS.write_text(json.dumps(report, indent=2) + "\n")  # save before showing
    test.to_csv(OUTPUTS / "stage5_test_predictions.csv", index=False)
    show(report)
    print("\nNotes:\n- " + "\n- ".join(NOTES))
    print(f"\nSaved {RESULTS} and outputs/stage5_test_predictions.csv")


def main():
    modes = {"rehearse": rehearse, "check": check, "final": final}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit("Choose one: rehearse, check or final.")
    modes[sys.argv[1]]()


if __name__ == "__main__":
    main()
