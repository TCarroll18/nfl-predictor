"""Turn team ratings into a home win probability with logistic regression."""

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.evaluate import home_wins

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
