"""Stage 10: test the player-based game total on 2018-2022, then freeze it.

It is compared with the stage 8 total, which stays the default whatever this shows.
Every season is predicted from earlier seasons only. Nothing after 2022 is loaded.

Run from the project folder: python -m scripts.compare_prop_totals
"""

import json
from concurrent.futures import ProcessPoolExecutor

import nflreadpy as nfl
import pandas as pd

from scripts.compare_props import OUTPUTS, RESULTS, TEST_YEARS, build_tables, load_everything
from scripts.compare_stage8 import PREDICTIONS as STAGE8
from scripts.freeze_props import FROZEN as MODELS
from src.data import clean_games
from src.evaluate import bootstrap_range
from src.prop_models import MARKETS, Settings, fit_market
from src.prop_totals import YARDS, add_teams, add_up_yards, fit_points, predict_points
from src.scores import previous_games_average

SAVED = OUTPUTS / "stage10_total_results.json"
FROZEN = OUTPUTS / "stage10_total.json"
FIRST_TRAINING_SEASON = 2017
RIVALS = {"stage8": "total_model", "all_earlier": "total_all_earlier",
          "recent_267": "total_recent_267", "market": "total_market"}  # fmt: skip


def load_points():
    """Return each team's points compared with recent scoring, and the recent average."""
    games = clean_games(nfl.load_schedules(list(range(2014, max(TEST_YEARS) + 1))).to_pandas())
    games = games.assign(total=games["home_score"] + games["away_score"])
    games = games.assign(recent=previous_games_average(games, "total"))
    sides = [
        games.assign(team=games[f"{side}_team"], points=games[f"{side}_score"] - games["recent"] / 2)
        for side in ["home", "away"]
    ]
    points = pd.concat(sides).set_index(["game_id", "team"])[["season", "points"]]
    return points, games.set_index("game_id")["recent"].to_dict()


def fit_total(tables, chosen, points, before):
    """Fit the yards and the points on seasons before `before`."""
    past = {w: t[t["season"] < before] for w, t in tables.items()}
    models = {
        market.name: fit_market(
            past[chosen[market.name]["share_weight"]], market,
            Settings(**chosen[market.name]), use_lines=False,
        )
        for market in MARKETS if market.name in YARDS
    }  # fmt: skip
    yards = add_up_yards(past, models)
    return models, fit_points(yards, points.loc[yards.index, "points"])


def predict_season(tables, chosen, points, recent, season):
    models, scoring = fit_total(tables, chosen, points, season)
    test = {w: t[t["season"] == season] for w, t in tables.items()}
    return add_teams(predict_points(add_up_yards(test, models), scoring), recent)


def compare(predicted, stage8):
    table = stage8.assign(players=stage8["game_id"].map(predicted))
    if table["players"].isna().any():
        raise ValueError(f"{table['players'].isna().sum()} games have no player-based total.")
    misses = {"players": (table["players"] - table["total"]).abs()}
    misses |= {name: (table[column] - table["total"]).abs() for name, column in RIVALS.items()}
    result = {"games": len(table), "average_miss": {k: float(v.mean()) for k, v in misses.items()}}
    result["gain_over"] = {}
    for name in RIVALS:
        gain = misses[name] - misses["players"]
        low, high = bootstrap_range(gain)
        seasons = gain.groupby(table["season"]).mean()
        result["gain_over"][name] = {
            "gain": float(gain.mean()), "low": low, "high": high,
            "seasons_won": int((seasons > 0).sum()),
            "gain_by_season": {str(s): float(v) for s, v in seasons.items()},
        }  # fmt: skip
    return result


def main():
    phase_b = json.loads(RESULTS.read_text())
    tables = build_tables(load_everything())
    points, recent = load_points()
    chosen = [
        {m.name: phase_b[m.name]["settings_used"][str(season)] for m in MARKETS}
        for season in TEST_YEARS
    ]
    count = len(TEST_YEARS)
    with ProcessPoolExecutor(max_workers=4) as pool:
        seasons = pool.map(
            predict_season, [tables] * count, chosen, [points] * count, [recent] * count, TEST_YEARS
        )
        predicted = {game: total for season in seasons for game, total in season.items()}
    result = compare(predicted, pd.read_csv(STAGE8))

    # The frozen version uses the frozen projections without our spread and total.
    models = json.loads(MODELS.read_text())["without_lines"]
    yards = add_up_yards(tables, models)
    scoring = fit_points(yards, points.loc[yards.index, "points"])
    SAVED.write_text(json.dumps(result, indent=1) + "\n")
    FROZEN.write_text(json.dumps({"version": "props-total-v1", "points": scoring}, indent=1) + "\n")
    print(result["average_miss"])
    for name, r in result["gain_over"].items():
        print(f"over {name}: {r['gain']:+.3f} ({r['low']:+.3f} to {r['high']:+.3f}), won {r['seasons_won']} of 5")
    print({k: round(v["weight"], 2) for k, v in scoring["inputs"].items()})


if __name__ == "__main__":
    main()
