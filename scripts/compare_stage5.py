"""Compare four new models with the default, on 2018-2022.

The models, their settings to try and the rule were fixed before any results.
Run from the project folder: python -m scripts.compare_stage5
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.candidates import (
    BOOST_MODELS,
    check_settings,
    choose_setting,
    fit_boost,
    fit_challenger,
    fit_default,
    fit_logistic,
    fit_logistic_weights,
)
from src.evaluate import (
    accuracy,
    bootstrap_range,
    calibration_table,
    games_to_score,
    home_wins,
    log_loss_per_game,
)
from src.inputs import ALL_INPUTS, DIRECTIONS, build_inputs

TEST_YEARS = list(range(2018, 2023))
LAST_SEASON = 2022
SEASONS_NEEDED = 4

ELO, DEFAULT, CHALLENGER = "Original Elo", "Default: Elo + QB", "Stage 4 challenger"
LOGISTIC = "(a) Logistic, all inputs"
CANDIDATES = [LOGISTIC, *BOOST_MODELS]

OUTPUTS = Path("outputs")


def predict_all(games):
    """Predict each season from earlier seasons only.

    Returns the scored games with one column per model, and the settings that
    XGBoost chose for each season.
    """
    if games["season"].max() > LAST_SEASON:
        raise ValueError(f"The comparison may not use seasons after {LAST_SEASON}.")
    checks = {
        name: check_settings(games, model, LAST_SEASON - 1)
        for name, model in BOOST_MODELS.items()
    }
    seasons = []
    chosen = {name: {} for name in BOOST_MODELS}
    for season in TEST_YEARS:
        training = games[games["season"] < season]
        scored = games_to_score(games[games["season"] == season])
        predictions = {
            ELO: scored["home_win_prob"],
            DEFAULT: fit_default(training)(scored),
            CHALLENGER: fit_challenger(training)(scored),
            LOGISTIC: fit_logistic(training)(scored),
        }
        for name, model in BOOST_MODELS.items():
            setting = choose_setting(checks[name], before=season)
            chosen[name][str(season)] = setting
            predictions[name] = fit_boost(training, model, setting)(scored)
        seasons.append(scored.assign(**predictions))
    return pd.concat(seasons), chosen


def check_saved_scores(scored):
    """Stop unless the earlier models score exactly what they did before."""
    stage3 = json.loads((OUTPUTS / "stage3_results.json").read_text())
    stage4 = json.loads((OUTPUTS / "stage4_results.json").read_text())
    challenger = next(c for c in stage4["candidates"] if c["part"] == "A + B")
    saved = {
        ELO: stage3["earlier_models"]["Original Elo"]["log_loss"],
        DEFAULT: stage4["base"]["log_loss"]["all"],
        CHALLENGER: challenger["log_loss"]["all"],
    }
    if len(scored) != stage4["games_scored"]:
        raise ValueError(f"Expected {stage4['games_scored']} games, not {len(scored)}.")
    for name, expected in saved.items():
        actual = log_loss_per_game(scored[name], home_wins(scored)).mean()
        if abs(actual - expected) > 1e-6:
            raise ValueError(f"{name} scored {actual:.6f}, not {expected:.6f}.")
        print(f"Reproduced {name}: {actual:.6f}")


def judge(losses, default_losses, seasons):
    """Apply the rule we set before seeing any results."""
    gains = default_losses - losses
    low, high = bootstrap_range(gains)
    seasons_won = int((gains.groupby(seasons).mean() > 0).sum())
    return {
        "gain": float(gains.mean()),
        "low": low,
        "high": high,
        "seasons_won": seasons_won,
        "passed": bool(gains.mean() > 0 and seasons_won >= SEASONS_NEEDED and low > 0),
    }


def summarize(scored):
    """Score every model, and compare each one with the default."""
    home_won, seasons = home_wins(scored), scored["season"]
    losses = {
        name: log_loss_per_game(scored[name], home_won)
        for name in [ELO, DEFAULT, CHALLENGER, *CANDIDATES]
    }
    losses = pd.DataFrame(losses, index=scored.index)
    results = {}
    for name in losses:
        right = (scored[name] >= 0.5) == home_won
        results[name] = {
            "log_loss": {"all": float(losses[name].mean())}
            | {str(s): float(x) for s, x in losses[name].groupby(seasons).mean().items()},
            "accuracy": {"all": float(accuracy(scored[name], home_won))}
            | {str(s): float(x) for s, x in right.groupby(seasons).mean().items()},
            "calibration": calibration_table(scored[name], home_won),
        }
        if name != DEFAULT:
            results[name]["vs_default"] = judge(losses[name], losses[DEFAULT], seasons)
    return results


def pick_winner(results):
    """Return the passing candidate with the lowest log loss, or the default."""
    passing = [name for name in CANDIDATES if results[name]["vs_default"]["passed"]]
    return min(passing, key=lambda name: results[name]["log_loss"]["all"], default=DEFAULT)


def describe_logistic(games):
    """Show model (a)'s weights on 2016-2022, and whether they make sense."""
    weights, spread = fit_logistic_weights(games)
    return {
        name: {
            "weight_per_typical_change": float(weight),
            "typical_change": float(size),
            "right_direction": bool(weight * DIRECTIONS[name] > 0),
        }
        for name, weight, size in zip(ALL_INPUTS, weights, spread)
    }


def show(results):
    for metric in ["log_loss", "accuracy"]:
        print(f"\n{metric} by season:")
        rows = {name: result[metric] for name, result in results.items()}
        print(pd.DataFrame(rows).T.round(4).to_string())

    print("\nGain over the default in log loss (above zero is better):")
    for name, result in results.items():
        if name == DEFAULT:
            continue
        gain = result["vs_default"]
        verdict = "PASS" if gain["passed"] else "fail"
        if name not in CANDIDATES:
            verdict = "for reference"
        print(
            f"  {name:<27}{gain['gain']:+.4f}  ({gain['low']:+.4f} to "
            f"{gain['high']:+.4f})  seasons won: {gain['seasons_won']}/5  {verdict}"
        )

    print("\nCalibration, by the favorite's chance:")
    for name, result in results.items():
        print(f"  {name}")
        table = pd.DataFrame(result["calibration"]).round(3)
        print("    " + table.to_string(index=False).replace("\n", "\n    "))


def main():
    games = build_inputs(LAST_SEASON)
    scored, chosen = predict_all(games)
    check_saved_scores(scored)
    results = summarize(scored)
    show(results)

    print("\nSettings XGBoost chose:")
    for name, by_season in chosen.items():
        print(f"  {name}\n    " + pd.DataFrame(by_season).to_string().replace("\n", "\n    "))

    weights = describe_logistic(games)
    print("\nModel (a) weights, 2016-2022:")
    print(pd.DataFrame(weights).T.to_string())

    winner = pick_winner(results)
    print(f"\nChosen model: {winner}")
    report = {
        "games_scored": len(scored),
        "chosen_model": winner,
        "models": results,
        "xgboost_settings": chosen,
        "logistic_weights_2016_2022": weights,
    }
    (OUTPUTS / "stage5_results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Saved outputs/stage5_results.json")


if __name__ == "__main__":
    main()
