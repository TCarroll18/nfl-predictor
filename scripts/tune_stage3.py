"""Test whether QB changes or rest improve the earlier models, on 2018-2022.

There are 22 candidates: 8 QB versions and 3 rest versions, each added to
original Elo and to Elo + EPA. If both groups pass, one combined model is
tested too. These choices were fixed before seeing any results.

Run from the project folder: python -m scripts.tune_stage3
"""

import json
from itertools import product
from pathlib import Path

import pandas as pd

from scripts.tune_elo import FIRST_TUNING_SEASON, LAST_TUNING_SEASON
from src.data import load_games
from src.elo import EloSettings, run_elo
from src.epa import EpaSettings, load_plays, run_epa_ratings, summarize_epa
from src.evaluate import (
    bootstrap_range,
    games_to_score,
    home_wins,
    log_loss_per_game,
    score,
)
from src.model import (
    EPA_FEATURES,
    FIRST_TRAINING_SEASON,
    add_features,
    fit_elo_adjustment,
    fit_model,
    predict_adjusted_elo_by_season,
    predict_season_by_season,
)
from src.qb import (
    FIRST_HISTORY_SEASON,
    QbSettings,
    find_starting_value,
    label_qb_changes,
    load_qb_plays,
    run_qb_ratings,
    summarize_qb_games,
)
from src.rest import add_rest_features

TUNING_SEASONS = list(range(FIRST_TUNING_SEASON, LAST_TUNING_SEASON + 1))

QB_OPTIONS = {
    "prior_dropbacks": [100, 300],
    "half_life_games": [16, 32],
    "team_update_weight": [0.06, 0.15],
}
REST_OPTIONS = {
    "rest days": ["rest_gap"],
    "bye": ["bye_gap"],
    "rest days + bye": ["rest_gap", "bye_gap"],
}
BASES = ["Original Elo", "Elo + EPA"]
SEASONS_NEEDED = 3

OUTPUTS = Path("outputs")


def reject_test_seasons(games):
    if games["season"].max() > LAST_TUNING_SEASON:
        raise ValueError(f"Tuning may not use seasons after {LAST_TUNING_SEASON}.")


def build_games():
    """Return the 2015-2022 games with every input, and the QB versions."""
    history = load_games(list(range(FIRST_HISTORY_SEASON, LAST_TUNING_SEASON + 1)))
    reject_test_seasons(history)
    games = history[history["season"] >= 2015].reset_index(drop=True)

    # Stages 1 and 2, with their frozen settings.
    elo = json.loads((OUTPUTS / "elo_settings.json").read_text())
    epa = json.loads((OUTPUTS / "epa_settings.json").read_text())
    summary = summarize_epa(
        load_plays(range(2015, LAST_TUNING_SEASON + 1)), epa["drop_lopsided"]
    )
    epa_settings = EpaSettings(
        epa["update_weight"], epa["season_reset"], epa["adjust_for_opponent"]
    )
    games = run_epa_ratings(run_elo(games, EloSettings(**elo)), summary, epa_settings)
    games = add_rest_features(add_features(games))

    # QB ratings run over the full history, then keep only 2015-2022.
    qb_games = summarize_qb_games(
        load_qb_plays(range(FIRST_HISTORY_SEASON, LAST_TUNING_SEASON + 1))
    )
    starting_value = find_starting_value(history, qb_games)
    qb_versions = {}
    for number, values in enumerate(product(*QB_OPTIONS.values()), start=1):
        settings = dict(zip(QB_OPTIONS, values))
        rated, _ = run_qb_ratings(
            history, qb_games, starting_value, QbSettings(**settings)
        )
        column = f"qb_change_{number}"
        gaps = rated.set_index("game_id")["qb_change_gap"]
        games[column] = games["game_id"].map(gaps)
        qb_versions[column] = settings

    labels = label_qb_changes(history)
    labels.index = history["game_id"]
    games["qb_group"] = games["game_id"].map(labels)
    elo_epa_inputs = ["at_home", "elo_gap"] + EPA_FEATURES[epa["measure"]]
    return games, qb_versions, elo_epa_inputs


