"""Adjust the stage 8 total for forecast wind, forecast rain and QB changes.

New total = stage 8 total + adjustment. The adjustment is learned from how far earlier
totals missed. The definitions are fixed in outputs/stage12_definitions.md.
"""

import numpy as np
import pandas as pd

MPH_PER_KNOT = 1.151
CALM = 10  # mph. Wind up to this counts as none.
PENALTY = 100  # the same as in the other ridge regressions, not tuned
WIND, RAIN, QB = "wind", "rain", "qb_change"
INPUTS = [WIND, RAIN, QB]


def wind_input(knots):
    """Forecast mph above 10. Stays blank without a forecast."""
    return (knots * MPH_PER_KNOT - CALM).clip(lower=0)


def rain_input(chance, kind):
    """The chance of rain, 0 to 100. A forecast of snow counts as no rain."""
    return chance.where(kind != "snow", 0.0).astype(float).where(chance.notna())


def fit_adjustment(games, names):
    """Learn how many points each input moves the total, from the base total's misses.

    `games` needs the inputs and `miss`, the real total minus the base total. A blank input
    counts as average, so it has no effect. The constant is only used while learning:
    applying it would shift every total, whatever the weather.
    """
    columns = games[names]
    center = columns.mean()
    filled = (columns - center).fillna(0.0)
    spread = np.sqrt((filled**2).mean()).replace(0, 1)
    scaled = (filled / spread).to_numpy()
    target = games["miss"].to_numpy(dtype=float)
    weights = np.linalg.solve(
        scaled.T @ scaled + PENALTY * np.eye(len(names)), scaled.T @ (target - target.mean())
    )
    return {
        name: {"points": float(w / spread[name]), "average": float(center[name])}
        for name, w in zip(names, weights)
    }


def adjust(games, model):
    """Return the points each input adds to each game's total, one column each."""
    return pd.DataFrame(
        {
            name: ((games[name] - v["average"]) * v["points"]).fillna(0.0)
            for name, v in model.items()
        },
        index=games.index,
    )
