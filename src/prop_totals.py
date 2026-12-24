"""Build a game's total points from player projections.

It uses the second version of the projections, which never sees our spread or total.
Each team's projected yards become points, and the two teams are added together.
"""

import pandas as pd

from src.prop_models import MARKETS, apply_ridge, fit_ridge, project

YARDS = ["passing_yards", "rushing_yards", "receiving_yards"]
PENALTY = 100  # the same as the other ridge regressions, not tuned


def add_up_yards(tables, models):
    """Return each team's projected QB, RB, and WR/TE yards in each game.

    `tables` maps each share weight to its rows. Everyone available counts, not only
    players with a prop line. A team whose QB has never played gets a blank.
    """
    found = []
    for market in MARKETS:
        if market.name not in YARDS:
            continue
        model = models[market.name]
        rows = tables[model["share_weight"]]
        rows = rows[rows["position"].isin(market.positions)]
        mean = project(rows, market, model)["mean"]
        found.append(mean.groupby([rows["game_id"], rows["team"]]).sum().rename(market.name))
    return pd.concat(found, axis=1)


def fit_points(yards, points_over_average):
    """Learn how many points, compared with recent scoring, the yards are worth."""
    usual = yards.mean()
    model = fit_ridge(yards.fillna(usual), points_over_average, penalty=PENALTY)
    return model | {"usual": usual.to_dict()}


def predict_points(yards, model):
    """Points compared with recent scoring. A blank counts as a usual amount."""
    return apply_ridge(model, yards.fillna(model["usual"]))


def add_teams(points, recent_totals):
    """Return {game: total}. `recent_totals` is the league's recent average total."""
    both = points.groupby(level="game_id").agg(["sum", "size"])
    both = both[both["size"] == 2]["sum"]
    return {game: float(recent_totals[game] + value) for game, value in both.items()}
