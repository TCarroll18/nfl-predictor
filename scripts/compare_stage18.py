"""Stage 18: test a missing-player adjustment to the current total, on 2018-2022.

The rule and inputs were fixed first, in outputs/stage18_definitions.md. Every season is
predicted from earlier seasons only. Nothing after 2022 is loaded.

Run from the project folder:
    python -m scripts.compare_stage18 check    (checks the inputs, scores nothing)
    python -m scripts.compare_stage18
"""

import json
import sys

import numpy as np
import pandas as pd

from scripts.compare_prop_experience import OTHER_DRAWS
from scripts.compare_stage5 import OUTPUTS
from scripts.compare_stage8 import TEST_YEARS
from scripts.compare_stage12 import INPUTS as STAGE_12_INPUTS
from scripts.compare_stage12 import LAST_SEASON
from scripts.compare_stage12 import PREDICTIONS as STAGE_12
from scripts.compare_stage12 import build_table, compare, describe_moves, judge
from src.evaluate import bootstrap_range
from src.injury_total import INPUTS, MISSING_DEFENSE, MISSING_OFFENSE, run_missing
from src.players import FIRST_PLAYER_SEASON, load_snaps, load_statuses
from src.weather_total import adjust, fit_adjustment

VERSIONS = {"offense": [MISSING_OFFENSE], "defense": [MISSING_DEFENSE], "together": INPUTS}
RESULTS = OUTPUTS / "stage18_results.json"
PREDICTIONS = OUTPUTS / "stage18_2018_2022_predictions.csv"


def predict_seasons(games, names, seasons):
    """The points each input adds in each season, learned from the earlier ones in `games`."""
    parts = []
    for season in seasons:
        model = fit_adjustment(games[games["season"] < season], names)
        parts.append(adjust(games[games["season"] == season], model))
    return pd.concat(parts)


def add_current_total(games):
    """Keep 2016 on, with the stage 12 total each season would really have had."""
    seasons = range(FIRST_PLAYER_SEASON, LAST_SEASON + 1)
    points = predict_seasons(games, STAGE_12_INPUTS, seasons).sum(axis=1)
    games = games[games["season"].isin(seasons)]
    current = games["base_total"] + points
    saved = pd.read_csv(STAGE_12).set_index("game_id")["total_together"]
    repeated = current.set_axis(games["game_id"])[saved.index]
    gap = (repeated - saved).abs().max()
    print(f"Stage 12 totals repeated for {len(saved)} games. Largest difference: {gap:.6f} points.")
    if not gap < 1e-3:  # the saved ones are rounded to 4 places
        raise ValueError("This code doesn't repeat the stage 12 totals.")
    # From here on, the base is the current total.
    return games.assign(base_total=current, miss=games["total"] - current)


def check_for_leaks(games, snaps, statuses, inputs):
    """Stop if changing the snaps of later games changes an earlier game's inputs."""
    cut = games[(games["season"] == 2021) & (games["week"] == 10)]["kickoff"].min()
    earlier = games[games["kickoff"] < cut]["game_id"]
    later = ~snaps["game_id"].isin(earlier)
    scrambled = snaps.copy()
    shuffled = np.random.default_rng(0).permutation(snaps.loc[later, "share"])
    scrambled.loc[later, "share"] = shuffled
    again = run_missing(games, scrambled, statuses)
    known = games[games["kickoff"] <= cut]["game_id"]
    known = inputs.index.intersection(known)
    if not again.loc[known].equals(inputs.loc[known]):
        raise ValueError("An input used something from a later game.")
    changed = (again != inputs).any(axis=1).sum()
    print(f"Leak check passed: {len(known)} earlier games unchanged, {changed} later ones changed.")