def predict(games, base, new_inputs, elo_epa_inputs):
    """Predict the tuning seasons with a base model plus some new inputs."""
    if base == "Original Elo":
        return predict_adjusted_elo_by_season(games, new_inputs, TUNING_SEASONS)
    return predict_season_by_season(games, elo_epa_inputs + new_inputs, TUNING_SEASONS)


def learned_weights(training, base, new_inputs, elo_epa_inputs):
    """Return each new input's weight, in log odds per unit of the input."""
    if base == "Original Elo":
        return dict(zip(new_inputs, fit_elo_adjustment(training, new_inputs)))
    inputs = elo_epa_inputs + new_inputs
    scaler, regression = fit_model(training, inputs)
    weights = dict(zip(inputs, regression.coef_[0] / scaler.scale_))
    return {name: weights[name] for name in new_inputs}


def passes(loss, by_season, elo_by_season, elo_epa_loss, elo_epa_by_season):
    """Apply the rule we set before seeing any results.

    Beat Elo + EPA on average, and beat BOTH earlier models in the same
    season at least 3 times.
    """
    seasons_won = sum(
        by_season[season] < min(elo_by_season[season], elo_epa_by_season[season])
        for season in by_season
    )
    return bool(loss < elo_epa_loss and seasons_won >= SEASONS_NEEDED), seasons_won


