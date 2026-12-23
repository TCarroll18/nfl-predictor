"""Score predictions and build the two baselines to compare them with."""

import numpy as np


def games_to_score(games):
    """Keep the games used in the main comparison.

    Ties are left out because neither pick was right. Neutral-site games are
    left out because "always pick the home team" means little there.
    """
    is_tie = games["home_score"] == games["away_score"]
    return games[~is_tie & ~games["neutral_site"]]


def home_wins(games):
    """Return True for each game the home team won."""
    return games["home_score"] > games["away_score"]


def accuracy(home_win_prob, home_won):
    """Share of games where the pick was right. A 50% chance picks the home team."""
    picked_home = home_win_prob >= 0.5
    return (picked_home == home_won).mean()


def log_loss_per_game(home_win_prob, home_won):
    """Return each game's penalty. Confident mistakes cost the most."""
    prob_of_what_happened = np.where(home_won, home_win_prob, 1 - home_win_prob)
    return -np.log(prob_of_what_happened)


def log_loss(home_win_prob, home_won):
    """Average penalty for the predicted chances. Lower is better.

    Always saying 50% scores 0.693.
    """
    return log_loss_per_game(home_win_prob, home_won).mean()


def bootstrap_range(differences, repeats=10_000, seed=0):
    """Return a 95% range for the average of `differences`.

    Imagine the seasons had gone a bit differently: draw the same number of
    games at random, with repeats allowed, and average them. Do that many
    times and keep the middle 95% of the averages.
    """
    random = np.random.default_rng(seed)  # a fixed seed gives repeatable results
    differences = np.asarray(differences)
    averages = [
        random.choice(differences, size=len(differences)).mean()
        for _ in range(repeats)
    ]
    low, high = np.percentile(averages, [2.5, 97.5])
    return float(low), float(high)


def home_team_baseline(games, past_games):
    """Give every game the same chance: the home win rate in `past_games`."""
    home_win_rate = home_wins(games_to_score(past_games)).mean()
    return np.full(len(games), home_win_rate)


def moneyline_to_probability(moneyline):
    """Turn American odds into a probability, bookmaker's margin included."""
    # -150 means risk 150 to win 100. +150 means risk 100 to win 150.
    risk = np.where(moneyline < 0, -moneyline, 100)
    win = np.where(moneyline < 0, 100, moneyline)
    return risk / (risk + win)


def betting_baseline(games):
    """Home win probability from the moneylines, with the margin removed."""
    home = moneyline_to_probability(games["home_moneyline"])
    away = moneyline_to_probability(games["away_moneyline"])
    # Together they add up to slightly more than 100%. The extra is the
    # bookmaker's margin, so scale them to total exactly 100%.
    return home / (home + away)


def score(home_win_prob, games):
    """Return both metrics for one set of predictions."""
    home_won = home_wins(games)
    return {
        "log_loss": log_loss(home_win_prob, home_won),
        "accuracy": accuracy(home_win_prob, home_won),
    }
