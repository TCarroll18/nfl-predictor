"""How far a player's result could land from our projection, and the chance he goes over a line.

It learns from our own past misses, by outputs/star_rules.md. Version A only knows the stat and the
size of the projection. Version B also lets the game and the player move the range or change its
width. Nothing here changes a projection, and no sportsbook line is used to learn anything.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.prop_models import (
    MARKETS,
    PENALTY,
    Market,
    apply_ridge,
    expanded_group,
    fit_ridge,
    main_group,
)
from src.prop_new import QB_RUSHING, STATS, latest_before
from src.props import RATE_FADE, RECENT

A, B = "A", "B"
STEPS = 201  # percentiles kept for the shape
LEAST_WIDTH = 0.25  # of the average width
WIDEST = 2.0  # version B can double or halve the width
LEAST_CHANCE = 0.01


@dataclass(frozen=True)
class Stat:
    name: str
    market: Market
    workload: str  # what "how much it varies" is measured on
    depth: str | None  # the depth of target column, if it applies


MAIN_STATS = {market.name: market for market in MARKETS}
ALL_STATS = [
    Stat("rushing_yards", MAIN_STATS["rushing_yards"], "carries", None),
    Stat("receiving_yards", MAIN_STATS["receiving_yards"], "targets", "depth_targets"),
    Stat("receptions", MAIN_STATS["receptions"], "targets", "depth_targets"),
    Stat("passing_yards", MAIN_STATS["passing_yards"], "attempts", "depth_attempts"),
    Stat("rb_receptions", STATS[0].market, "targets", "depth_targets"),
    Stat("rb_receiving_yards", STATS[1].market, "targets", "depth_targets"),
    Stat("qb_rushing_yards", QB_RUSHING, "carries", None),
]
STAT = {stat.name: stat for stat in ALL_STATS}
INPUTS = ["our_margin", "our_total", "matchup", "wind", "depth", "workload", "varies", "missing", "questionable"]


# --- What was known before kickoff ---------------------------------------------------

AIR = {"targets": "receiving_air_yards", "attempts": "passing_air_yards"}


def describe_past(player_games, stats, kickoffs):
    """Each player's depth of target and how much his work varies, after each of his games.

    `stats` has the official air yards. Join it with `latest_before`, so a game never sees itself.
    """
    key = ["game_id", "player_id"]
    air = stats.drop_duplicates(key).set_index(key)[list(AIR.values())]
    games = player_games[["game_id", "player_id", "carries", "targets", "attempts"]].join(air, on=key)
    games = games.fillna(dict.fromkeys(AIR.values(), 0.0))
    games["kickoff"] = games["game_id"].map(kickoffs)
    games = games.dropna(subset=["kickoff"]).sort_values("kickoff", kind="stable").reset_index(drop=True)
    by_player = games.groupby("player_id")
    result = games[["player_id", "kickoff"]].copy()
    for volume, yards in AIR.items():
        # The newest game counts most, as in his own efficiency.
        work, gained = (
            by_player[column].transform(lambda s: s.ewm(alpha=RATE_FADE, adjust=False).mean())
            for column in [volume, yards]
        )
        result[f"depth_{volume}"] = (gained / work).where(work > 0)
    for volume in ["carries", "targets", "attempts"]:
        recent = by_player[volume].rolling(RECENT, min_periods=1)
        average, spread = (getattr(recent, name)(**options).droplevel(0).sort_index()
                           for name, options in [("mean", {}), ("std", {"ddof": 0})])  # fmt: skip
        result[f"varies_{volume}"] = (spread / average).where(average > 0)
    return result


def add_past(rows, past):
    """Join what was known about each player before his game kicked off."""
    return latest_before(rows, past)


def is_replacing(rows, stat):
    """Whether he is stepping in for his team's main back or receiver."""
    if stat.market.volume == "attempts":
        return pd.Series(False, index=rows.index)
    return expanded_group(rows, stat.market) & rows[f"main_out_{stat.market.volume}"].astype(bool)


def can_rate(rows, stat):
    """The players who can get stars: the main group, and expanded roles that aren't Skip."""
    market = stat.market
    return main_group(rows, market) | (expanded_group(rows, market) & ~is_replacing(rows, stat))


