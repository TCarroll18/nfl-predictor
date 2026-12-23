"""Rate starting quarterbacks, and measure how much a team's QB has changed.

Elo already reflects the QBs who played in a team's recent games. So the model
input is the CHANGE: this week's starter compared with those recent QBs.
"""

from dataclasses import dataclass

import nflreadpy as nfl
import pandas as pd

# Seasons before 2015 are only used for QB history, never for predictions.
FIRST_HISTORY_SEASON = 2006

QB_PLAY_COLUMNS = [
    "game_id",
    "season",
    "pass",  # 1 for dropbacks: passes, sacks and scrambles
    "two_point_attempt",
    "passer_id",  # the QB who dropped back, even if he was sacked or ran
    "qb_epa",  # EPA, but not blaming the QB if a receiver fumbles
]

# The starting value for new QBs is measured once, from these seasons.
STARTING_VALUE_SEASONS = [2015, 2016, 2017]
NEW_QB_STARTS = 8  # a QB counts as new for his first 8 career starts


@dataclass
class QbSettings:
    """The choices that control the QB ratings. They are tuned in step 3."""

    prior_dropbacks: float  # imaginary dropbacks at the starting value
    half_life_games: float  # after this many games, a game counts half as much
    team_update_weight: float  # weight of the latest game in the team's QB average


def load_qb_plays(seasons):
    """Download the plays, one season at a time to save memory."""
    seasons_of_plays = [
        nfl.load_pbp([season]).select(QB_PLAY_COLUMNS).to_pandas()
        for season in seasons
    ]
    return pd.concat(seasons_of_plays, ignore_index=True)


def summarize_qb_games(plays):
    """Return one row per QB per game: his dropbacks and his total EPA.

    EPA is measured against the PREVIOUS season's average dropback. Passing
    has become more efficient over the years, so this keeps eras comparable
    without using anything from the current season.
    """
    is_dropback = (plays["pass"] == 1) & (plays["two_point_attempt"] != 1)
    dropbacks = plays[is_dropback].dropna(subset=["passer_id", "qb_epa"])

    season_average = dropbacks.groupby("season")["qb_epa"].mean()
    # The first season has no previous one, so compare it with zero.
    previous_average = season_average.shift(1).fillna(0)
    epa = dropbacks["qb_epa"] - dropbacks["season"].map(previous_average)

    return (
        dropbacks.assign(epa=epa)
        .groupby(["game_id", "season", "passer_id"])
        .agg(dropbacks=("epa", "size"), epa=("epa", "sum"))
        .reset_index()
        .rename(columns={"passer_id": "qb_id"})
    )


def list_starts(games):
    """Return one row per start, with how many career starts came before it."""
    sides = []
    for side in ["home", "away"]:
        columns = {f"{side}_qb_id": "qb_id", f"{side}_qb_name": "qb_name"}
        wanted = ["game_id", "season", "kickoff"] + list(columns)
        sides.append(games[wanted].rename(columns=columns))
    starts = pd.concat(sides).sort_values(["kickoff", "game_id"], ignore_index=True)
    starts["earlier_starts"] = starts.groupby("qb_id").cumcount()
    return starts


def find_starting_value(games, qb_games):
    """Return the average EPA per dropback of QBs in their first few starts."""
    starts = list_starts(games)
    is_new = starts["earlier_starts"] < NEW_QB_STARTS
    in_period = starts["season"].isin(STARTING_VALUE_SEASONS)
    new_qb_games = starts[is_new & in_period].merge(
        qb_games[["game_id", "qb_id", "dropbacks", "epa"]], on=["game_id", "qb_id"]
    )
    return new_qb_games["epa"].sum() / new_qb_games["dropbacks"].sum()


def rating_from_history(history, starting_value, settings):
    """Average a QB's past dropbacks with the imaginary ones."""
    epa, dropbacks = history
    total_epa = epa + settings.prior_dropbacks * starting_value
    return total_epa / (dropbacks + settings.prior_dropbacks)


def run_qb_ratings(games, qb_games, starting_value, settings):
    """Rate both starters before each game, updating the ratings after it.

    Returns two things: a copy of `games` with the QB columns added, and every
    QB's history (his fading EPA and dropback totals) after the last game.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")

    # Everyone who dropped back in each game, including backups who came in.
    passers = {}
    for row in qb_games.itertuples():
        passers.setdefault(row.game_id, []).append((row.qb_id, row.epa, row.dropbacks))

    fade = 0.5 ** (1 / settings.half_life_games)
    histories = {}  # QB -> (EPA, dropbacks), with older games counting less
    team_averages = {}  # team -> average rating of its recent starters
    rows = []

    for game in games.itertuples():
        row = {}
        for side in ["home", "away"]:
            team = getattr(game, f"{side}_team")
            history = histories.get(getattr(game, f"{side}_qb_id"), (0, 0))
            rating = rating_from_history(history, starting_value, settings)

            # The team average carries over from last season, so a new QB in
            # week 1 counts as a change.
            team_average = team_averages.get(team, rating)
            row[f"{side}_qb_rating"] = rating
            row[f"{side}_qb_change"] = rating - team_average

            # This uses who started and his rating before the game, not how
            # he played. It only affects the team's later games.
            team_averages[team] = team_average + settings.team_update_weight * (
                rating - team_average
            )
        row["qb_change_gap"] = row["home_qb_change"] - row["away_qb_change"]
        rows.append(row)

        # Only now use how each QB played, to update ratings for later games.
        for qb_id, epa, dropbacks in passers.get(game.game_id, []):
            old_epa, old_dropbacks = histories.get(qb_id, (0, 0))
            histories[qb_id] = (fade * old_epa + epa, fade * old_dropbacks + dropbacks)

    return games.join(pd.DataFrame(rows, index=games.index)), histories


def label_qb_changes(games):
    """Label each game by QB change. This is for understanding results only.

    "in-season": a starter differs from his team's previous game this season.
    "offseason": otherwise, a starter wasn't his team's main QB last season.
    "no change": everything else.
    """
    sides = [
        games[["game_id", "season", "kickoff", f"{side}_team", f"{side}_qb_id"]].rename(
            columns={f"{side}_team": "team", f"{side}_qb_id": "qb_id"}
        )
        for side in ["home", "away"]
    ]
    starts = pd.concat(sides).sort_values(["kickoff", "game_id"], ignore_index=True)

    previous_qb = starts.groupby(["team", "season"])["qb_id"].shift()
    starts["in_season"] = previous_qb.notna() & (starts["qb_id"] != previous_qb)

    # Each team's main QB is whoever started the most games that season.
    main_qb = starts.groupby(["team", "season"])["qb_id"].agg(
        lambda qbs: qbs.value_counts().index[0]
    )
    last_seasons = zip(starts["team"], starts["season"] - 1)
    starts["main_qb_last_season"] = [main_qb.get(key) for key in last_seasons]
    starts["offseason"] = starts["qb_id"] != starts["main_qb_last_season"]

    # A game counts as changed if it applies to either team.
    either_team = starts.groupby("game_id")[["in_season", "offseason"]].any()
    in_season = games["game_id"].map(either_team["in_season"])
    offseason = games["game_id"].map(either_team["offseason"])

    labels = pd.Series("no change", index=games.index)
    labels[offseason] = "offseason"
    labels[in_season] = "in-season"  # comes last because it takes priority
    return labels
