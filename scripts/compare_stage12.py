"""Stage 12: test a weather and QB adjustment to the stage 8 total, on 2018-2022.

The rule and inputs were fixed first, in outputs/stage12_definitions.md. Every season is
predicted from earlier seasons only. Nothing after 2022 is loaded.

Run from the project folder:
    python -m scripts.compare_stage12 check    (checks the inputs, scores nothing)
    python -m scripts.compare_stage12
"""

import json
import sys

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.compare_stage8 import PREDICTIONS as STAGE_8
from scripts.compare_stage8 import RESULTS as STAGE_8_RESULTS
from scripts.compare_stage8 import SEASONS_NEEDED, TEST_YEARS
from scripts.run_stage9 import FORECASTS as WINDS
from scripts.save_past_rain import PAST_RAIN
from src.data import clean_games
from src.epa import PLAY_COLUMNS, EpaSettings, run_epa_ratings, summarize_epa
from src.evaluate import bootstrap_range
from src.qb import QB_PLAY_COLUMNS, QbSettings, run_qb_ratings, summarize_qb_games
from src.scores import (
    FIXED_DOMES,
    SETTINGS,
    TotalSettings,
    add_total_inputs,
    fit_total,
    predict_total,
    previous_games_average,
    summarize_scoring,
)
from src.signals import WINDY_KNOTS, find_new_starters
from src.weather_total import (
    INPUTS,
    QB,
    RAIN,
    WIND,
    adjust,
    fit_adjustment,
    rain_input,
    wind_input,
)

FIRST_SEASON = 2000  # 1999 has no kickoff times
FIRST_LEARNING_SEASON = 2006  # the first with forecasts
LAST_SEASON = 2022
# Closed before 2016, so stage 8's list doesn't have them.
OLDER_DOMES = ["BUF01", "DET99", "IND99", "MIN00", "SAN00", "SEA98"]
VERSIONS = {"wind": [WIND], "rain": [RAIN], "qb_change": [QB], "together": INPUTS}
RESULTS = OUTPUTS / "stage12_results.json"
PREDICTIONS = OUTPUTS / "stage12_2018_2022_predictions.csv"


# --- The base total ------------------------------------------------------------


def load_everything():
    seasons = list(range(FIRST_SEASON, LAST_SEASON + 1))
    schedule = nfl.load_schedules(seasons).to_pandas()
    games = clean_games(schedule).join(
        schedule.set_index("game_id")["stadium_id"], on="game_id"
    )
    games["total"] = games["home_score"] + games["away_score"]
    columns = list(dict.fromkeys(PLAY_COLUMNS + QB_PLAY_COLUMNS))
    plays = pd.concat(
        [nfl.load_pbp([season]).select(columns).to_pandas() for season in seasons],
        ignore_index=True,
    )
    has_plays = games["game_id"].isin(plays["game_id"])
    print(f"{len(games)} games. Left out because they have no plays: {(~has_plays).sum()}.")
    return games[has_plays].reset_index(drop=True), plays


def build_base_tables(games, summary, first):
    """Return {update weight: games from `first` + 2 on, with stage 8's six inputs}.

    As in stage 8, the first season only starts the league averages, and the second only
    lets the ratings settle.
    """
    history = games[games["season"] >= first].reset_index(drop=True)
    history["plays"] = history["game_id"].map(summary.groupby("game_id")["off_plays"].sum())
    history = history.assign(
        recent_total=previous_games_average(history, "total"),
        recent_plays=previous_games_average(history, "plays"),
    )
    history = history[history["season"] > first].reset_index(drop=True)
    epa = json.loads((OUTPUTS / "epa_settings.json").read_text())
    if epa["drop_lopsided"]:
        raise ValueError("Stage 8 uses every play.")
    rated = run_epa_ratings(
        history, summary,
        EpaSettings(epa["update_weight"], epa["season_reset"], epa["adjust_for_opponent"]),
    )  # fmt: skip
    scoring = summarize_scoring(history, summary)
    tables = {}
    for weight in sorted({setting.update_weight for setting in SETTINGS}):
        table = add_total_inputs(rated, scoring, weight)
        table["fixed_dome"] = table["stadium_id"].isin(FIXED_DOMES + OLDER_DOMES).astype(float)
        tables[weight] = table[table["season"] > first + 1]
    return tables


