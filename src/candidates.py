"""The stage 5 models. Each `fit_` function learns from past games only, and
returns a function that gives home win probabilities for other games.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np
import xgboost as xgb

from src.evaluate import games_to_score, home_wins, log_loss_per_game
from src.inputs import ALL_INPUTS, DIRECTIONS
from src.model import fit_elo_adjustment, fit_ridge_adjustment

PENALTY = 100  # the fixed ridge penalty from stage 4
UNPENALIZED = ["elo_log_odds", "qb_change"]
CHALLENGER_INPUTS = ["missing_regulars", "run_matchup"]


def drop_ties(games):
    """A tie has no winner to learn from."""
    return games[games["home_score"] != games["away_score"]]


def to_probability(log_odds):
    return 1 / (1 + np.exp(-np.asarray(log_odds, dtype=float)))


# --- The two earlier models -------------------------------------------------


def fit_default_log_odds(training):
    """Original Elo plus the QB change, as in stage 3."""
    weight = fit_elo_adjustment(training, ["qb_change"])[0]
    return lambda games: (
        games["elo_log_odds"].to_numpy() + weight * games["qb_change"].to_numpy()
    )


def fit_default(training):
    log_odds = fit_default_log_odds(training)
    return lambda games: to_probability(log_odds(games))


def fit_challenger(training):
    """The default plus missing regulars and the run matchup, as in stage 4."""
    training = drop_ties(training)
    base = fit_default_log_odds(training)
    spread = training[CHALLENGER_INPUTS].to_numpy().std(axis=0)
    weights = fit_ridge_adjustment(
        base(training),
        training[CHALLENGER_INPUTS].to_numpy() / spread,
        home_wins(training).to_numpy(),
        PENALTY,
    )
    return lambda games: to_probability(
        base(games) + games[CHALLENGER_INPUTS].to_numpy() / spread @ weights
    )


# --- (a) Logistic regression ------------------------------------------------


def fit_logistic_weights(training):
    """Learn one weight per input, for a typical change in that input.

    Elo and the QB change have already proved themselves, so they have no
    penalty. The other five are pulled toward zero, as in stage 4. There is no
    intercept, so two equal teams at a neutral site get exactly 50%.
    """
    training = drop_ties(training)
    inputs = training[ALL_INPUTS].to_numpy(dtype=float)
    spread = inputs.std(axis=0)
    penalties = np.array([0 if name in UNPENALIZED else PENALTY for name in ALL_INPUTS])
    weights = fit_ridge_adjustment(
        np.zeros(len(training)), inputs / spread, home_wins(training).to_numpy(), penalties
    )
    return weights, spread


def fit_logistic(training):
    weights, spread = fit_logistic_weights(training)
    return lambda games: to_probability(games[ALL_INPUTS].to_numpy() / spread @ weights)


# --- (b), (c) and (d) XGBoost -----------------------------------------------


@dataclass(frozen=True)
class BoostModel:
    inputs: tuple
    from_default: bool = False  # start from the default and learn a correction


BOOST_MODELS = {
    "(b) XGBoost, Elo + QB": BoostModel(("elo_log_odds", "qb_change")),
    "(c) XGBoost, all inputs": BoostModel(tuple(ALL_INPUTS)),
    "(d) XGBoost correction": BoostModel(tuple(ALL_INPUTS), from_default=True),
}

# From simplest to most flexible, because a tie goes to the earlier one:
# shallower trees, then fewer trees, then stronger regularization.
SETTINGS = [
    {"depth": depth, "trees": trees, "lambda": strength}
    for depth, trees, strength in product([1, 2], [100, 200, 400], [100, 10])
]


def fit_boost(training, model, setting):
    """Fit small trees that can only push in the sensible direction."""
    training = drop_ties(training)
    base = fit_default_log_odds(training) if model.from_default else None

    def to_matrix(games, **labels):
        matrix = xgb.DMatrix(games[list(model.inputs)].to_numpy(dtype=float), **labels)
        if base is not None:
            matrix.set_base_margin(base(games))
        return matrix

    parameters = {
        "objective": "binary:logistic",
        "max_depth": setting["depth"],
        "lambda": setting["lambda"],
        "eta": 0.05,  # each tree makes a small change
        "min_child_weight": 10,  # at least about 40 games in every leaf
        "monotone_constraints": tuple(DIRECTIONS[name] for name in model.inputs),
        "tree_method": "exact",
        "nthread": 1,
        "seed": 0,
    }
    if base is not None:
        parameters["base_score"] = 0.5  # add nothing to the default's log odds
    booster = xgb.train(
        parameters, to_matrix(training, label=home_wins(training)), setting["trees"]
    )
    return lambda games: booster.predict(to_matrix(games)).astype(float)


def check_settings(games, model, last_season):
    """Try every setting on each season from the second to `last_season`.

    Each season is predicted from earlier seasons only. Returns the log losses
    as {season: [one array of losses per setting]}.
    """
    losses = {}
    for season in range(games["season"].min() + 1, last_season + 1):
        training = games[games["season"] < season]
        checked = games_to_score(games[games["season"] == season])
        losses[season] = [
            log_loss_per_game(
                fit_boost(training, model, setting)(checked), home_wins(checked)
            )
            for setting in SETTINGS
        ]
    return losses


def choose_setting(losses, before):
    """Pick the best setting using only the seasons before `before`."""
    past = [by_setting for season, by_setting in losses.items() if season < before]
    averages = [np.concatenate(one_setting).mean() for one_setting in zip(*past)]
    return SETTINGS[int(np.argmin(averages))]  # the first one wins a tie
