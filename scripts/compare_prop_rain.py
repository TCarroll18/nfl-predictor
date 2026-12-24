"""Stage 12: test forecast rain in the four player projections, on 2018-2022.

It uses stage 10's rule for a new idea and the settings stage 10 already chose. Every season
is predicted from earlier seasons. Nothing after 2022 is loaded.

Run from the project folder: python -m scripts.compare_prop_rain
"""

import json
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from scripts.compare_prop_matchups import judge
from scripts.compare_props import OUTPUTS, RESULTS, TEST_YEARS, build_tables, load_everything
from scripts.save_past_rain import PAST_RAIN
from src.prop_models import MARKETS, Settings, fit_market, main_group, project
from src.weather_total import RAIN, rain_input

SAVED = OUTPUTS / "stage12_props_results.json"
EXTRA = (("team", RAIN), ("rate", RAIN))  # how much a team throws or runs, and how well
RAINY = 50


def add_rain(tables):
    rain = pd.read_csv(PAST_RAIN).set_index("game_id")
    values = rain_input(rain["chance"], rain["kind"])
    return {
        weight: table.assign(**{RAIN: table["game_id"].map(values).fillna(0.0)})
        for weight, table in tables.items()
    }


def predict_all(tables, market, chosen, extra):
    seasons = []
    for season in TEST_YEARS:
        settings = Settings(**chosen[str(season)])
        table = tables[settings.share_weight]
        model = fit_market(table[table["season"] < season], market, settings, extra=extra)
        test = table[(table["season"] == season) & table["position"].isin(market.positions)]
        seasons.append(test.join(project(test, market, model)))
    return pd.concat(seasons)


def check_market(tables, market, phase_b):
    before = predict_all(tables, market, phase_b["settings_used"], ())
    after = predict_all(tables, market, phase_b["settings_used"], EXTRA)
    use = main_group(before, market)
    actual = before[f"actual_{market.name}"]
    miss = [float((rows["projection"] - actual)[use].abs().mean()) for rows in [before, after]]
    if abs(miss[0] - phase_b["main_group"]["final"]["model"]) > 1e-6:
        raise ValueError(f"{market.label} doesn't repeat the stage 10 result.")
    rainy = use & (before[RAIN] >= RAINY)
    move = (after["projection"] - before["projection"])[rainy]
    return judge(before, after, market) | {
        "miss_before": miss[0],
        "miss_after": miss[1],
        "rainy_players": int(rainy.sum()),
        "rainy_games": int(before["game_id"][rainy].nunique()),
        "average_move_when_rainy": float(move.mean()),
        "rainy_miss_before": float((before["projection"] - actual)[rainy].abs().mean()),
        "rainy_miss_after": float((after["projection"] - actual)[rainy].abs().mean()),
    }


def main():
    phase_b = json.loads(RESULTS.read_text())
    tables = add_rain(build_tables(load_everything()))
    with ProcessPoolExecutor(max_workers=len(MARKETS)) as pool:
        found = pool.map(
            check_market, [tables] * len(MARKETS), MARKETS, [phase_b[m.name] for m in MARKETS]
        )
        results = {market.name: result for market, result in zip(MARKETS, found)}
    SAVED.write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
