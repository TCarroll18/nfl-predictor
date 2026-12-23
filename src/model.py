"""Turn team ratings into a home win probability with logistic regression."""

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.evaluate import home_wins, log_loss

FIRST_TRAINING_SEASON = 2016  # 2015 only lets the ratings settle

# Three ways to describe a team with EPA, from least to most detailed.
EPA_FEATURES = {
    "net": ["net_epa_gap"],
    "off_def": ["off_epa_gap", "def_epa_gap"],
    "pass_rush": [
        "off_pass_epa_gap",
        "off_rush_epa_gap",
        "def_pass_epa_gap",
        "def_rush_epa_gap",
    ],
}


def add_features(games):
    """Add the model inputs. Each gap is the home rating minus the away rating."""
    features = {
        "at_home": (~games["neutral_site"]).astype(int),
        "elo_gap": games["home_rating"] - games["away_rating"],
    }
    for side in ["off", "def"]:
        for kind in ["epa", "pass_epa", "rush_epa"]:
            name = f"{side}_{kind}"
            features[f"{name}_gap"] = (
                games[f"home_{name}_rating"] - games[f"away_{name}_rating"]
            )
    # Defense is EPA allowed, where lower is better, so subtract it.
    features["net_epa_gap"] = features["off_epa_gap"] - features["def_epa_gap"]
    return games.assign(**features)


def fit_model(games, features):
    """Learn how much each input should count, using the given games."""
    # A tie has no winner to learn from.
    games = games[games["home_score"] != games["away_score"]]
    model = make_pipeline(
        # Put the inputs on a similar scale. Zero must keep meaning "no gap",
        # so don't shift them.
        StandardScaler(with_mean=False),
        # No intercept: equal teams at a neutral site should get exactly 50%.
        # alpha=0 turns off the usual penalty, which isn't needed for so few inputs.
        LogisticRegression(fit_intercept=False, alpha=0),
    )
    return model.fit(games[features], home_wins(games))


def predict_home_win(model, games, features):
    """Return the home win probability for each game."""
    # The second column is the chance of True, meaning a home win.
    return pd.Series(model.predict_proba(games[features])[:, 1], index=games.index)


def predict_season_by_season(games, features, seasons):
    """Predict each season with a model trained only on earlier seasons."""
    predictions = []
    for season in seasons:
        is_past = games["season"].between(FIRST_TRAINING_SEASON, season - 1)
        model = fit_model(games[is_past], features)
        this_season = games[games["season"] == season]
        predictions.append(predict_home_win(model, this_season, features))
    return pd.concat(predictions)


def add_adjustment(elo_prob, inputs, weights):
    """Shift the Elo probability up or down by the weighted inputs."""
    # Work in log odds, as logistic regression does, so that the result
    # always stays between 0% and 100%.
    elo_log_odds = np.log(elo_prob / (1 - elo_prob))
    return 1 / (1 + np.exp(-(elo_log_odds + inputs @ weights)))


def fit_elo_adjustment(games, features):
    """Learn a weight for each input while keeping original Elo fixed.

    There is no intercept, because Elo already includes home advantage. So
    when every input is zero, the prediction is exactly Elo's.
    """
    # A tie has no winner to learn from.
    games = games[games["home_score"] != games["away_score"]]
    inputs = games[features].to_numpy(dtype=float)
    home_won = home_wins(games).to_numpy()
    elo_prob = games["home_win_prob"].to_numpy()

    # Put the inputs on a similar scale, which makes the search reliable.
    scale = inputs.std(axis=0)
    scale[scale == 0] = 1

    def loss(weights):
        return log_loss(add_adjustment(elo_prob, inputs / scale, weights), home_won)

    # Start at zero, meaning "no adjustment", and search for the best weights.
    return minimize(loss, np.zeros(len(features))).x / scale


def predict_adjusted_elo_by_season(games, features, seasons):
    """Predict each season with an adjustment learned only on earlier seasons."""
    predictions = []
    for season in seasons:
        is_past = games["season"].between(FIRST_TRAINING_SEASON, season - 1)
        weights = fit_elo_adjustment(games[is_past], features)
        this_season = games[games["season"] == season]
        inputs = this_season[features].to_numpy(dtype=float)
        predictions.append(
            add_adjustment(this_season["home_win_prob"], inputs, weights)
        )
    return pd.concat(predictions)


def fit_ridge_adjustment(base_log_odds, inputs, home_won, penalty):
    """Learn a weight for each input, keeping the base model fixed.

    The penalty pulls weights toward zero, so an input needs real evidence to
    move a prediction. Inputs should already be on a similar scale. As with
    original Elo, there is no intercept.
    """
    weights = np.zeros(inputs.shape[1])
    # Newton's method: keep stepping toward the best weights until the steps
    # are tiny. This takes only a few rounds.
    for _ in range(50):
        prob = 1 / (1 + np.exp(-(base_log_odds + inputs @ weights)))
        slope = inputs.T @ (home_won - prob) - penalty * weights
        curve = (inputs.T * (prob * (1 - prob))) @ inputs
        step = np.linalg.solve(curve + penalty * np.eye(len(weights)), slope)
        weights = weights + step
        if np.abs(step).max() < 1e-8:
            break
    return weights