def predict_base(tables, setting, season):
    """One season's totals, from every earlier season in the tables."""
    table = tables[setting.update_weight]
    model = fit_total(table[table["season"] < season], setting.penalty)
    test = table[table["season"] == season]
    return pd.Series(predict_total(test, model).to_numpy(), index=test["game_id"])


def check_stage_8(games, summary, saved):
    """Stop unless this code repeats the saved stage 8 totals."""
    tables = build_base_tables(games, summary, 2014)
    chosen = json.loads(STAGE_8_RESULTS.read_text())["settings_by_season"]
    gaps = []
    for season in TEST_YEARS:
        setting = TotalSettings(
            chosen[str(season)]["update_weight"], chosen[str(season)]["penalty"]
        )
        totals = predict_base(tables, setting, season)
        gaps.append((totals - saved[totals.index]).abs().max())
    print(f"Stage 8 totals repeated. Largest difference: {max(gaps):.9f} points.")
    if not max(gaps) < 1e-6:
        raise ValueError("This code doesn't repeat the stage 8 totals.")


def predict_older_seasons(tables):
    """The base totals for 2006-2017, each season's settings chosen on earlier ones."""
    actual = next(iter(tables.values())).set_index("game_id")["total"]
    first = int(next(iter(tables.values()))["season"].min())
    predicted, misses, chosen = {}, {}, {}
    for season in range(first + 1, TEST_YEARS[0]):
        predicted[season] = [predict_base(tables, setting, season) for setting in SETTINGS]
        misses[season] = [(p - actual[p.index]).abs().to_numpy() for p in predicted[season]]
        if season < FIRST_LEARNING_SEASON:
            continue
        averages = [
            np.concatenate([misses[s][i] for s in misses if s < season]).mean()
            for i in range(len(SETTINGS))
        ]
        chosen[season] = int(np.argmin(averages))
    return pd.concat([predicted[season][i] for season, i in chosen.items()])


# --- The three inputs ------------------------------------------------------------


def rate_qb_changes(games, plays, first):
    """Both starters' changes added up, with the win model's frozen settings."""
    live = json.loads((OUTPUTS / "live_settings.json").read_text())["default"]
    games = games[games["season"] >= first].reset_index(drop=True)
    qb_games = summarize_qb_games(plays[plays["season"] >= first])
    rated, _ = run_qb_ratings(
        games, qb_games, live["qb_starting_value"], QbSettings(**live["qb"])
    )
    return (rated["home_qb_change"] + rated["away_qb_change"]).set_axis(rated["game_id"])


def add_adjustment_inputs(games, plays):
    """Add wind, rain and QB change, and whether the game is one this stage is about."""
    winds = pd.read_csv(WINDS).set_index("game_id")["wind_knots"]
    rain = pd.read_csv(PAST_RAIN).set_index("game_id")
    qb = rate_qb_changes(games, plays, FIRST_SEASON)
    live = rate_qb_changes(games, plays, FIRST_LEARNING_SEASON)  # as the win model does
    recent = games[games["season"] >= TEST_YEARS[0]]["game_id"]
    print(f"QB change, 2018-2022: largest difference from the win model's history "
          f"{(qb - live)[recent].abs().max():.5f} (typical size {qb[recent].std():.3f}).")  # fmt: skip
    ids = games["game_id"]
    knots, chance = ids.map(winds), ids.map(rain["chance"])
    return games.assign(
        **{
            WIND: wind_input(knots),
            RAIN: rain_input(chance, ids.map(rain["kind"])),
            QB: ids.map(qb),
        },
        is_affected=(knots >= WINDY_KNOTS) | (chance >= 50) | find_new_starters(games),
    )


def build_table():
    """Return every game from 2006 to 2022, with its base total and the three inputs."""
    games, plays = load_everything()
    if games["season"].max() > LAST_SEASON:
        raise ValueError(f"This may not use seasons after {LAST_SEASON}.")
    summary = summarize_epa(plays, drop_lopsided=False)
    saved = pd.read_csv(STAGE_8).set_index("game_id")["total_model"]
    check_stage_8(games, summary, saved)
    older = predict_older_seasons(build_base_tables(games, summary, FIRST_SEASON))
    base = pd.concat([older, saved])
    games = add_adjustment_inputs(games, plays)
    games = games[games["season"] >= FIRST_LEARNING_SEASON].reset_index(drop=True)
    games["base_total"] = games["game_id"].map(base)
    if games[["base_total", QB]].isna().any().any():
        raise ValueError("Some games have no base total or QB change.")
    return games.assign(miss=games["total"] - games["base_total"])


