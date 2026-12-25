"""Turn a player's row into a projection: volume x efficiency.

Volume is the team's expected carries, targets or passes, times the player's share.
Efficiency is what he gains on each one. Every weight comes from earlier seasons, and
ridge regression pulls the weights toward zero, as in stage 8.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd
from sklearn.linear_model import QuantileRegressor

from src.prop_volume import add_frozen_inputs
from src.props import RATES

MIN_GAMES = 4  # earlier games a player needs
PENALTY = 100  # the same as in stages 4, 5 and 8, not tuned


@dataclass(frozen=True)
class Market:
    name: str
    label: str
    positions: tuple
    volume: str
    rate: str
    least_volume: float  # last-8 average needed for the main group
    pulls: tuple  # how strongly to pull efficiency to average, strongest first


MARKETS = [
    Market("rushing_yards", "RB rushing yards", ("RB",), "carries", "yards_per_carry", 8, (400, 150, 50)),
    Market("receiving_yards", "WR/TE receiving yards", ("WR", "TE"), "targets", "yards_per_target", 4, (300, 100, 30)),
    Market("receptions", "WR/TE receptions", ("WR", "TE"), "targets", "catch_rate", 4, (300, 100, 30)),
    Market("passing_yards", "QB passing yards", ("QB",), "attempts", "yards_per_attempt", 0, (1500, 500, 150)),
]  # fmt: skip


@dataclass(frozen=True)
class Settings:
    share_weight: float  # how much the newest game counts in a player's share
    pull: float  # pulls his efficiency to average, as if he had this much average work


SHARE_WEIGHTS = [0.10, 0.20, 0.30]


def list_settings(market):
    """A tie goes to the earlier one, so the most cautious come first."""
    return [Settings(w, pull) for pull, w in product(market.pulls, SHARE_WEIGHTS)]


# --- Who counts -------------------------------------------------------------


def main_group(rows, market):
    """Players who usually get enough work to have a prop line."""
    enough = rows[f"last8_{market.volume}"] >= market.least_volume
    return rows["position"].isin(market.positions) & (rows["games"] >= MIN_GAMES) & enough


def expanded_group(rows, market):
    """Players below the cutoff who take a starting spot because someone is out."""
    is_position = rows["position"].isin(market.positions) & (rows["position"] != "QB")
    return is_position & rows["moving_up"] & (rows["games"] >= 1) & ~main_group(rows, market)


# --- Fitting ----------------------------------------------------------------


def fit_ridge(inputs, target, weights=None, penalty=PENALTY):
    """Weighted ridge regression. The constant isn't pulled toward zero."""
    x, y = inputs.to_numpy(dtype=float), np.asarray(target, dtype=float)
    w = np.ones(len(y)) if weights is None else np.asarray(weights, dtype=float)
    w = w / w.mean()
    center = np.average(x, axis=0, weights=w)
    spread = np.sqrt(np.average((x - center) ** 2, axis=0, weights=w))
    spread[spread == 0] = 1
    scaled = (x - center) / spread
    constant = np.average(y, weights=w)
    solved = np.linalg.solve(
        (scaled.T * w) @ scaled + penalty * np.eye(x.shape[1]), (scaled.T * w) @ (y - constant)
    )
    return {
        "constant": float(constant),
        "inputs": {
            name: {"weight": float(a), "center": float(b), "spread": float(c)}
            for name, a, b, c in zip(inputs.columns, solved, center, spread)
        },
    }


def apply_ridge(model, inputs):
    return model["constant"] + sum(
        (inputs[name] - v["center"]) / v["spread"] * v["weight"]
        for name, v in model["inputs"].items()
    )


def team_inputs(rows, market, use_lines=True):
    volume = market.volume
    names = [f"team_{volume}", f"opponent_{volume}"]
    if use_lines:
        names += ["our_margin", "our_total"]
    return rows[names + ["wind"]]


def share_inputs(rows, market):
    volume = market.volume
    if volume == "attempts":
        return rows[["share_attempts"]]
    return rows[[f"share_{volume}", f"extra_{volume}", "starter", "questionable"]].assign(
        is_te=(rows["position"] == "TE").astype(float)
    )


def own_rate(rows, market, pull, averages):
    """His own efficiency, pulled toward the average for his position."""
    gained, volume = RATES[market.rate]
    average = rows["position"].map(averages)
    return (rows[f"faded_{gained}"] + pull * average) / (rows[f"faded_{volume}"] + pull)


