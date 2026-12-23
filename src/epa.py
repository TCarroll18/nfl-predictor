"""Turn play-by-play data into running offense and defense ratings.

First summarize EPA per play for each team in each game, then use past games
to rate each team before every kickoff.
"""

from dataclasses import dataclass

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src.data import SEASONS

# Load only these columns. The full data also has win probabilities based on
# the betting spread (the "vegas" columns), which must never reach the model.
PLAY_COLUMNS = [
    "game_id",
    "season",
    "posteam",  # the team with the ball
    "defteam",  # the team defending
    "pass",  # 1 for passing plays, including sacks and scrambles
    "rush",  # 1 for running plays
    "two_point_attempt",
    "epa",
    "wp",  # win chance of the team with the ball, without betting data
]

# A play is lopsided if either team's win chance is below 5%.
LOPSIDED = 0.05

# Each team gets three offense ratings and three defense ratings, in this order.
KINDS = ["epa", "pass_epa", "rush_epa"]


@dataclass
class EpaSettings:
    """The choices that control the running ratings. They are tuned in step 3."""

    update_weight: float  # how much the newest game counts, such as 0.10
    season_reset: float  # 0 = keep ratings, 1 = everyone back to average
    adjust_for_opponent: bool  # more credit for playing well against good teams


def load_plays(seasons=SEASONS):
    """Download the plays, one season at a time to save memory."""
    seasons_of_plays = [
        nfl.load_pbp([season]).select(PLAY_COLUMNS).to_pandas() for season in seasons
    ]
    return pd.concat(seasons_of_plays, ignore_index=True)


def keep_useful_plays(plays, drop_lopsided):
    """Keep passing and running plays, without two-point tries."""
    is_pass_or_rush = (plays["pass"] == 1) | (plays["rush"] == 1)
    is_two_point_try = plays["two_point_attempt"] == 1
    keep = is_pass_or_rush & ~is_two_point_try & plays["epa"].notna()

    if drop_lopsided:
        keep = keep & plays["wp"].between(LOPSIDED, 1 - LOPSIDED)
    return plays[keep]


def summarize_epa(plays, drop_lopsided):
    """Return one row per team per game, with average EPA per play.

    "off" is what the team gained with the ball. "def" is what it allowed,
    so a LOWER number means a better defense.
    """
    plays = keep_useful_plays(plays, drop_lopsided)
    plays = plays.assign(
        # Leave the other play type blank, so averages skip it.
        pass_epa=plays["epa"].where(plays["pass"] == 1),
        rush_epa=plays["epa"].where(plays["rush"] == 1),
    )

    offense = (
        plays.groupby(["game_id", "posteam", "defteam"])
        .agg(
            off_plays=("epa", "size"),
            off_epa=("epa", "mean"),
            off_pass_epa=("pass_epa", "mean"),
            off_rush_epa=("rush_epa", "mean"),
        )
        .reset_index()
        .rename(columns={"posteam": "team", "defteam": "opponent"})
    )

    # What a defense allowed is exactly what its opponent's offense gained,
    # so swap the two teams and rename the columns.
    defense = offense.rename(
        columns={
            "team": "opponent",
            "opponent": "team",
            "off_plays": "def_plays",
            "off_epa": "def_epa",
            "off_pass_epa": "def_pass_epa",
            "off_rush_epa": "def_rush_epa",
        }
    )
    return offense.merge(defense, on=["game_id", "team", "opponent"])


def updated_rating(rating, game_epa, opponent_rating, league_average, settings):
    """Move a rating part of the way toward what happened in the latest game."""
    if settings.adjust_for_opponent:
        # Gaining 0.10 per play against a defense that usually allows 0.05
        # less than average counts as 0.15.
        game_epa = game_epa - (opponent_rating - league_average)
    return rating + settings.update_weight * (game_epa - rating)


def reset_to_average(ratings, season_reset, count=len(KINDS)):
    """Move every team part of the way to the average team.

    Returns the new ratings and the league average. `count` is how many
    ratings each team has.
    """
    if not ratings:  # the first season, when no team has a rating yet
        return {}, np.zeros(count)
    average = np.mean(list(ratings.values()), axis=0)
    moved = {
        team: rating + season_reset * (average - rating)
        for team, rating in ratings.items()
    }
    return moved, average


def run_epa_ratings(games, summary, settings, kinds=KINDS):
    """Rate every team before each game, updating the ratings after it.

    Returns a copy of `games` with the ratings before kickoff added, in
    columns such as home_off_epa_rating and away_def_pass_epa_rating. Other
    per-game numbers can be rated the same way by changing `kinds`.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")

    off_columns = [f"off_{kind}" for kind in kinds]
    if summary[off_columns].isna().any().any():
        raise ValueError("Some games have no EPA value.")

    # Look up the three offense numbers by game and team. The defense numbers
    # aren't needed: they are the opponent's offense numbers.
    game_epa = {
        (row[0], row[1]): np.array(row[2:])
        for row in summary[["game_id", "team"] + off_columns].itertuples(index=False)
    }

    offense, defense = {}, {}
    current_season = None
    rows = []

    for game in games.itertuples():
        if game.season != current_season:
            # The league averages stay fixed all season. Updating them after
            # each game would let games being played at the same time
            # affect each other.
            offense, average_offense = reset_to_average(
                offense, settings.season_reset, len(kinds)
            )
            defense, average_defense = reset_to_average(
                defense, settings.season_reset, len(kinds)
            )
            current_season = game.season

        home, away = game.home_team, game.away_team
        home_off = offense.get(home, average_offense)
        home_def = defense.get(home, average_defense)
        away_off = offense.get(away, average_offense)
        away_def = defense.get(away, average_defense)

        # Record the ratings BEFORE looking at what happened in the game.
        rows.append(np.concatenate([home_off, home_def, away_off, away_def]))

        # Only now use the game, to update the ratings for later games.
        home_epa = game_epa[game.game_id, home]
        away_epa = game_epa[game.game_id, away]
        offense[home] = updated_rating(
            home_off, home_epa, away_def, average_defense, settings
        )
        defense[away] = updated_rating(
            away_def, home_epa, home_off, average_offense, settings
        )
        offense[away] = updated_rating(
            away_off, away_epa, home_def, average_defense, settings
        )
        defense[home] = updated_rating(
            home_def, away_epa, away_off, average_offense, settings
        )

    columns = [
        f"{place}_{side}_{kind}_rating"
        for place in ["home", "away"]
        for side in ["off", "def"]
        for kind in kinds
    ]
    ratings = pd.DataFrame(rows, columns=columns, index=games.index)
    return games.join(ratings)
