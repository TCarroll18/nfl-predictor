"""Set the cutoffs for the matchup labels, from the main group in 2018-2022.

The top 10% of matchups are Strong plus, the next 15% Plus, the bottom 10% Strong minus
and the next 15% Minus. It also checks that every projection's reasons add up to it.
Nothing is scored, and no model changes. Nothing after 2022 is loaded.

Run once from the project folder: python -m scripts.set_matchup_cutoffs
"""

import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import pandas as pd

from scripts.compare_props import TEST_YEARS, load_everything
from scripts.freeze_props import FROZEN
from src.prop_models import MARKETS, expanded_group, main_group, project
from src.prop_reasons import (
    CUTOFFS,
    REASONS,
    explain,
    find_cutoffs,
    label_matchup,
    ordinary_values,
    round_reasons,
)
from src.props import build_rows, summarize_teams

LARGEST_GAP = 1e-9


def check_sums(rows, market, model, reasons):
    projection = project(rows, market, model)["projection"]
    if not (reasons[REASONS].sum(axis=1) - projection).abs().max() < LARGEST_GAP:
        raise ValueError(f"{market.label}: the reasons don't add up to the projection.")
    for row in reasons.to_dict("records"):
        shown = round_reasons(row, market.name)
        if abs(sum(shown[name] for name in REASONS) - shown["total"]) > LARGEST_GAP:
            raise ValueError(f"{market.label}: the rounded reasons don't add up.")


def explain_market(rows, ordinary, market, model):
    """Return every projected player's reasons, using what was known before each week."""
    rows = rows[main_group(rows, market) | expanded_group(rows, market)]
    reasons = pd.concat(
        explain(week_rows, market, model, ordinary[key])
        for key, week_rows in rows.groupby(["season", "week"])
    ).loc[rows.index]
    check_sums(rows, market, model, reasons)
    return reasons.assign(season=rows["season"], is_main=main_group(rows, market))


def main():
    data = load_everything()
    games, teams = data["games"], summarize_teams(data["player_games"])
    models = json.loads(FROZEN.read_text())["with_lines"]
    ordinary = {
        key: ordinary_values(teams, games[games["kickoff"] < start.normalize()], key[0])
        for key, start in games.groupby(["season", "week"])["kickoff"].min().items()
        if key[0] in TEST_YEARS
    }
    weights = sorted({model["share_weight"] for model in models.values()})
    with ProcessPoolExecutor(max_workers=len(weights)) as pool:
        build = partial(build_rows, **data, first_season=min(TEST_YEARS))
        built = [pool.submit(build, share_weight=weight) for weight in weights]
        tables = {weight: job.result() for weight, job in zip(weights, built)}

    cutoffs = {}
    for market in MARKETS:
        if market.name not in models:
            continue
        model = models[market.name]
        found = explain_market(tables[model["share_weight"]], ordinary, market, model)
        main_rows = found[found["is_main"]]
        cutoffs[market.name] = cut = find_cutoffs(main_rows["opponent_share"])
        labels = main_rows["opponent_share"].map(lambda share: label_matchup(share, cut))
        print(f"{market.label}: {len(found)} projections add up. {cut}")
        print("  " + ", ".join(f"{k} {v:.0%}" for k, v in labels.value_counts(normalize=True).items()))
    CUTOFFS.write_text(json.dumps(cutoffs, indent=1) + "\n")


if __name__ == "__main__":
    main()
