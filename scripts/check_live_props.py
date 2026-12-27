"""Check that the live code gives the same projections as the backtest code.

It pretends one past week hasn't been played yet, for a few weeks before 2023, and
compares every projection. Nothing is scored.

Run from the project folder: python -m scripts.check_live_props
"""

import json

import pandas as pd

from scripts.compare_prop_totals import FROZEN as POINTS
from scripts.compare_props import build_tables
from scripts.compare_prop_volume import load_inputs
from scripts.compare_prop_experience import load_rookie_seasons
from scripts.compare_prop_role import load_roles
from scripts.freeze_back_role import FROZEN as STAGE23
from scripts.freeze_prop_role import FROZEN as STAGE17
from scripts.freeze_props import FROZEN as MODELS
from scripts.predict_props import NEWER, pick_versions
from src.live_props import build_live_tables, project_players, project_totals, usual_rates
from src.prop_back_role import add_back_scores
from src.prop_role import add_role_scores
from src.prop_volume import add_records, find_young, latest_records

WEEKS = [(2019, 1), (2021, 9), (2022, 15), (2022, 20)]
LARGEST_GAP = 1e-6


def check_week(data, chances, rookies, roles, score, back, tables, models, shown, points, season, week):
    games = data["games"]
    upcoming = games[(games["season"] == season) & (games["week"] == week)]
    finished = games[games["kickoff"] < upcoming["kickoff"].min()]
    upcoming = upcoming.assign(home_score=None, away_score=None)
    live = build_live_tables(
        finished, upcoming, data["player_games"], data["statuses"], data["charts"], data["qbs"],
        data["lines"], data["wind"], list(tables),
    )  # fmt: skip
    records = latest_records(finished, data["player_games"], chances[["snap_share"]])
    live = {
        weight: table.join(records, on="player_id").assign(young=find_young(table, rookies))
        for weight, table in live.items()
    }
    both, known = pd.concat([finished, upcoming]), roles[roles["game_id"].isin(finished["game_id"])]
    live = add_back_scores(add_role_scores(live, both, known, score), both, known, back)
    usual = usual_rates(data["player_games"], finished, season)
    past = {w: t[t["game_id"].isin(upcoming["game_id"])] for w, t in tables.items()}
    # Rows for past games only cover those who then played, so compare those.
    key = ["game_id", "player_id", "market"]
    columns = ["projection", "volume", "efficiency", "last8_average", "last8_median"]
    now = project_players(live, shown, usual).set_index(key)
    then = project_players(past, shown, usual).set_index(key)
    if not then.index.isin(now.index).all():
        raise ValueError("The live code left out someone the backtest projected.")
    gap = (now.loc[then.index, columns] - then[columns]).abs().max().max()
    totals = project_totals(live, models["without_lines"], points, finished, upcoming)
    if len(totals) != len(upcoming) or not gap <= LARGEST_GAP:
        raise ValueError(f"Week {week} of {season} differs by up to {gap}.")
    groups = now["group"].value_counts().to_dict()
    print(f"{season} week {week}: {len(then)} projections match. Groups: {groups}")


def main():
    data, records, chances = load_inputs()
    rookies = load_rookie_seasons()
    tables = {w: add_records(t, records, chances) for w, t in build_tables(data).items()}
    tables = {w: t.assign(young=find_young(t, rookies)) for w, t in tables.items()}
    roles, score = load_roles(data)[0], json.loads(STAGE17.read_text())["role_score"]
    back = json.loads(STAGE23.read_text())["back_score"]
    tables = add_role_scores(tables, data["games"], roles, score)
    tables = add_back_scores(tables, data["games"], roles, back)
    models, points = json.loads(MODELS.read_text()), json.loads(POINTS.read_text())["points"]
    shown = pick_versions(models, [json.loads(path.read_text()) for path in NEWER])[0]
    for season, week in WEEKS:
        check_week(data, chances, rookies, roles, score, back, tables, models, shown, points, season, week)


if __name__ == "__main__":
    main()
