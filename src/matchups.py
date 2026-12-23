"""Compare each team's offensive units with the units they will face.

These use how whole units performed in earlier games. They aren't grades of
individual players, and they don't know who is injured.
"""

import nflreadpy as nfl
import pandas as pd

from src.epa import EpaSettings, run_epa_ratings

PLAY_COLUMNS = [
    "game_id",
    "season",
    "posteam",
    "defteam",
    "pass",  # 1 for passes, sacks and scrambles
    "rush",
    "two_point_attempt",
    "sack",
    "qb_hit",
    "qb_scramble",
    "success",  # 1 if the play had positive EPA
]

MATCHUPS = {
    "pressure": "pass protection vs. pass rush",
    "run_success": "run blocking vs. run defense",
    "throw_success": "receivers vs. secondary",
}

# 2015 only lets the ratings settle, so its averages can be used as a
# fixed zero point without leaking anything into a prediction.
BASELINE_SEASON = 2015

SEASON_RESET = 0.33  # the same as the Elo and EPA ratings


def load_matchup_plays(seasons):
    """Download the plays, one season at a time to save memory."""
    return pd.concat(
        [nfl.load_pbp([y]).select(PLAY_COLUMNS).to_pandas() for y in seasons],
        ignore_index=True,
    )


def summarize_matchups(plays):
    """Return one row per team per game, with how its offense did."""
    plays = plays[plays["two_point_attempt"] != 1]
    is_dropback = plays["pass"] == 1
    is_throw = is_dropback & (plays["sack"] != 1) & (plays["qb_scramble"] != 1)
    was_pressured = (plays["sack"] == 1) | (plays["qb_hit"] == 1)

    # Leave a play blank where a number doesn't apply, so averages skip it.
    numbers = pd.DataFrame(
        {
            "off_pressure": was_pressured.astype(float).where(is_dropback),
            "off_run_success": plays["success"].where(plays["rush"] == 1),
            "off_throw_success": plays["success"].where(is_throw),
        }
    )
    is_baseline = plays["season"] == BASELINE_SEASON
    numbers = numbers - numbers[is_baseline].mean()
    return (
        numbers.assign(game_id=plays["game_id"], team=plays["posteam"])
        .groupby(["game_id", "team"])
        .mean()
        .dropna(how="all")
        .reset_index()
    )


def run_matchups(games, summary, update_weight):
    """Return the matchup inputs for every game, from earlier games only.

    What we expect from an offense is its own average plus what the opposing
    defense usually allows. Each input is that number for the home offense
    minus the away offense. More pressure is bad, so a sensible model gives
    it a NEGATIVE weight. More success is good, so those should be POSITIVE.
    """
    settings = EpaSettings(update_weight, SEASON_RESET, adjust_for_opponent=False)
    rated = run_epa_ratings(games, summary, settings, kinds=list(MATCHUPS))
    inputs = {}
    for kind in MATCHUPS:
        home = rated[f"home_off_{kind}_rating"] + rated[f"away_def_{kind}_rating"]
        away = rated[f"away_off_{kind}_rating"] + rated[f"home_def_{kind}_rating"]
        inputs[f"matchup_{kind}"] = home - away
    return pd.DataFrame(inputs)