def show_inputs(games):
    """Counts and sizes only, with nothing about results."""
    test = games[games["season"].isin(TEST_YEARS)]
    print(f"{len(games)} games, {len(test)} in 2018-2022, {int(test['is_affected'].sum())} of "
          "them ones this stage is about.")  # fmt: skip
    print(games[INPUTS].describe().round(3).to_string())


# --- The test ----------------------------------------------------------------------


def predict_version(games, names):
    """Return the points each input adds in each test season, learned from earlier ones."""
    parts = []
    for season in TEST_YEARS:
        model = fit_adjustment(games[games["season"] < season], names)
        parts.append(adjust(games[games["season"] == season], model))
    return pd.concat(parts)


def compare(test, new_total):
    """The new total against the stage 8 one."""
    before = (test["base_total"] - test["total"]).abs()
    after = (new_total - test["total"]).abs()
    gain = before - after
    low, high = bootstrap_range(gain)
    seasons = gain.groupby(test["season"]).mean()
    return {
        "games": len(test),
        "stage_8_miss": float(before.mean()),
        "new_miss": float(after.mean()),
        "gain": float(gain.mean()),
        "low": low,
        "high": high,
        "seasons_won": int((seasons > 0).sum()),
        "gain_by_season": {str(s): float(v) for s, v in seasons.items()},
    }


def judge(result):
    """Apply the rule in CLAUDE.md, which was fixed before any results."""
    checks = {
        "lower_average_miss": result["gain"] > 0,
        "wins_at_least_4_seasons": result["seasons_won"] >= SEASONS_NEEDED,
        "range_excludes_zero": result["low"] > 0,
    }
    return {**checks, "passed": all(checks.values())}


def describe_moves(points):
    """How far an adjustment moves the totals."""
    return {
        "average_size": float(points.abs().mean()),
        "lowest": float(points.min()),
        "highest": float(points.max()),
        "games_moved_1_point": int((points.abs() >= 1).sum()),
    }


def run_test(games):
    test = games[games["season"].isin(TEST_YEARS)]
    affected = test["is_affected"]
    results, predictions = {}, test[["game_id", "season", "total", "base_total", "is_affected"]]
    for version, names in VERSIONS.items():
        parts = predict_version(games, names)
        new_total = test["base_total"] + parts.sum(axis=1)
        results[version] = {
            "all_games": compare(test, new_total),
            "affected_games": compare(test[affected], new_total[affected]),
            "other_games": compare(test[~affected], new_total[~affected]),
            "moves": {name: describe_moves(parts[name]) for name in names}
            | {"all": describe_moves(parts.sum(axis=1))},
            # Learned on every season through 2022, to show what each input is worth.
            "points": fit_adjustment(games, names),
        }
        predictions = predictions.assign(**{f"total_{version}": new_total})
    return results, judge(results["together"]["all_games"]), predictions


def show(results, verdict):
    for version, result in results.items():
        print(f"\n=== {version} ===")
        for group in ["all_games", "affected_games", "other_games"]:
            r = result[group]
            print(f"{group:<15}{r['games']:>5} games: {r['stage_8_miss']:.3f} -> {r['new_miss']:.3f}, "
                  f"gain {r['gain']:+.3f} ({r['low']:+.3f} to {r['high']:+.3f}), "
                  f"{r['seasons_won']} of 5 seasons")  # fmt: skip
        print("points:", json.dumps(result["points"]))
        print("moves:", json.dumps(result["moves"]))
    print("\nBy season:", json.dumps(results["together"]["all_games"]["gain_by_season"]))
    print("Together against the rule:", json.dumps(verdict, indent=1))


def main():
    options = sys.argv[1:]
    if options not in ([], ["check"]):
        sys.exit("The only option is check")
    games = build_table()
    show_inputs(games)
    if options:
        return
    results, verdict, predictions = run_test(games)
    RESULTS.write_text(json.dumps({"versions": results, "rule": verdict}, indent=1) + "\n")
    predictions.round(4).to_csv(PREDICTIONS, index=False)
    show(results, verdict)


if __name__ == "__main__":
    main()