def add_missing_players(games):
    history = games[games["season"] >= FIRST_PLAYER_SEASON - 1].reset_index(drop=True)
    snaps = load_snaps(range(FIRST_PLAYER_SEASON - 1, LAST_SEASON + 1))
    statuses = load_statuses(range(FIRST_PLAYER_SEASON, LAST_SEASON + 1), history)
    inputs = run_missing(history, snaps, statuses)
    check_for_leaks(history, snaps, statuses, inputs)
    return games.join(inputs, on="game_id")


def run_test(games):
    test = games[games["season"].isin(TEST_YEARS)]
    results, predictions = {}, test[["game_id", "season", "total", "base_total", *INPUTS]]
    for version, names in VERSIONS.items():
        parts = predict_seasons(games, names, TEST_YEARS)
        moved = parts.sum(axis=1)
        new_total = test["base_total"] + moved
        big = moved.abs() >= 1
        gain = (test["base_total"] - test["total"]).abs() - (new_total - test["total"]).abs()
        lows = [bootstrap_range(gain, seed=seed)[0] for seed in OTHER_DRAWS]
        results[version] = {
            "all_games": compare(test, new_total),
            "other_draws_above_zero": sum(low > 0 for low in lows),
            "other_draws": len(lows),
            "moved_games": compare(test[big], new_total[big]) if big.any() else None,
            "moves": {name: describe_moves(parts[name]) for name in names}
            | {"all": describe_moves(moved)},
            "points_by_season": {
                str(season): fit_adjustment(games[games["season"] < season], names)
                for season in TEST_YEARS
            },
            # Learned on every season from 2016 to 2022, to show what each input is worth.
            "points": fit_adjustment(games, names),
        }
        predictions = predictions.assign(**{f"total_{version}": new_total})
    together = results["together"]
    verdict = judge(together["all_games"])
    draws = together["other_draws_above_zero"] == together["other_draws"]
    verdict |= {"other_draws_above_zero": draws, "passed": verdict["passed"] and draws}
    return results, verdict, predictions


def show(results, verdict):
    for version, result in results.items():
        print(f"\n=== {version} ===")
        for group in ["all_games", "moved_games"]:
            r = result[group]
            if r:
                print(f"{group:<12}{r['games']:>5} games: {r['stage_8_miss']:.3f} -> "
                      f"{r['new_miss']:.3f}, gain {r['gain']:+.4f} ({r['low']:+.4f} to "
                      f"{r['high']:+.4f}), {r['seasons_won']} of 5 seasons")  # fmt: skip
        print("other draws above zero:", result["other_draws_above_zero"], "of", result["other_draws"])
        print("points:", json.dumps(result["points"]))
        for season, points in result["points_by_season"].items():
            print(" ", season, {name: round(v["points"], 2) for name, v in points.items()})
        print("moves:", json.dumps(result["moves"]))
    print("\nBy season:", json.dumps(results["together"]["all_games"]["gain_by_season"]))
    print("Together against the rule:", json.dumps(verdict, indent=1))


def main():
    options = sys.argv[1:]
    if options not in ([], ["check"]):
        sys.exit("The only option is check")
    games = add_missing_players(add_current_total(build_table()))
    if games["season"].max() > LAST_SEASON or games[INPUTS].isna().any().any():
        raise ValueError("A season is too late, or an input is blank.")
    print(games.groupby("season")[INPUTS].agg(["mean", "std", "max"]).round(2).to_string())
    if options:
        return
    results, verdict, predictions = run_test(games)
    # `compare` names the total being replaced after stage 8. Here it is the stage 12 one.
    for result in results.values():
        for group in ["all_games", "moved_games"]:
            if result[group]:
                result[group]["current_miss"] = result[group]["stage_8_miss"]
    show(results, verdict)
    for result in results.values():
        for group in ["all_games", "moved_games"]:
            if result[group]:
                del result[group]["stage_8_miss"]
    RESULTS.write_text(json.dumps({"versions": results, "rule": verdict}, indent=1) + "\n")
    predictions.round(4).to_csv(PREDICTIONS, index=False)


if __name__ == "__main__":
    main()
