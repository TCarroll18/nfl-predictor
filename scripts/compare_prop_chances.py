"""Stage 10: choose the shape behind each chance of going over, then freeze it.

Tuned on 2018-2022 with practice lines, because no real prop lines exist before 2023.
Every season is predicted from earlier seasons only. The chances stay off the website
until they are tested once on real lines.

Run from the project folder: python -m scripts.compare_prop_chances
"""

import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from scripts.compare_props import OUTPUTS, RESULTS, TEST_YEARS, build_tables, load_everything
from src.evaluate import log_loss_per_game, win_rate_range
from src.prop_chances import SHAPES, chance_of_over, fit_chances, practice_line
from src.prop_models import MARKETS, Settings, bootstrap_games, fit_market, main_group, project

SAVED = OUTPUTS / "stage10_chances_results.json"
FROZEN = OUTPUTS / "stage10_chances.json"


def project_main(tables, market, settings, last_training_season):
    """Fit through a season. Return the main group's rows with their projections."""
    table = tables[settings.share_weight]
    table = table[table["position"].isin(market.positions)]
    model = fit_market(table[table["season"] <= last_training_season], market, settings)
    table = table[main_group(table, market)]
    return table.join(project(table, market, model))


def predict_chances(tables, market, chosen):
    """Return every main-group row in 2018-2022, with each shape's chance."""
    result = []
    for season in TEST_YEARS:
        rows = project_main(tables, market, Settings(**chosen[str(season)]), season - 1)
        past, test = rows[rows["season"] < season], rows[rows["season"] == season]
        line = practice_line(test, market.name)
        chances = {
            shape: chance_of_over(test, line, fit_chances(past, past[f"actual_{market.name}"], shape))
            for shape in SHAPES
        }
        past_overs = past[f"actual_{market.name}"] > practice_line(past, market.name)
        result.append(
            test[["game_id", "season"]].assign(
                over=test[f"actual_{market.name}"] > line, usual=past_overs.mean(), **chances
            )
        )
    return pd.concat(result)


def calibration(chance, over):
    """Compare each group's average chance with how often it went over."""
    groups = pd.cut(chance, [0, 0.35, 0.45, 0.55, 0.65, 1], labels=False)
    rows = []
    for number in sorted(groups.unique()):
        use = groups == number
        low, high = win_rate_range(over[use])
        rows.append(
            {"players": int(use.sum()), "predicted": float(chance[use].mean()),
             "actual": float(over[use].mean()), "low": low, "high": high}
        )  # fmt: skip
    return rows


def check_market(tables, market, phase_b):
    found = predict_chances(tables, market, phase_b["settings_used"])
    losses = {name: log_loss_per_game(found[name], found["over"]) for name in [*SHAPES, "usual"]}
    averages = {name: float(loss.mean()) for name, loss in losses.items()}
    best = min(SHAPES, key=averages.get)
    gain = losses["usual"] - losses[best]
    low, high = bootstrap_games(gain, found["game_id"])
    by_season = pd.Series(gain, index=found.index).groupby(found["season"]).mean()

    # The frozen version learns from 2017-2022, like the frozen projections.
    rows = project_main(tables, market, Settings(**phase_b["final_settings"]), max(TEST_YEARS))
    frozen = fit_chances(rows, rows[f"actual_{market.name}"], best)
    return {
        "label": market.label,
        "players": len(found),
        "log_loss": averages,
        "chosen": best,
        "gain_over_usual_rate": {"gain": float(np.mean(gain)), "low": low, "high": high,
                                 "seasons_won": int((by_season > 0).sum())},
        "calibration": calibration(found[best], found["over"]),
    }, frozen  # fmt: skip


def main():
    phase_b = json.loads(RESULTS.read_text())
    markets = [market for market in MARKETS if phase_b[market.name]["passed"]]
    tables = build_tables(load_everything())
    with ProcessPoolExecutor(max_workers=len(MARKETS)) as pool:
        found = list(
            pool.map(check_market, [tables] * len(markets), markets, [phase_b[m.name] for m in markets])
        )
    results = {market.name: result for market, (result, _) in zip(markets, found)}
    frozen = {market.name: model for market, (_, model) in zip(markets, found)}
    SAVED.write_text(json.dumps(results, indent=1) + "\n")
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")
    for r in results.values():
        losses = "  ".join(f"{name} {loss:.4f}" for name, loss in r["log_loss"].items())
        print(f"\n{r['label']}: {losses}  -> {r['chosen']}  {r['gain_over_usual_rate']}")
        for row in r["calibration"]:
            print(f"  said {row['predicted']:.1%}, was {row['actual']:.1%} ({row['players']})")


if __name__ == "__main__":
    main()