def rate_inputs(rows, market, pull, averages, use_lines=True):
    inputs = pd.DataFrame(
        {
            "own": own_rate(rows, market, pull, averages),
            "team": rows[f"team_{market.rate}"],
            "opponent": rows[f"opponent_{market.rate}"],
            "wind": rows["wind"],
            "is_te": (rows["position"] == "TE").astype(float),
        }
    )
    return inputs.assign(our_total=rows["our_total"]) if use_lines else inputs


def add_extra(inputs, rows, part, extra):
    """Add a kept matchup idea's columns to one part of the model."""
    return inputs.assign(**{column: rows[column] for name, column in extra if name == part})


def fit_market(rows, market, settings, use_lines=True, extra=(), volume_penalty=PENALTY):
    """Learn a market from past rows, which need their results.

    `volume_penalty` is how strongly the volume weights are pulled to zero. Stage 14 tests it.
    """
    gained, volume = RATES[market.rate]
    rows = rows[main_group(rows, market) | expanded_group(rows, market)]
    done, work = rows[f"actual_{gained}"], rows[f"actual_{volume}"]
    groups = rows["position"]
    averages = (done.groupby(groups).sum() / work.groupby(groups).sum()).to_dict()

    teams = rows.drop_duplicates(["game_id", "team"])
    model = {
        "averages": averages,
        "pull": settings.pull,
        "share_weight": settings.share_weight,
        "use_lines": use_lines,
        "extra": [list(pair) for pair in extra],
    }
    model["team"] = fit_ridge(
        add_extra(team_inputs(teams, market, use_lines), teams, "team", extra),
        teams[f"team_actual_{volume}"],
        penalty=volume_penalty,
    )
    model["share"] = fit_ridge(
        add_extra(share_inputs(rows, market), rows, "share", extra),
        work / rows[f"team_actual_{volume}"],
        penalty=volume_penalty,
    )
    worked = work > 0
    model["rate"] = fit_ridge(
        add_extra(
            rate_inputs(rows, market, settings.pull, averages, use_lines), rows, "rate", extra
        )[worked],
        done[worked] / work[worked],
        weights=work[worked],
    )
    # Big games pull the average up, so learn the middle result, which a line resembles.
    parts = project_parts(rows, market, model)
    middle = QuantileRegressor(quantile=0.5, alpha=0, solver="highs")
    middle.fit((parts["volume"] * parts["rate"]).to_numpy().reshape(-1, 1), done)
    model["middle"] = {"constant": float(middle.intercept_), "slope": float(middle.coef_[0])}
    return model


def project_parts(rows, market, model):
    """Return the expected volume and efficiency."""
    if "share_averages" in model:  # the stage 14 version, which has inputs of its own
        rows = add_frozen_inputs(rows, market.volume, model["share_averages"])
    extra, use_lines = model["extra"], model["use_lines"]
    inputs = {
        "team": team_inputs(rows, market, use_lines),
        "share": share_inputs(rows, market),
        "rate": rate_inputs(rows, market, model["pull"], model["averages"], use_lines),
    }
    team, share, rate = [
        apply_ridge(model[part], add_extra(table, rows, part, extra))
        for part, table in inputs.items()
    ]
    share = share.clip(0, 1)
    return pd.DataFrame({"volume": team * share, "rate": rate.clip(lower=0)})


def project(rows, market, model):
    """Return each player's volume, efficiency, average and middle result."""
    parts = project_parts(rows, market, model)
    mean = parts["volume"] * parts["rate"]
    middle = model["middle"]["constant"] + model["middle"]["slope"] * mean
    return parts.assign(mean=mean, projection=middle.clip(lower=0))


# --- Scoring ----------------------------------------------------------------


def bootstrap_games(gains, games, repeats=10_000, seed=0):
    """Return a 95% range for the average gain, drawing whole games at random.

    Players in the same game are linked, so drawing players would look too certain.
    """
    table = pd.DataFrame({"gain": np.asarray(gains), "game": np.asarray(games)})
    table = table.groupby("game")["gain"].agg(["sum", "size"]).to_numpy(dtype=float)
    random = np.random.default_rng(seed)
    averages = []
    for _ in range(repeats // 500):
        drawn = table[random.integers(0, len(table), size=(500, len(table)))].sum(axis=1)
        averages.append(drawn[:, 0] / drawn[:, 1])
    low, high = np.percentile(np.concatenate(averages), [2.5, 97.5])
    return float(low), float(high)