def find_inputs(rows, stat):
    """Version B's inputs. A blank becomes the average when the range is worked out."""
    is_qb_rushing = stat.market == QB_RUSHING
    is_qb = stat.market.volume == "attempts"
    matchup = "opponent_runs" if is_qb_rushing else f"opponent_{stat.market.rate}"
    return pd.DataFrame(
        {
            "our_margin": rows["our_margin"],
            "our_total": rows["our_total"],
            "matchup": rows[matchup],
            "wind": rows["wind"],
            "depth": rows[stat.depth] if stat.depth else np.nan,
            "workload": rows["volume"],
            "varies": rows[f"varies_{stat.workload}"],
            "missing": rows["main_out_targets"] if is_qb else rows[f"extra_{stat.market.volume}"],
            "questionable": rows["questionable"],
        }
    ).astype(float)


# --- Learning -------------------------------------------------------------------------


def root(values):
    return np.sqrt(np.clip(np.asarray(values, dtype=float), 0, None))


def fit_line(x, y):
    slope, constant = np.polyfit(x, y, 1)
    return {"constant": float(constant), "slope": float(slope)}


def apply_line(line, x):
    return line["constant"] + line["slope"] * x


def find_shape(z):
    return [float(v) for v in np.quantile(z, np.linspace(0, 1, STEPS))]


def fit_shared(projection, actual):
    """Version A: center, width and shape from the size of the projection alone."""
    x, y = root(projection), root(actual)
    model = {"version": A, "center": fit_line(x, y)}
    miss = y - apply_line(model["center"], x)
    model["width"] = fit_line(x, np.abs(miss))
    model["least_width"] = float(LEAST_WIDTH * np.abs(miss).mean())
    model["shape"] = find_shape(miss / find_width(model, x))
    return model


def find_width(model, x):
    return np.maximum(apply_line(model["width"], x), model["least_width"])


def fit_leaning(projection, actual, inputs):
    """Version B: version A, moved and stretched by what is known about the game and the player."""
    model = fit_shared(projection, actual)
    x, y = root(projection), root(actual)
    width = find_width(model, x)
    averages = inputs.mean().fillna(0.0)
    inputs = inputs.fillna(averages)
    z = (y - apply_line(model["center"], x)) / width
    move = fit_ridge(inputs, z, penalty=PENALTY)
    left = np.abs(z - apply_ridge(move, inputs).to_numpy())
    stretch = fit_ridge(inputs, left / left.mean(), penalty=PENALTY)
    model |= {"version": B, "averages": averages.to_dict(), "move": move, "stretch": stretch}
    centers, widths = place(model, projection, inputs)
    return model | {"shape": find_shape((y - centers) / widths)}


def place(model, projection, inputs=None):
    """Return each player's (center, width), in square roots."""
    x = root(projection)
    center, width = apply_line(model["center"], x), find_width(model, x)
    if model["version"] == B:
        inputs = inputs.fillna(model["averages"])
        center = center + width * apply_ridge(model["move"], inputs).to_numpy()
        width = width * np.clip(apply_ridge(model["stretch"], inputs).to_numpy(), 1 / WIDEST, WIDEST)
    return center, width


# --- Using it --------------------------------------------------------------------------


def share_over(model, center, width, number):
    """The share of outcomes above a number, before allowing for a push."""
    steps = np.linspace(0, 1, STEPS)
    shape = np.maximum.accumulate(np.asarray(model["shape"]) + np.arange(STEPS) * 1e-12)
    return 1 - np.interp((root(number) - center) / width, shape, steps)


def chance_over(model, center, width, line, times=1.0):
    """The chance of going over a line. On a whole number, a push is left out.

    `times` moves the whole range, such as 1.024 for a projection with the cornerbacks boost.
    """
    line = np.asarray(line, dtype=float)
    over = share_over(model, center, width, (np.floor(line) + 0.5) / times)
    under = 1 - share_over(model, center, width, (np.ceil(line) - 0.5) / times)
    both = over + under
    return np.clip(np.where(both > 0, over / np.where(both > 0, both, 1), 0.5), LEAST_CHANCE, 1 - LEAST_CHANCE)


def find_quantiles(model, center, width, shares=(0.25, 0.75), times=1.0):
    """Such as his likely range: the middle half of outcomes. Never below zero."""
    steps = np.linspace(0, 1, STEPS)
    return [np.clip(center + width * np.interp(s, steps, model["shape"]), 0, None) ** 2 * times for s in shares]


def find_leans(model, inputs):
    """How much each input moves the center, in widths. Up is toward the over."""
    inputs = inputs.fillna(model["averages"])
    return pd.DataFrame(
        {name: (inputs[name] - v["center"]) / v["spread"] * v["weight"] for name, v in model["move"]["inputs"].items()}
    )
