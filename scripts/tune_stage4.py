"""Test whether missing players or matchups improve Elo + QB, on 2018-2022.

There are 20 candidates: 12 for missing players (part A) and 8 for matchups
(part B). If both parts pass, the best of each is combined into one more.
The candidates, the rule and the ridge penalty were fixed before seeing any
results.

Run from the project folder: python -m scripts.tune_stage4
"""

import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.tune_stage3 import TUNING_SEASONS, build_games, reject_test_seasons
from src.evaluate import (
    accuracy,
    bootstrap_range,
    games_to_score,
    home_wins,
    log_loss_per_game,
)
from src.matchups import MATCHUPS, load_matchup_plays, run_matchups, summarize_matchups
from src.model import (
    FIRST_TRAINING_SEASON,
    add_adjustment,
    fit_elo_adjustment,
    fit_ridge_adjustment,
)
from src.players import (
    DETAILS,
    FIRST_PLAYER_SEASON,
    load_snaps,
    load_statuses,
    run_missing_players,
)

QB_INPUT = "qb_change_1"  # the stage 3 winner

# Part A
WINDOWS = [8, 16]  # recent games used for usual playing time
REGULARS_ONLY = [False, True]
# Part B
UPDATE_WEIGHTS = [0.06, 0.15]

# One penalty for every candidate. It is like assuming, before seeing any
# data, that a typical change in an input moves a game's log odds by about
# 0.1, or 2.5 percentage points in an even game.
PENALTY = 100

SEASONS_NEEDED = 3
SHUFFLES = 1000

OUTPUTS = Path("outputs")


def build_inputs(games):
    """Return a table with every new input, and the 20 candidates using them."""
    reject_test_seasons(games)
    seasons = range(games["season"].min(), games["season"].max() + 1)
    tables = []
    candidates = {}  # name -> (part, inputs)

    snaps = load_snaps(seasons)
    statuses = load_statuses(range(FIRST_PLAYER_SEASON, seasons[-1] + 1), games)
    for window, regulars_only in product(WINDOWS, REGULARS_ONLY):
        who = "regulars" if regulars_only else "everyone"
        version = f"{who}, last {window}"
        table = run_missing_players(games, snaps, statuses, window, regulars_only)
        tables.append(table.add_suffix(f" ({version})"))
        for detail, parts in DETAILS.items():
            candidates[f"missing {detail} ({version})"] = (
                "A",
                [f"missing_{detail}_{part} ({version})" for part in parts],
            )

    summary = summarize_matchups(load_matchup_plays(seasons))
    for weight in UPDATE_WEIGHTS:
        version = f"weight {weight}"
        table = run_matchups(games, summary, weight)
        tables.append(table.add_suffix(f" ({version})"))
        names = [f"matchup_{kind} ({version})" for kind in MATCHUPS]
        for kind, name in zip(MATCHUPS, names):
            candidates[f"{MATCHUPS[kind]} ({version})"] = ("B", [name])
        candidates[f"all three matchups ({version})"] = ("B", names)

    return pd.concat(tables, axis=1), candidates


def expected_sign(name):
    """Return -1 if more of this input should hurt a team, or 1 if it helps."""
    is_bad = name.startswith("missing") or name.startswith("matchup_pressure")
    return -1 if is_bad else 1


def prepare_seasons(games):
    """Fit the fixed base model for each tuning season, on earlier seasons only."""
    not_tied = games["home_score"] != games["away_score"]
    prepared = []
    for season in TUNING_SEASONS:
        is_past = games["season"].between(FIRST_TRAINING_SEASON, season - 1)
        training = games[is_past & not_tied]
        scored = games_to_score(games[games["season"] == season])
        qb_weight = fit_elo_adjustment(training, [QB_INPUT])

        def base_prob(rows):
            inputs = rows[[QB_INPUT]].to_numpy(dtype=float)
            return add_adjustment(rows["home_win_prob"].to_numpy(), inputs, qb_weight)

        prepared.append(
            {
                "season": season,
                "training_rows": training.index,
                "training_base": base_prob(training),
                "training_won": home_wins(training).to_numpy(),
                "scored_rows": scored.index,
                "scored_base": base_prob(scored),
                "scored_won": home_wins(scored).to_numpy(),
            }
        )
    return prepared


def standardize(training, other):
    """Scale by the spread in the TRAINING games only.

    The inputs aren't shifted, because zero must keep meaning "no difference".
    """
    spread = training.std(axis=0)
    spread[spread == 0] = 1
    return training / spread, other / spread, spread