def main():
    games, qb_versions, elo_epa_inputs = build_games()
    scored = games_to_score(games[games["season"].isin(TUNING_SEASONS)])

    def evaluate(probabilities):
        """Score one model, overall and by season."""
        probabilities = probabilities[scored.index]
        return {
            **score(probabilities, scored),
            "by_season": {
                season: score(probabilities[group.index], group)
                for season, group in scored.groupby("season")
            },
        }

    predictions = {
        "Original Elo": games["home_win_prob"],
        "Elo + EPA": predict_season_by_season(games, elo_epa_inputs, TUNING_SEASONS),
    }
    results = {name: evaluate(probs) for name, probs in predictions.items()}

    def season_losses(name):
        by_season = results[name]["by_season"]
        return {season: scores["log_loss"] for season, scores in by_season.items()}

    def run_candidate(name, base, group, version, new_inputs):
        predictions[name] = predict(games, base, new_inputs, elo_epa_inputs)
        results[name] = evaluate(predictions[name])
        passed, seasons_won = passes(
            results[name]["log_loss"],
            season_losses(name),
            season_losses("Original Elo"),
            results["Elo + EPA"]["log_loss"],
            season_losses("Elo + EPA"),
        )
        return {
            "name": name,
            "base": base,
            "group": group,
            "version": version,
            "inputs": new_inputs,
            "log_loss": results[name]["log_loss"],
            "accuracy": results[name]["accuracy"],
            "seasons_won": seasons_won,
            "passed": passed,
        }

    rows = []
    for base in BASES:
        for column, settings in qb_versions.items():
            version = ", ".join(f"{key}={value}" for key, value in settings.items())
            name = f"{base} + {column}"
            rows.append(run_candidate(name, base, "QB", version, [column]))
        for version, inputs in REST_OPTIONS.items():
            name = f"{base} + {version}"
            rows.append(run_candidate(name, base, "Rest", version, inputs))
    table = pd.DataFrame(rows).sort_values("log_loss", ignore_index=True)

    # If both groups pass, combine the best version of each, on the base model
    # of the best passing candidate.
    groups_passed = set(table[table["passed"]]["group"])
    if groups_passed == {"QB", "Rest"}:
        base = table[table["passed"]].iloc[0]["base"]
        on_base = table[table["base"] == base]
        best_qb = on_base[on_base["group"] == "QB"].iloc[0]
        best_rest = on_base[on_base["group"] == "Rest"].iloc[0]
        combined = run_candidate(
            f"{base} + QB + rest",
            base,
            "QB + Rest",
            f"{best_qb['version']}; {best_rest['version']}",
            best_qb["inputs"] + best_rest["inputs"],
        )
        table = pd.concat([table, pd.DataFrame([combined])], ignore_index=True)
        table = table.sort_values("log_loss", ignore_index=True)

    print(f"All {len(table)} candidates on {len(scored)} games, 2018-2022:")
    shown = ["base", "group", "version", "log_loss", "accuracy", "seasons_won", "passed"]
    print(table[shown].round(4).to_string(index=False))

    # The best candidate for each base model and group.
    best = table.groupby(["base", "group"], sort=False).first().reset_index()
    names = ["Original Elo", "Elo + EPA"] + list(best["name"])

    for metric in ["log_loss", "accuracy"]:
        print(f"\n{metric} by season:")
        by_season = {
            name: {
                "all": results[name][metric],
                **{s: v[metric] for s, v in results[name]["by_season"].items()},
            }
            for name in names
        }
        print(pd.DataFrame(by_season).T.round(4).to_string())

    home_won = home_wins(scored)
    losses = pd.DataFrame(
        {
            name: log_loss_per_game(predictions[name][scored.index], home_won)
            for name in names
        },
        index=scored.index,
    )

    print("\nGain over Elo + EPA in log loss (above zero is better):")
    gains = {}
    for name in best["name"]:
        differences = losses["Elo + EPA"] - losses[name]
        low, high = bootstrap_range(differences)
        gains[name] = {"gain": float(differences.mean()), "low": low, "high": high}
        print(f"  {name}: {differences.mean():+.4f}, 95% range {low:+.4f} to {high:+.4f}")

    # For understanding only.
    early = scored["week"] <= 4
    offseason = scored["qb_group"] == "offseason"
    breakdown = {
        "in-season": scored["qb_group"] == "in-season",
        "offseason, weeks 1-4": offseason & early,
        "offseason, week 5 on": offseason & ~early,
        "no change": scored["qb_group"] == "no change",
    }
    by_group = pd.DataFrame(
        {group: losses[rows].mean() for group, rows in breakdown.items()}
    )
    counts = {group: int(rows.sum()) for group, rows in breakdown.items()}
    print(f"\nLog loss by QB change (for understanding only). Games: {counts}")
    print(by_group.round(4).to_string())

    print("\nLearned weights, trained on 2016-2022 and on the seasons before each year:")
    weights = {}
    for row in best.itertuples():
        weights[row.name] = {}
        for last in [LAST_TUNING_SEASON] + [season - 1 for season in TUNING_SEASONS]:
            training = games[games["season"].between(FIRST_TRAINING_SEASON, last)]
            learned = learned_weights(training, row.base, row.inputs, elo_epa_inputs)
            weights[row.name][f"2016-{last}"] = {k: float(v) for k, v in learned.items()}
        print(f"  {row.name}")
        print("    " + pd.DataFrame(weights[row.name]).round(3).to_string().replace("\n", "\n    "))

    passing = table[table["passed"]]
    winner = None if passing.empty else passing.iloc[0]
    print(f"\nWinner: {'none, Elo + EPA stays the best model' if winner is None else winner['name']}")

    report = {
        "games_scored": len(scored),
        "winner": None if winner is None else winner["name"],
        "winner_version": None if winner is None else winner["version"],
        "best_candidates": {
            row.name: {
                "version": row.version,
                "passed": bool(row.passed),
                "seasons_won": int(row.seasons_won),
                "gain_over_elo_epa": gains[row.name],
                "scores": results[row.name],
                "weights": weights[row.name],
            }
            for row in best.itertuples()
        },
        "earlier_models": {name: results[name] for name in BASES},
        "games_by_qb_change": counts,
        "log_loss_by_qb_change": by_group.T.to_dict(),
    }
    table.drop(columns=["name", "inputs"]).to_csv(OUTPUTS / "stage3_tuning.csv", index=False)
    (OUTPUTS / "stage3_results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Saved outputs/stage3_tuning.csv and outputs/stage3_results.json")


if __name__ == "__main__":
    main()
