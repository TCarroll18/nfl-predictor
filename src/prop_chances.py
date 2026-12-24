"""Turn a projection into the chance of going over a line.

First learn how far results usually land from the projection, which grows with its size.
Then give those misses a shape. Three shapes are compared, all learned from past games.
"""

import numpy as np
from scipy import stats

from src.prop_models import fit_ridge

SHAPES = ["normal", "gamma", "history"]
STEPS = 199  # how finely "history" remembers past misses


def typical_miss(projection, model):
    size = model["constant"] + model["slope"] * np.asarray(projection, dtype=float)
    return np.maximum(size, model["least"])


def fit_chances(rows, actual, shape):
    """Learn the misses from past projections. `rows` needs `projection` and `mean`."""
    projection, actual = rows["projection"].to_numpy(), np.asarray(actual, dtype=float)
    center = rows["mean"].to_numpy() if shape == "gamma" else projection
    miss = actual - center
    # For a bell curve, the average miss is about 0.8 of the standard deviation.
    line = fit_ridge(rows[["projection"]], np.abs(miss) * np.sqrt(np.pi / 2), penalty=0)
    part = line["inputs"]["projection"]
    slope = part["weight"] / part["spread"]
    model = {
        "shape": shape,
        "constant": line["constant"] - slope * part["center"],
        "slope": slope,
        "least": float(0.25 * np.std(miss)),
    }
    if shape == "history":
        scaled = miss / typical_miss(projection, model)
        steps = np.linspace(0, 1, STEPS + 2)[1:-1]
        model["steps"] = np.quantile(scaled, steps).round(5).tolist()
    return model


def chance_above(rows, value, model):
    """The chance that the result is above `value`."""
    projection = rows["projection"].to_numpy(dtype=float)
    spread = typical_miss(projection, model)
    value = np.asarray(value, dtype=float)
    if model["shape"] == "normal":
        return stats.norm.sf((value - projection) / spread)
    if model["shape"] == "gamma":
        mean = np.maximum(rows["mean"].to_numpy(dtype=float), 0.1)
        return stats.gamma.sf(np.maximum(value, 0), (mean / spread) ** 2, scale=spread**2 / mean)
    steps = np.linspace(0, 1, STEPS + 2)[1:-1]
    return 1 - np.interp((value - projection) / spread, model["steps"], steps)


def chance_of_over(rows, line, model):
    """The chance of going over, leaving out a push. It never reaches 0% or 100%.

    Results are whole numbers, so over 50.5 means 51 or more, and over 50 also does.
    """
    line = np.asarray(line, dtype=float)
    over = chance_above(rows, np.floor(line) + 0.5, model)
    under = 1 - chance_above(rows, np.ceil(line) - 0.5, model)
    return np.clip(over / (over + under), 0.01, 0.99)


def practice_line(rows, market_name):
    """No real lines exist before 2023, so use his last-8 median as a half number."""
    return np.floor(rows[f"last8_median_{market_name}"]) + 0.5