def predict_seasons(prepared, inputs):
    """Predict each tuning season. `inputs` is a table indexed like the games."""
    predictions = []
    for data in prepared:
        training, scored, _ = standardize(
            inputs.loc[data["training_rows"]].to_numpy(),
            inputs.loc[data["scored_rows"]].to_numpy(),
        )
        base = data["training_base"]
        weights = fit_ridge_adjustment(
            np.log(base / (1 - base)), training, data["training_won"], PENALTY
        )
        predictions.append(add_adjustment(data["scored_base"], scored, weights))
    return predictions


def season_losses(prepared, predictions):
    """Return every game's log loss, as one array per season."""
    return [
        log_loss_per_game(prob, data["scored_won"])
        for data, prob in zip(prepared, predictions)
    ]


def judge(losses, base_losses):
    """Return the average gain, the seasons won, and whether the rule is met."""
    gain = np.concatenate(base_losses).mean() - np.concatenate(losses).mean()
    seasons_won = sum(new.mean() < old.mean() for new, old in zip(losses, base_losses))
    return gain, seasons_won, bool(gain > 0 and seasons_won >= SEASONS_NEEDED)


def shuffle_within_seasons(inputs, seasons, random):
    """Give each game the inputs of a random game from the same season."""
    order = np.arange(len(inputs))
    for season in np.unique(seasons):
        rows = np.flatnonzero(seasons == season)
        order[rows] = random.permutation(rows)
    return pd.DataFrame(inputs.to_numpy()[order], inputs.index, inputs.columns)


def run_shuffles(prepared, inputs, candidates, seasons, base_losses):
    """Rerun every candidate on shuffled inputs, which can't be useful.

    Returns, for each shuffle, how many passed and the best average gain.
    """
    random = np.random.default_rng(0)
    rows = []
    for _ in range(SHUFFLES):
        shuffled = shuffle_within_seasons(inputs, seasons, random)
        judged = [
            judge(
                season_losses(prepared, predict_seasons(prepared, shuffled[names])),
                base_losses,
            )
            for _, names in candidates.values()
        ]
        rows.append(
            {
                "passed": sum(passed for _, _, passed in judged),
                "best_gain": max(gain for gain, _, _ in judged),
            }
        )
    return pd.DataFrame(rows)


def final_weights(games, inputs):
    """Learn the weights on all of 2016-2022, to see if they make sense."""
    training = games[games["season"] >= FIRST_TRAINING_SEASON]
    training = training[training["home_score"] != training["away_score"]]
    qb_weight = fit_elo_adjustment(training, [QB_INPUT])
    qb_inputs = training[[QB_INPUT]].to_numpy(dtype=float)
    base = add_adjustment(training["home_win_prob"].to_numpy(), qb_inputs, qb_weight)
    values = inputs.loc[training.index].to_numpy()
    scaled, _, spread = standardize(values, values)
    weights = fit_ridge_adjustment(
        np.log(base / (1 - base)), scaled, home_wins(training).to_numpy(), PENALTY
    )
    return {
        name: {
            "weight_per_typical_change": float(weight),
            "typical_change": float(size),
            "right_direction": bool(weight * expected_sign(name) > 0),
        }
        for name, weight, size in zip(inputs.columns, weights, spread)
    }


