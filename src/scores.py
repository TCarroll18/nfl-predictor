"""Predict the margin, the total points and the score of a game.

The margin comes straight from the chosen model's win chance, so it always
favors the pick. The total comes from a small ridge regression. Betting lines
are never an input to either.
"""

import math
from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd

from src.epa import EpaSettings, run_epa_ratings

# Whether a roof was open is only known on game day, so use the kind of stadium.
# These are listed by hand because the data calls some open-air ones domes.
FIXED_DOMES = ["ATL00", "DET00", "LAX01", "MIN01", "NOR00", "STL00", "VEG00"]
RETRACTABLE_ROOFS = ["ATL97", "DAL00", "HOU00", "IND00", "PHO00", "MAD01"]

RECENT_GAMES = 267  # about one season
SEASON_RESET = 0.33  # the same as for Elo and EPA, not tuned

TOTAL_INPUTS = ["scoring", "off_epa", "def_epa", "pace", "fixed_dome", "retractable_roof"]


@dataclass(frozen=True)
class TotalSettings:
    update_weight: float  # how much the newest game counts in a team's average
    penalty: float  # how strongly the weights are pulled toward zero


# A tie goes to the earlier one, so the most cautious settings come first.
SETTINGS = [
    TotalSettings(weight, penalty)
    for penalty, weight in product([1000, 100, 10], [0.06, 0.10, 0.15])
]


# --- Margin -----------------------------------------------------------------


def to_log_odds(win_chance):
    return np.log(win_chance / (1 - win_chance))


def fit_margin(home_win_chance, home_margin):
    """Return the points per unit of log odds, by least squares.

    There is no intercept, so a 50% chance is always a margin of exactly zero.
    """
    log_odds = to_log_odds(np.asarray(home_win_chance, dtype=float))
    return float((log_odds @ np.asarray(home_margin, dtype=float)) / (log_odds @ log_odds))


def predict_margin(home_win_chance, points_per_log_odds):
    """Expected home margin. Above zero exactly when the home team is favored."""
    return points_per_log_odds * to_log_odds(home_win_chance)


# --- Inputs for the total ---------------------------------------------------


def previous_games_average(games, column, count=RECENT_GAMES):
    """Average of `column` over the last `count` games before each game's day.

    Games on the same day are left out, because they may not be over yet.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")
    days = games["kickoff"].dt.normalize().to_numpy()
    values = games[column].to_numpy(dtype=float)
    finished = np.searchsorted(days, days, side="left")  # games on earlier days
    averages = [
        values[max(0, end - count) : end].mean() if end else np.nan for end in finished
    ]
    return pd.Series(averages, index=games.index)


def summarize_scoring(games, epa_summary):
    """Return each team's points and plays per game, compared with the league's.

    `games` needs the recent league averages, in recent_total and recent_plays.
    """
    plays = epa_summary.set_index(["game_id", "team"])["off_plays"]
    rows = []
    for game in games.itertuples():
        for side in ["home", "away"]:
            team = getattr(game, f"{side}_team")
            rows.append(
                {
                    "game_id": game.game_id,
                    "team": team,
                    "off_points": getattr(game, f"{side}_score") - game.recent_total / 2,
                    "off_plays": plays[game.game_id, team] - game.recent_plays / 2,
                }
            )
    return pd.DataFrame(rows)


def add_total_inputs(games, scoring, update_weight):
    """Add the six inputs. Each uses only what happened before the game.

    `games` needs the EPA ratings and stadium_id. A team's numbers are how far
    it is above or below the league, for what it does and what it allows.
    """
    rated = run_epa_ratings(
        games,
        scoring,
        EpaSettings(update_weight, SEASON_RESET, adjust_for_opponent=False),
        kinds=["points", "plays"],
    )

    def add_up(kind, sides=("off", "def")):
        return sum(
            rated[f"{place}_{side}_{kind}_rating"]
            for place in ["home", "away"]
            for side in sides
        )

    return games.assign(
        scoring=add_up("points"),
        off_epa=add_up("epa", ["off"]),
        def_epa=add_up("epa", ["def"]),
        pace=add_up("plays"),
        fixed_dome=games["stadium_id"].isin(FIXED_DOMES).astype(float),
        retractable_roof=games["stadium_id"].isin(RETRACTABLE_ROOFS).astype(float),
    )


# --- The total model --------------------------------------------------------


def fit_total(training, penalty):
    """Learn how far totals land from recent league scoring.

    Inputs are put on a similar scale first. The penalty pulls their weights
    toward zero, but not the constant.
    """
    inputs = training[TOTAL_INPUTS]
    center, spread = inputs.mean(), inputs.std(ddof=0).replace(0, 1)
    scaled = ((inputs - center) / spread).to_numpy()
    target = (training["total"] - training["recent_total"]).to_numpy(dtype=float)
    constant = target.mean()  # exact, because the scaled inputs average zero
    weights = np.linalg.solve(
        scaled.T @ scaled + penalty * np.eye(len(TOTAL_INPUTS)),
        scaled.T @ (target - constant),
    )
    return {
        "constant": float(constant),
        "inputs": {
            name: {"weight": float(w), "center": float(center[name]), "spread": float(spread[name])}
            for name, w in zip(TOTAL_INPUTS, weights)
        },
    }


def predict_total(games, model):
    adjustment = sum(
        (games[name] - v["center"]) / v["spread"] * v["weight"]
        for name, v in model["inputs"].items()
    )
    return games["recent_total"] + model["constant"] + adjustment


# --- The score --------------------------------------------------------------


def round_half_up(number):
    return math.floor(number + 0.5)


def make_score(home_is_pick, margin, total):
    """Return the predicted (away, home) score.

    The pick always wins by at least one point, whatever the rounding does.
    """
    lead = max(1, round_half_up(abs(margin)))
    loser = max(0, round_half_up((total - lead) / 2))
    winner = loser + lead
    return (loser, winner) if home_is_pick else (winner, loser)
