"""Elo ratings: turn past results into a home win probability for each game."""

import math
from dataclasses import dataclass

STARTING_RATING = 1500


@dataclass
class EloSettings:
    """The four choices that control the model. They are tuned in step 3."""

    k: float  # how fast ratings change
    home_advantage: float  # rating points added to the home team
    use_margin: bool  # whether bigger wins move ratings more
    season_reset: float  # 0 = keep ratings, 1 = everyone back to 1500


def win_probability(rating_gap):
    """Chance of winning for a team rated `rating_gap` points above its opponent."""
    return 1 / (1 + 10 ** (-rating_gap / 400))


def margin_multiplier(home_margin, home_gap):
    """Return how much to scale an update, based on the size of the win."""
    # A tie counts as a 1-point margin. Otherwise log(0 + 1) = 0 would
    # cancel the update completely.
    margin = max(abs(home_margin), 1)

    # The logarithm gives diminishing returns: winning by 28 counts for more
    # than winning by 14, but not twice as much.
    size = math.log(margin + 1)

    # How far ahead the winner was rated before the game. A tie has no winner.
    if home_margin > 0:
        winner_gap = home_gap
    elif home_margin < 0:
        winner_gap = -home_gap
    else:
        winner_gap = 0

    # Strong favorites often win big, so shrink their updates a little.
    correction = 2.2 / (2.2 + 0.001 * winner_gap)
    return size * correction


def rating_change(home_score, away_score, home_gap, settings):
    """Return the points the home team gains, which the away team loses."""
    if home_score > away_score:
        result = 1
    elif home_score < away_score:
        result = 0
    else:
        result = 0.5

    # Positive if the home team did better than expected, negative if worse.
    surprise = result - win_probability(home_gap)

    multiplier = 1
    if settings.use_margin:
        multiplier = margin_multiplier(home_score - away_score, home_gap)
    return settings.k * multiplier * surprise


def reset_ratings(ratings, season_reset):
    """Move every rating part of the way back to the starting rating."""
    return {
        team: rating + season_reset * (STARTING_RATING - rating)
        for team, rating in ratings.items()
    }


def run_elo(games, settings):
    """Predict every game in order, updating the ratings after each one.

    Returns a copy of `games` with the ratings before kickoff and the
    home win probability added.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")

    ratings = {}
    current_season = None
    home_ratings = []
    away_ratings = []
    probabilities = []

    for game in games.itertuples():
        if game.season != current_season:
            ratings = reset_ratings(ratings, settings.season_reset)
            current_season = game.season

        home_rating = ratings.get(game.home_team, STARTING_RATING)
        away_rating = ratings.get(game.away_team, STARTING_RATING)

        home_gap = home_rating - away_rating
        if not game.neutral_site:
            home_gap += settings.home_advantage

        # Record the prediction BEFORE looking at the score.
        home_ratings.append(home_rating)
        away_ratings.append(away_rating)
        probabilities.append(win_probability(home_gap))

        # Only now use the result, to update the ratings for later games.
        change = rating_change(game.home_score, game.away_score, home_gap, settings)
        ratings[game.home_team] = home_rating + change
        ratings[game.away_team] = away_rating - change

    return games.assign(
        home_rating=home_ratings,
        away_rating=away_ratings,
        home_win_prob=probabilities,
    )
