"""Stage 10: test the projections on 2018-2022, one market at a time.

Every season is predicted from earlier seasons only, and settings are chosen on earlier
seasons too. Nothing after 2022 is loaded.

Run from the project folder: python -m scripts.compare_props
"""

import json
from concurrent.futures import ProcessPoolExecutor

import nflreadpy as nfl
import numpy as np
import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.make_stage10_lines import SAVED as LINES
from src.data import load_games
from src.players import FIRST_PLAYER_SEASON, load_statuses
from src.prop_models import (
    MARKETS,
    SHARE_WEIGHTS,
    bootstrap_games,
    expanded_group,
    fit_market,
    list_settings,
    main_group,
    project,
)
from src.props import (
    FIRST_HISTORY_SEASON,
    RATES,
    add_results,
    build_rows,
    clean_weekly_charts,
    load_player_games,
    load_starting_qbs,
    rate_teams,
    summarize_teams,
)

LAST_SEASON = 2022
TEST_YEARS = list(range(2018, LAST_SEASON + 1))
SEASONS_NEEDED = 4
BARS = {"last8_average": "last8", "last8_median": "last8_median"}
RESULTS = OUTPUTS / "stage10_results.json"


def load_everything():
    """Return what `build_rows` needs, for games through 2022."""
    seasons = list(range(FIRST_HISTORY_SEASON, LAST_SEASON + 1))
    games = load_games(seasons)
    player_games = load_player_games(seasons)
    recent = list(range(FIRST_PLAYER_SEASON, LAST_SEASON + 1))
    lines = pd.read_csv(LINES).set_index("game_id")
    forecasts = pd.read_csv(OUTPUTS / "stage9_forecasts.csv").dropna(subset=["wind_knots"])
    return {
        "games": games,
        "player_games": player_games,
        "statuses": load_statuses(recent, games),
        "charts": clean_weekly_charts(nfl.load_depth_charts(recent).to_pandas()),
        "qbs": load_starting_qbs(recent),
        "ratings": rate_teams(games, summarize_teams(player_games)),
        "lines": {row.Index: (row.home_margin, row.total) for row in lines.itertuples()},
        "wind": dict(zip(forecasts["game_id"], forecasts["wind_knots"])),
    }


def build_tables(data):
    """Return {share weight: every player's row, with his result}."""
    return {
        weight: add_results(build_rows(**data, share_weight=weight), data["player_games"])
        for weight in SHARE_WEIGHTS
    }


def predict_season(tables, market, settings, season, use_lines=True):
    table = tables[settings.share_weight]
    model = fit_market(table[table["season"] < season], market, settings, use_lines)
    test = table[(table["season"] == season) & table["position"].isin(market.positions)]
    return test.join(project(test, market, model))


def choose(misses, seasons):
    """Return the position of the setting with the lowest average miss in `seasons`."""
    if not seasons:
        return 0  # the most cautious
    return int(np.argmin([np.concatenate([m[s] for s in seasons]).mean() for m in misses]))


def predict_market(tables, market, use_lines=True):
    """Return the predictions for 2018-2022, and the settings used each season."""
    settings = list_settings(market)
    predicted = {
        season: [predict_season(tables, market, s, season, use_lines) for s in settings]
        for season in TEST_YEARS
    }
    misses = [
        {
            season: (t["projection"] - t[f"actual_{market.name}"]).abs()[main_group(t, market)]
            for season, t in ((season, predicted[season][i]) for season in TEST_YEARS)
        }
        for i in range(len(settings))
    ]
    picks = {s: choose(misses, [y for y in TEST_YEARS if y < s]) for s in TEST_YEARS}
    final = settings[choose(misses, TEST_YEARS)]
    table = pd.concat([predicted[season][picks[season]] for season in TEST_YEARS])
    return table, {str(s): vars(settings[i]) for s, i in picks.items()}, final


def average_misses(table, market):
    """Average misses for the final number, the volume and the efficiency."""
    gained, volume = RATES[market.rate]
    rows = {"players": len(table), "games": table["game_id"].nunique()}
    actual = table[f"actual_{market.name}"]
    rows["final"] = {"model": float((table["projection"] - actual).abs().mean())} | {
        bar: float((table[f"{start}_{market.name}"] - actual).abs().mean())
        for bar, start in BARS.items()
    }
    work = table[f"actual_{volume}"]
    rows["volume"] = {
        "model": float((table["volume"] - work).abs().mean()),
        "last8_average": float((table[f"last8_{volume}"] - work).abs().mean()),
    }
    worked = table[(work > 0) & (table[f"last8_{volume}"] > 0)]
    rate = worked[f"actual_{gained}"] / worked[f"actual_{volume}"]
    usual = worked[f"last8_{gained}"] / worked[f"last8_{volume}"]
    rows["efficiency"] = {
        "model": float((worked["rate"] - rate).abs().mean()),
        "last8_average": float((usual - rate).abs().mean()),
    }
    return rows


def compare(table, market):
    """Check the main group against the pass rule."""
    actual = table[f"actual_{market.name}"]
    model_miss = (table["projection"] - actual).abs()
    against = {}
    for bar, start in BARS.items():
        gain = (table[f"{start}_{market.name}"] - actual).abs() - model_miss
        low, high = bootstrap_games(gain, table["game_id"])
        seasons = gain.groupby(table["season"]).mean()
        against[bar] = {
            "gain": float(gain.mean()),
            "low": low,
            "high": high,
            "seasons_won": int((seasons > 0).sum()),
            "gain_by_season": {str(s): float(v) for s, v in seasons.items()},
        }
    passed = all(
        a["gain"] > 0 and a["seasons_won"] >= SEASONS_NEEDED and a["low"] > 0
        for a in against.values()
    )
    return against, passed


def report_market(table, market, settings, final):
    main, expanded = table[main_group(table, market)], table[expanded_group(table, market)]
    against, passed = compare(main, market)
    return {
        "label": market.label,
        "passed": passed,
        "against": against,
        "main_group": average_misses(main, market)
        | {"by_season": {str(s): average_misses(t, market) for s, t in main.groupby("season")}},
        "expanded_role": average_misses(expanded, market) if len(expanded) else None,
        "settings_used": settings,
        "final_settings": vars(final),
    }


def show(report):
    print(f"\n{report['label']}: {'PASSED' if report['passed'] else 'FAILED'}")
    for group in ["main_group", "expanded_role"]:
        r = report[group]
        if r is None:
            continue
        print(f"  {group}: {r['players']} players' games")
        for part in ["final", "volume", "efficiency"]:
            print(f"    {part:<11}" + "  ".join(f"{k} {v:.3f}" for k, v in r[part].items()))
    for bar, a in report["against"].items():
        print(
            f"  gain over {bar}: {a['gain']:.3f} ({a['low']:.3f} to {a['high']:.3f}), "
            f"won {a['seasons_won']} of 5"
        )
    print(f"  final settings: {report['final_settings']}")


def check_market(tables, market):
    table, settings, final = predict_market(tables, market)
    return report_market(table, market, settings, final)


def main():
    tables = build_tables(load_everything())
    with ProcessPoolExecutor(max_workers=len(MARKETS)) as pool:  # one process per market
        reports = list(pool.map(check_market, [tables] * len(MARKETS), MARKETS))
    for report in reports:
        show(report)
    saved = {market.name: report for market, report in zip(MARKETS, reports)}
    RESULTS.write_text(json.dumps(saved, indent=1) + "\n")


if __name__ == "__main__":
    main()
