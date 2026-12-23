"""Compare the chosen model with the betting market, using saved predictions.

The market's chance comes from the moneylines with the bookmaker's margin
removed. It is a benchmark, never a model input. Nothing here is betting advice:
a good forecast isn't the same as a profitable bet.
"""

import numpy as np
import pandas as pd

from src.evaluate import (
    bootstrap_range,
    calibration_table,
    home_wins,
    log_loss,
    log_loss_per_game,
    score,
    win_rate_range,
)

MODEL = "Chosen: logistic, all inputs"
MARKET = "Betting favorite"

# How far apart the two chances are, in percentage points. Set before any results.
GAP_GROUPS = [(0, 5), (5, 10), (10, 100)]


def gap_in_points(games):
    """How far apart the two home win chances are, in percentage points."""
    return (games[MODEL] - games[MARKET]).abs() * 100


def compare_losses(games, chance, other):
    """Return how much lower the log loss of `chance` is than that of `other`."""
    home_won = home_wins(games)
    gains = log_loss_per_game(other, home_won) - log_loss_per_game(chance, home_won)
    low, high = bootstrap_range(gains)
    return {"gain": float(np.mean(gains)), "low": low, "high": high}


def compare_overall(games):
    """Log loss, accuracy and calibration for the model and the market."""
    home_won = home_wins(games)
    return {
        "games": len(games),
        "model": {k: float(v) for k, v in score(games[MODEL], games).items()},
        "market": {k: float(v) for k, v in score(games[MARKET], games).items()},
        "model_gain": compare_losses(games, games[MODEL], games[MARKET]),
        "calibration": {
            "model": calibration_table(games[MODEL], home_won),
            "market": calibration_table(games[MARKET], home_won),
        },
    }


def compare_by_gap(games):
    """For each size of disagreement, show which one was closer to the truth.

    `model_closer` is the share of games where the model gave the winner a
    better chance than the market did. `gain` also counts by how much.
    """
    gaps = gap_in_points(games)
    home_won = home_wins(games)
    model_closer = np.where(
        home_won, games[MODEL] > games[MARKET], games[MODEL] < games[MARKET]
    )
    rows = []
    for low, high in GAP_GROUPS:
        inside = ((gaps >= low) & (gaps < high)).to_numpy()
        if not inside.any():
            continue
        group = games[inside]
        closer_low, closer_high = win_rate_range(model_closer[inside])
        rows.append(
            {
                "group": f"{low}-{high}" if high < 100 else f"{low}+",
                "games": len(group),
                "model_log_loss": float(log_loss(group[MODEL], home_wins(group))),
                "market_log_loss": float(log_loss(group[MARKET], home_wins(group))),
                **compare_losses(group, group[MODEL], group[MARKET]),
                "model_closer": float(model_closer[inside].mean()),
                "model_closer_low": closer_low,
                "model_closer_high": closer_high,
            }
        )
    return rows


def blend(games, model_share):
    """A weighted average of the two chances. A share of 0 is the market alone."""
    return model_share * games[MODEL] + (1 - model_share) * games[MARKET]


def fit_blend(games):
    """Return the model's share, from 0% to 100%, with the lowest log loss."""
    home_won = home_wins(games)
    shares = np.arange(101) / 100
    return float(min(shares, key=lambda share: log_loss(blend(games, share), home_won)))


def biggest_disagreements(games, count=10):
    """Return the games where the model and the market were furthest apart."""
    order = gap_in_points(games).sort_values(ascending=False, kind="stable").index
    return games.loc[order[:count]]


def previous_starters(games):
    """Add the QB who started each team's previous game, if there was one."""
    sides = [
        games[["game_id", "kickoff", f"{side}_team", f"{side}_qb_name"]]
        .set_axis(["game_id", "kickoff", "team", "qb"], axis=1)
        .assign(side=side)
        for side in ["home", "away"]
    ]
    rows = pd.concat(sides).sort_values("kickoff", kind="stable")
    rows["previous"] = rows.groupby("team")["qb"].shift(1)
    wide = rows.pivot(index="game_id", columns="side", values="previous")
    return games.assign(
        home_previous_qb=games["game_id"].map(wide["home"]),
        away_previous_qb=games["game_id"].map(wide["away"]),
    )
