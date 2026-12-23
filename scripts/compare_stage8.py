"""Stage 8: test the margin and the total on 2018-2022, then freeze them.

Every season is predicted from earlier seasons only, and the total's settings
are chosen from earlier seasons too. Nothing after 2022 is loaded.
Run from the project folder: python -m scripts.compare_stage8
"""

import json

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.save_stage6_predictions import CHOSEN, SAVED
from src.candidates import fit_logistic
from src.data import clean_games
from src.epa import load_plays, summarize_epa
from src.evaluate import bootstrap_range
from src.inputs import ALL_INPUTS, build_inputs
from src.scores import (
    RECENT_GAMES,
    SETTINGS,
    TOTAL_INPUTS,
    add_total_inputs,
    fit_margin,
    fit_total,
    predict_margin,
    predict_total,
    previous_games_average,
    summarize_scoring,
)

TEST_YEARS = list(range(2018, 2023))
LAST_SEASON = 2022
FIRST_AVERAGE_SEASON = 2015
FIRST_TRAINING_SEASON = 2016
SEASONS_NEEDED = 4
LIKELY = 0.80  # the likely range should hold 8 games in 10
RESULTS = OUTPUTS / "stage8_results.json"
PREDICTIONS = OUTPUTS / "stage8_2018_2022_predictions.csv"
FROZEN = OUTPUTS / "stage8_settings.json"

MODEL, ALL_EARLIER, RECENT, MARKET = "model", "all_earlier", "recent_267", "market"
METHODS = [MODEL, ALL_EARLIER, RECENT, MARKET]


def load_history(last_season, last_date=None):
    """Every game since 2014, with its result, stadium and betting lines.

    2014 is only used for the average of the previous 267 games. `last_date`
    leaves out later games, so a result can be repeated exactly.
    """
    schedule = nfl.load_schedules(list(range(2014, last_season + 1))).to_pandas()
    extra = schedule.set_index("game_id")[["stadium_id", "spread_line", "total_line"]]
    games = clean_games(schedule).join(extra, on="game_id")
    if last_date is not None:
        games = games[games["kickoff"] < pd.Timestamp(last_date) + pd.Timedelta(days=1)]
    return games.assign(
        margin=games["home_score"] - games["away_score"],
        total=games["home_score"] + games["away_score"],
    )


def build_tables(last_season, last_date=None):
    """Return {update weight: every game since 2016, with all the inputs}."""
    history = load_history(last_season, last_date)
    summary = summarize_epa(load_plays(range(2014, last_season + 1)), drop_lopsided=False)
    history["plays"] = history["game_id"].map(summary.groupby("game_id")["off_plays"].sum())
    history = history.assign(
        recent_total=previous_games_average(history, "total"),
        recent_margin=previous_games_average(history, "margin"),
        recent_plays=previous_games_average(history, "plays"),
    )
    history = history[history["season"] >= 2015].reset_index(drop=True)
    scoring = summarize_scoring(history, summary)

    # The win model's inputs, which include the frozen EPA ratings.
    inputs = build_inputs(last_season, last_date).set_index("game_id")
    ratings = [f"{p}_{s}_epa_rating" for p in ["home", "away"] for s in ["off", "def"]]
    wanted = list(dict.fromkeys(ALL_INPUTS + ratings))
    history = history.join(inputs[wanted], on="game_id")

    tables = {}
    for weight in sorted({setting.update_weight for setting in SETTINGS}):
        table = add_total_inputs(history, scoring, weight)
        # 2015 only lets the averages settle.
        table = table[table["season"] >= FIRST_TRAINING_SEASON]
        if table[TOTAL_INPUTS + ALL_INPUTS + ["recent_total"]].isna().any().any():
            raise ValueError("Some games are missing an input.")
        tables[weight] = table
    return history, tables


def miss(predicted, actual):
    return (predicted - actual).abs()


def predict_total_season(tables, setting, season):
    """Predict one season's totals from every earlier season."""
    table = tables[setting.update_weight]
    model = fit_total(table[table["season"] < season], setting.penalty)
    return predict_total(table[table["season"] == season], model)


def check_settings(tables, last_season):
    """Every setting's misses, by season, predicting each from earlier ones."""
    actual = next(iter(tables.values()))["total"]
    return {
        season: [
            miss(predicted, actual[predicted.index]).to_numpy()
            for predicted in (predict_total_season(tables, s, season) for s in SETTINGS)
        ]
        for season in range(FIRST_TRAINING_SEASON + 1, last_season + 1)
    }


def choose_setting(misses, seasons):
    """Return the setting with the lowest average miss in `seasons`."""
    averages = [
        np.concatenate([misses[season][i] for season in seasons]).mean()
        for i in range(len(SETTINGS))
    ]
    return SETTINGS[int(np.argmin(averages))]


def predict_all(history, tables):
    """Predict each test season, with the averages and betting lines beside it."""
    misses = check_settings(tables, LAST_SEASON)
    table = next(iter(tables.values()))  # the win model's inputs are in every table
    seasons, chosen = [], {}
    for season in TEST_YEARS:
        earlier = history[history["season"].between(FIRST_AVERAGE_SEASON, season - 1)]
        training, test = table[table["season"] < season], table[table["season"] == season]
        win_model = fit_logistic(training)
        win_chance = pd.Series(win_model(test), index=test.index)
        points = fit_margin(win_model(training), training["margin"])
        setting = choose_setting(misses, range(FIRST_TRAINING_SEASON + 1, season))
        chosen[str(season)] = vars(setting) | {"points_per_log_odds": points}
        seasons.append(
            test.assign(
                win_chance=win_chance,
                margin_model=predict_margin(win_chance, points),
                margin_all_earlier=earlier["margin"].mean(),
                margin_recent_267=test["recent_margin"],
                margin_market=test["spread_line"],
                total_model=predict_total_season(tables, setting, season),
                total_all_earlier=earlier["total"].mean(),
                total_recent_267=test["recent_total"],
                total_market=test["total_line"],
            )
        )
    return pd.concat(seasons), chosen, misses


