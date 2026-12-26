"""Set the matchup label cutoffs for the stage 19 props, as set_matchup_cutoffs.py did.

They come from the main group in 2018-2022. It also checks that every projection's reasons add up.
Nothing is scored, and nothing after 2022 is loaded.

Run once from the project folder: python -m scripts.set_new_matchup_cutoffs
"""

import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import pandas as pd

from scripts.compare_new_props import build_table, load_new
from scripts.compare_props import TEST_YEARS
from scripts.freeze_new_props import FROZEN
from src.prop_models import main_group
from src.prop_new import STATS, list_starts, project_stat
from src.prop_new_live import NEW_CUTOFFS, explain_stat, ordinary_for_new
from src.prop_reasons import REASONS, find_cutoffs, label_matchup
from src.props import summarize_teams


def main():
    data, snaps, runs, qbs = load_new()
    games, teams = data["games"], summarize_teams(data["player_games"])
    starts, models = list_starts(games, qbs, runs), json.loads(FROZEN.read_text())["models"]
    ordinary = {
        key: ordinary_for_new(teams, starts, games[games["kickoff"] < start.normalize()], key[0])
        for key, start in games.groupby(["season", "week"])["kickoff"].min().items()
        if key[0] in TEST_YEARS
    }
    weights = sorted({model["share_weight"] for model in models.values()})
    with ProcessPoolExecutor(max_workers=len(weights)) as pool:
        tables = dict(zip(weights, pool.map(partial(build_table, data, snaps, runs, qbs), weights)))
    cutoffs = {}
    for stat in STATS:
        rows, model = tables[models[stat.name]["share_weight"]], models[stat.name]
        rows = rows[rows["season"].isin(TEST_YEARS) & rows["position"].isin(stat.market.positions)]
        rows = rows[main_group(rows, stat.market)]
        reasons = pd.concat(
            explain_stat(week_rows, stat, model, ordinary[key])
            for key, week_rows in rows.groupby(["season", "week"])
        ).loc[rows.index]
        projection = project_stat(rows, stat, model)["projection"]
        if not (reasons[REASONS].sum(axis=1) - projection).abs().max() < 1e-9:
            raise ValueError(f"{stat.name}: the reasons don't add up to the projection.")
        cutoffs[stat.name] = cut = find_cutoffs(reasons["opponent_share"])
        labels = reasons["opponent_share"].map(lambda share: label_matchup(share, cut))
        print(f"{stat.name}: {len(rows)} projections add up. {cut}")
        print("  " + ", ".join(f"{k} {v:.0%}" for k, v in labels.value_counts(normalize=True).items()))
    NEW_CUTOFFS.write_text(json.dumps(cutoffs, indent=1) + "\n")


if __name__ == "__main__":
    main()
