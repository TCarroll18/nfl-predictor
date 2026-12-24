"""Stage 11: a copy of the chosen model with a different injury input.

It is the same logistic regression, with the same penalties. Only
`missing_regulars` is swapped for the player-value input.
"""

import numpy as np

from src.candidates import PENALTY, UNPENALIZED, drop_ties, to_probability
from src.evaluate import home_wins
from src.inputs import ALL_INPUTS
from src.model import fit_ridge_adjustment

OLD_INPUT = "missing_regulars"
NEW_INPUT = "player_value_loss"
INJURY_INPUTS = [NEW_INPUT if name == OLD_INPUT else name for name in ALL_INPUTS]


def fit_weights(training, inputs):
    """Learn one weight per input, exactly as `fit_logistic_weights` does."""
    training = drop_ties(training)
    values = training[inputs].to_numpy(dtype=float)
    spread = values.std(axis=0)
    penalties = np.array([0 if name in UNPENALIZED else PENALTY for name in inputs])
    weights = fit_ridge_adjustment(
        np.zeros(len(training)), values / spread, home_wins(training).to_numpy(), penalties
    )
    return weights, spread


def fit_injury_model(training, inputs=INJURY_INPUTS):
    weights, spread = fit_weights(training, inputs)
    return lambda games: to_probability(games[inputs].to_numpy(dtype=float) / spread @ weights)
