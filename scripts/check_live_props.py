"""Check that the live code gives the same projections as the backtest code.

It pretends one past week hasn't been played yet, for a few weeks before 2023, and
compares every projection. Nothing is scored.

Run from the project folder: python -m scripts.check_live_props
"""

import json


from scripts.compare_prop_totals import FROZEN as POINTS
from scripts.compare_props import build_tables, load_everything
from scripts.freeze_props import FROZEN as MODELS
from src.live_props import build_live_tables, project_players, project_totals, usual_rates

WEEKS = [(2019, 1), (2021, 9), (2022, 15), (2022, 20)]
LARGEST_GAP = 1e-6


def check_week(data, tables, models, points, season, week):
    games = data["games"]
    upcoming = games[(games["season"] == season) & (games["week"] == week)]
    finished = games[games["kickoff"] < upcoming["kickoff"].min()]
    upcoming = upcoming.assign(home_score=None, away_score=None)
    live = build_live_tables(
        finished, upcoming, data["player_games"], data["statuses"], data["charts"], data["qbs"],
        data["lines"], data["wind"], list(tables),
    )  # fmt: skip
    usual = usual_rates(data["player_games"], finished, season)
    past = {w: t[t["game_id"].isin(upcoming["game_id"])] for w, t in tables.items()}
    # Rows for past games only cover those who then played, so compare those.
    key = ["game_id", "player_id", "market"]
    columns = ["projection", "volume", "efficiency", "last8_average", "last8_median"]
    now = project_players(live, models["with_lines"], usual).set_index(key)
    then = project_players(past, models["with_lines"], usual).set_index(key)
    if not then.index.isin(now.index).all():
        raise ValueError("The live code left out someone the backtest projected.")
    gap = (now.loc[then.index, columns] - then[columns]).abs().max().max()
    totals = project_totals(live, models["without_lines"], points, finished, upcoming)
    if len(totals) != len(upcoming) or not gap <= LARGEST_GAP:
        raise ValueError(f"Week {week} of {season} differs by up to {gap}.")
    groups = now["group"].value_counts().to_dict()
    print(f"{season} week {week}: {len(then)} projections match. Groups: {groups}")


def main():
    data = load_everything()
    tables = build_tables(data)
    models, points = json.loads(MODELS.read_text()), json.loads(POINTS.read_text())["points"]
    for season, week in WEEKS:
        check_week(data, tables, models, points, season, week)


if __name__ == "__main__":
    main()