def check_win_chances(predicted):
    """Stop unless these are the win chances saved in stage 6."""
    saved = pd.read_csv(SAVED).set_index("game_id")[CHOSEN]
    if set(saved.index) != set(predicted["game_id"]):
        raise ValueError("These aren't the same games as in stage 6.")
    gap = (predicted.set_index("game_id")["win_chance"] - saved).abs().max()
    if not gap < 1e-6:
        raise ValueError(f"Win chances differ from stage 6 by up to {gap}.")


def summarize(predicted, what):
    """Average miss for each method, by season and overall."""
    misses = pd.DataFrame(
        {name: miss(predicted[f"{what}_{name}"], predicted[what]) for name in METHODS}
    )
    by_season = misses.groupby(predicted["season"]).mean()
    gains = {}
    for name in [ALL_EARLIER, RECENT, MARKET]:
        gain = misses[name] - misses[MODEL]
        low, high = bootstrap_range(gain)
        gains[name] = {
            "gain": float(gain.mean()), "low": low, "high": high,
            "seasons_won": int((by_season[name] > by_season[MODEL]).sum()),
        }  # fmt: skip
    return {
        "games": len(predicted),
        "average_miss": {k: float(v) for k, v in misses.mean().items()},
        "by_season": {
            str(season): {"games": int((predicted["season"] == season).sum())}
            | {k: float(v) for k, v in row.items()}
            for season, row in by_season.iterrows()
        },
        "model_gain_over": gains,
    }


def judge_total(report):
    """Apply the rule in CLAUDE.md, which was fixed before any results."""
    main = report["model_gain_over"][ALL_EARLIER]
    checks = {
        "beats_all_earlier_average": main["gain"] > 0,
        "beats_previous_267_games": report["model_gain_over"][RECENT]["gain"] > 0,
        "wins_at_least_4_seasons": main["seasons_won"] >= SEASONS_NEEDED,
        "range_excludes_zero": main["low"] > 0,
    }
    return {**checks, "passed": all(checks.values())}


def likely_range(predicted, what):
    """How far off the model was in 8 of 10 games, in points either way."""
    misses = miss(predicted[f"{what}_{MODEL}"], predicted[what])
    return float(misses.quantile(LIKELY))


def freeze(tables, misses, predicted, passed):
    """Fit both on 2016-2022, with the total's best settings on 2018-2022."""
    setting = choose_setting(misses, TEST_YEARS)
    table = tables[setting.update_weight]
    win_model = fit_logistic(table)
    return {
        "version": "margin-total-v1",
        "trained_on": "2016-2022",
        "margin": {
            "points_per_log_odds": fit_margin(win_model(table), table["margin"]),
            "likely_range": likely_range(predicted, "margin"),
        },
        "total": {
            "passed": passed,
            "shown": "model" if passed else "market",
            "update_weight": setting.update_weight,
            "penalty": setting.penalty,
            "recent_games": RECENT_GAMES,
            "likely_range": likely_range(predicted, "total"),
            **fit_total(table, setting.penalty),
        },
    }


def show(what, report):
    print(f"\n=== {what}: average miss in points, {report['games']} games ===")
    table = pd.DataFrame(report["by_season"]).T
    table.loc["All"] = {"games": report["games"], **report["average_miss"]}
    print(table.round(2).to_string())
    for name, gain in report["model_gain_over"].items():
        print(
            f"Model's gain over {name}: {gain['gain']:+.3f} "
            f"({gain['low']:+.3f} to {gain['high']:+.3f}), "
            f"{gain['seasons_won']} of {len(report['by_season'])} seasons"
        )


def main():
    history, tables = build_tables(LAST_SEASON)
    if history["season"].max() > LAST_SEASON:
        raise ValueError(f"This may not use seasons after {LAST_SEASON}.")
    predicted, chosen, misses = predict_all(history, tables)
    check_win_chances(predicted)

    reports = {what: summarize(predicted, what) for what in ["margin", "total"]}
    verdict = judge_total(reports["total"])
    for what, report in reports.items():
        show(what, report)
    print("\nChosen for each season:\n" + pd.DataFrame(chosen).T.to_string())
    print("\nTotal model against the rule:", json.dumps(verdict, indent=2))

    frozen = freeze(tables, misses, predicted, verdict["passed"])
    RESULTS.write_text(
        json.dumps({**reports, "total_rule": verdict, "settings_by_season": chosen}, indent=2)
        + "\n"
    )
    FROZEN.write_text(json.dumps(frozen, indent=2) + "\n")
    columns = ["game_id", "season", "week", "away_team", "home_team", "win_chance", "margin", "total"]
    columns += [f"{what}_{name}" for what in ["margin", "total"] for name in METHODS]
    predicted[columns].to_csv(PREDICTIONS, index=False)
    print("\nFrozen:", json.dumps(frozen, indent=2))


if __name__ == "__main__":
    main()