def main():
    games, _, _ = build_games()
    inputs, candidates = build_inputs(games)
    games = games[games["season"] >= FIRST_TRAINING_SEASON]
    inputs = inputs.loc[games.index]
    if inputs.isna().any().any():
        raise ValueError("Some games are missing an input.")

    prepared = prepare_seasons(games)
    base_predictions = [data["scored_base"] for data in prepared]
    base_losses = season_losses(prepared, base_predictions)

    # The base must be exactly the stage 3 winner.
    stage3 = json.loads(Path("outputs/stage3_results.json").read_text())
    expected = stage3["best_candidates"][stage3["winner"]]["scores"]["log_loss"]
    if abs(np.concatenate(base_losses).mean() - expected) > 1e-6:
        raise ValueError("The base model doesn't match the stage 3 result.")

    def describe(predictions, losses):
        """Return log loss and accuracy, overall and by season."""
        right = [accuracy(p, d["scored_won"]) for p, d in zip(predictions, prepared)]
        all_probs = np.concatenate(predictions)
        all_won = np.concatenate([data["scored_won"] for data in prepared])
        return {
            "log_loss": {
                "all": float(np.concatenate(losses).mean()),
                **{str(s): float(x.mean()) for s, x in zip(TUNING_SEASONS, losses)},
            },
            "accuracy": {
                "all": float(accuracy(all_probs, all_won)),
                **{str(s): float(x) for s, x in zip(TUNING_SEASONS, right)},
            },
        }

    def run_candidate(name, part, names):
        predictions = predict_seasons(prepared, inputs[names])
        losses = season_losses(prepared, predictions)
        gain, seasons_won, passed = judge(losses, base_losses)
        low, high = bootstrap_range(
            np.concatenate(base_losses) - np.concatenate(losses)
        )
        label = "failed"
        if passed:
            label = "passed" if low > 0 else "passed, not proven"
        return {
            "name": name,
            "part": part,
            "label": label,
            "passed": passed,
            "seasons_won": int(seasons_won),
            "gain": float(gain),
            "gain_low": low,
            "gain_high": high,
            **describe(predictions, losses),
            "weights": final_weights(games, inputs[names]),
        }

    results = [run_candidate(name, *value) for name, value in candidates.items()]
    results.sort(key=lambda result: -result["gain"])
    best = {
        part: next(result for result in results if result["part"] == part)
        for part in ["A", "B"]
    }

    # Combine only if both parts pass, using the best passing one from each.
    passing = {
        part: [r for r in results if r["part"] == part and r["passed"]]
        for part in ["A", "B"]
    }
    if passing["A"] and passing["B"]:
        names = [n for part in ["A", "B"] for n in passing[part][0]["weights"]]
        best["A + B"] = run_candidate("best A + best B", "A + B", names)
        results.append(best["A + B"])
        results.sort(key=lambda result: -result["gain"])

    base = describe(base_predictions, base_losses)
    winners = [result for result in results if result["passed"]]
    winner = winners[0] if winners else None

    count = len(np.concatenate(base_losses))
    print(f"All {len(results)} candidates on {count} games, 2018-2022:")
    table = pd.DataFrame(
        {
            "part": r["part"],
            "name": r["name"],
            "log_loss": r["log_loss"]["all"],
            "accuracy": r["accuracy"]["all"],
            "gain": r["gain"],
            "gain_low": r["gain_low"],
            "gain_high": r["gain_high"],
            "seasons_won": r["seasons_won"],
            "label": r["label"],
            "wrong_directions": sum(
                not weight["right_direction"] for weight in r["weights"].values()
            ),
        }
        for r in results
    )
    print(table.round(4).to_string(index=False))

    for metric in ["log_loss", "accuracy"]:
        print(f"\n{metric} by season:")
        rows = {"Elo + QB (base)": base[metric]}
        rows.update({r["name"]: r[metric] for r in best.values()})
        print(pd.DataFrame(rows).T.round(4).to_string())

    print("\nLearned weights, trained on 2016-2022:")
    for result in best.values():
        print(f"  {result['name']}")
        for name, weight in result["weights"].items():
            flag = "" if weight["right_direction"] else "   <-- WRONG DIRECTION"
            print(f"    {name}: {weight['weight_per_typical_change']:+.3f}{flag}")

    # For reporting only: how often would useless inputs do this well?
    shuffles = run_shuffles(
        prepared, inputs, candidates, games["season"].to_numpy(), base_losses
    )
    # The combined model isn't part of the shuffles, so leave it out here too.
    real_best = max(r["gain"] for r in results if r["part"] != "A + B")
    any_passed = float((shuffles["passed"] > 0).mean())
    matched = float((shuffles["best_gain"] >= real_best).mean())
    print(f"\n{SHUFFLES} shuffles of all {len(candidates)} candidates:")
    print(f"  At least one passed: {any_passed:.1%}")
    print(f"  Best gain matched the real one ({real_best:+.4f}): {matched:.1%}")
    print(f"  Typical best gain: {shuffles['best_gain'].median():+.4f}")

    if winner is None:
        decision = "No candidate passed. Original Elo + QB stays the default."
    elif winner["label"] == "passed":
        decision = f"New default: Elo + QB + {winner['name']}."
    else:
        decision = (
            "Original Elo + QB stays the default. "
            f"Challenger for stage 5: Elo + QB + {winner['name']}."
        )
    print(f"\n{decision}")

    report = {
        "games_scored": count,
        "penalty": PENALTY,
        "decision": decision,
        "base": base,
        "candidates": results,
        "shuffles": {
            "count": SHUFFLES,
            "at_least_one_passed": any_passed,
            "best_gain_matched_real": matched,
            "real_best_gain": real_best,
            "median_best_gain": float(shuffles["best_gain"].median()),
            "average_number_passed": float(shuffles["passed"].mean()),
        },
    }
    table.to_csv(OUTPUTS / "stage4_tuning.csv", index=False)
    (OUTPUTS / "stage4_results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Saved outputs/stage4_tuning.csv and outputs/stage4_results.json")


if __name__ == "__main__":
    main()
