"""Matchup ideas for the stage 10 projections, in the order they are tested.

Two kinds. EXTRA INPUTS describe the head coach, and join the team, share or efficiency
models. CORRECTIONS look at how far earlier projections were off in the same situation,
and move the projection by that much, after strong pulling toward no change.
"""

from collections import defaultdict
from dataclasses import dataclass

import nflreadpy as nfl
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans

from src.data import MOVED_TEAMS
from src.epa import run_epa_ratings
from src.props import TEAM_RATE

STYLE = ["pass_rate", "throw_depth", "pressure"]
STYLE_GROUPS = 4
COACH_WEIGHT = 0.06  # how much the newest game counts, as for team efficiency
FIRST_GUESS = {"off_pass_rate": 0.5, "off_throw_depth": 8.0, "off_pressure": 0.2}

PLAY_COLUMNS = ["game_id", "season", "posteam", "defteam", "pass", "rush", "two_point_attempt",
                "down", "qtr", "wp", "air_yards", "sack", "qb_hit"]  # fmt: skip


@dataclass(frozen=True)
class Idea:
    name: str
    label: str
    inputs: tuple = ()  # extra inputs, as (part of the model, column)
    position_key: tuple = ()  # a correction shared by a position
    player_key: tuple = ()  # and one for the player alone
    fade: float = 0.0  # how much older games fade in a correction


# Pulls are in games of average work, fixed before testing.
POSITION_PULL = 30
PLAYER_PULL = 20

IDEAS = [
    Idea("style", "Defensive style groups", position_key=("position", "style_group"),
         player_key=("player_id", "style_group")),
    Idea("allowed", "Yards allowed by position", position_key=("position", "opponent"), fade=0.06),
    Idea("coach", "Head coach tendencies",
         inputs=(("team", "coach_pass_rate"), ("team", "coach_plays"),
                 ("share", "coach_lead_share"), ("share", "coach_lead_share_x_own"))),
    Idea("new_coach", "New coaches",
         inputs=(("team", "new_coach"), ("team", "new_coach_x_volume"),
                 ("rate", "new_coach"), ("rate", "new_coach_x_rate"))),
    Idea("head_to_head", "Head-to-head history", player_key=("player_id", "opponent")),
]  # fmt: skip


# --- What each team does ----------------------------------------------------


def load_style_plays(seasons):
    return pd.concat(
        [nfl.load_pbp([season]).select(PLAY_COLUMNS).to_pandas() for season in seasons],
        ignore_index=True,
    )


def summarize_style(plays):
    """Return how each offense played in each game.

    The passing rate only counts early downs in close games, when teams do what they
    like rather than what the score demands. `wp` has no betting data in it. A blowout
    can have no such plays, which leaves a blank for `fill_blanks`.
    """
    plays = plays[(plays["two_point_attempt"] != 1) & ((plays["pass"] == 1) | (plays["rush"] == 1))]
    is_choice = plays["down"].isin([1, 2]) & (plays["qtr"] <= 3) & plays["wp"].between(0.2, 0.8)
    was_pressured = (plays["sack"] == 1) | (plays["qb_hit"] == 1)
    numbers = pd.DataFrame(
        {
            "game_id": plays["game_id"],
            "team": plays["posteam"].replace(MOVED_TEAMS),
            "off_pass_rate": plays["pass"].where(is_choice),
            "off_throw_depth": plays["air_yards"],
            "off_pressure": was_pressured.astype(float).where(plays["pass"] == 1),
            "off_plays": 1.0,
        }
    )
    groups = numbers.groupby(["game_id", "team"])
    summary = groups[["off_pass_rate", "off_throw_depth", "off_pressure"]].mean()
    summary["off_plays"] = groups["off_plays"].sum()
    return summary.reset_index()


def fill_blanks(summary, games):
    """Count a blank as an average game, using only games from EARLIER DAYS."""
    days = summary["game_id"].map(games.set_index("game_id")["kickoff"]).dt.normalize()
    filled = summary.copy()
    for column, guess in FIRST_GUESS.items():
        by_day = summary.groupby(days)[column].agg(["sum", "count"])
        before = by_day.cumsum().shift(fill_value=0)
        average = (before["sum"] / before["count"]).fillna(guess)  # nothing earlier yet
        filled[column] = summary[column].fillna(days.map(average))
    return filled


def rate_styles(games, summary):
    """Return {(game, team): what the OPPONENT'S defense usually faces and causes}."""
    rated = run_epa_ratings(games, summary, TEAM_RATE, kinds=STYLE)
    result = {}
    for team, opponent in [("home", "away"), ("away", "home")]:
        columns = [f"{opponent}_def_{kind}_rating" for kind in STYLE]
        keys = zip(rated["game_id"], rated[f"{team}_team"])
        result |= dict(zip(keys, rated[columns].to_numpy()))
    return result


def lead_back_share(player_games):
    """The busiest back's share of his team's RB carries, in each game."""
    backs = player_games[player_games["position"] == "RB"]
    carries = backs.groupby(["game_id", "team"])["carries"]
    return (carries.max() / carries.sum().clip(lower=1)).to_dict()


def describe_coaches(games, coaches, summary, lead_shares):
    """Return {(game, team): the head coach's habits before the game}.

    Habits belong to the coach, so they follow him to a new team. A coach we haven't
    seen starts at everyone's average from EARLIER DAYS, because games on the same day
    may not be over yet.
    """
    habits = summary.set_index(["game_id", "team"])[["off_pass_rate", "off_plays"]]
    habits = {key: tuple(row) for key, row in zip(habits.index, habits.to_numpy())}
    known, last_season, result = {}, {}, {}
    # Start from a rough guess that counts as 50 games, so no single game decides it.
    everyone, count = np.array([0.5, 60.0, 0.6]), 50
    day, start = None, everyone
    for game in games.itertuples():
        if game.kickoff.normalize() != day:
            day, start = game.kickoff.normalize(), everyone
        for side in ["home", "away"]:
            team = getattr(game, f"{side}_team")
            coach = coaches[game.game_id, team]
            before = last_season.get((team, game.season - 1))
            usual = known.get(coach, start)
            result[game.game_id, team] = {
                "coach_pass_rate": usual[0],
                "coach_plays": usual[1],
                "coach_lead_share": usual[2],
                "new_coach": float(before is not None and coach != before),
            }
        for side in ["home", "away"]:  # only now use the game
            team = getattr(game, f"{side}_team")
            coach = coaches[game.game_id, team]
            last_season[team, game.season] = coach  # the season's last coach remains
            if (game.game_id, team) not in habits:
                continue  # not played yet
            seen = np.array([*habits[game.game_id, team], lead_shares.get((game.game_id, team), 0.6)])
            before = result[game.game_id, team]
            usual = np.array([before[f"coach_{k}"] for k in ["pass_rate", "plays", "lead_share"]])
            known[coach] = usual + COACH_WEIGHT * (seen - usual)
            count += 1
            everyone = everyone + (seen - everyone) / count
    return result


def list_coaches(schedule):
    """Return {(game, team): head coach}."""
    result = {}
    for side in ["home", "away"]:
        teams = schedule[f"{side}_team"].replace(MOVED_TEAMS)
        result |= dict(zip(zip(schedule["game_id"], teams), schedule[f"{side}_coach"]))
    return result


def add_matchup_columns(rows, styles, coaches):
    keys = list(zip(rows["game_id"], rows["team"]))
    style = pd.DataFrame([styles[key] for key in keys], columns=STYLE, index=rows.index)
    coach = pd.DataFrame([coaches[key] for key in keys], index=rows.index)
    return pd.concat([rows, style.add_prefix("style_"), coach], axis=1)


def add_inputs_for_market(rows, market):
    """Products let a habit matter more for some players or teams than others."""
    return rows.assign(
        coach_lead_share_x_own=rows["coach_lead_share"] * rows[f"share_{market.volume}"],
        new_coach_x_volume=rows["new_coach"] * rows[f"team_{market.volume}"],
        new_coach_x_rate=rows["new_coach"] * rows[f"team_{market.rate}"],
    )


# --- Style groups -----------------------------------------------------------


def fit_style_groups(rows):
    """Put defenses into a few groups, using past games only."""
    teams = rows.drop_duplicates(["game_id", "team"])[[f"style_{kind}" for kind in STYLE]]
    center, spread = teams.mean(), teams.std(ddof=0)
    found = KMeans(STYLE_GROUPS, n_init=10, random_state=0).fit((teams - center) / spread)
    return {
        "center": center.tolist(),
        "spread": spread.tolist(),
        "groups": found.cluster_centers_.tolist(),
    }


def find_style_groups(rows, groups):
    """Return the nearest group for each row's opponent."""
    x = rows[[f"style_{kind}" for kind in STYLE]].to_numpy()
    x = (x - np.array(groups["center"])) / np.array(groups["spread"])
    distance = ((x[:, None, :] - np.array(groups["groups"])[None]) ** 2).sum(axis=2)
    return distance.argmin(axis=1)


# --- Corrections ------------------------------------------------------------


def find_corrections(rows, idea, average_work):
    """Return how much to move each projection, such as 0.05 for 5% more.

    `rows` needs `expected`, the average result projected, and `actual`, which is blank
    for unplayed games. A row only uses games from EARLIER DAYS. The position's effect is
    estimated first, and the player's own effect is what is left over.
    """
    totals = defaultdict(lambda: np.zeros(2))  # key -> [actual minus expected, expected]
    result = pd.Series(0.0, index=rows.index)
    days = rows["kickoff"].dt.normalize()

    def effect(key, pull):
        off, work = totals[key]
        return off / (work + pull * average_work)

    for _, today in rows.groupby(days, sort=True):
        found = []
        for row in today.to_dict("records"):
            group = tuple(row[name] for name in idea.position_key)
            alone = tuple(row[name] for name in idea.player_key)
            shared = effect(("position", *group), POSITION_PULL) if group else 0.0
            own = effect(("player", *alone), PLAYER_PULL) if alone else 0.0
            found.append((row, group, alone, shared, own))
        result[today.index] = [shared + own for *_, shared, own in found]

        new = defaultdict(lambda: np.zeros(2))
        for row, group, alone, shared, _ in found:
            if np.isnan(row["actual"]):
                continue
            expected = row["expected"]
            if group:
                new["position", *group] += [row["actual"] - expected, expected]
            if alone:  # what the position's effect doesn't explain
                new["player", *alone] += [row["actual"] - expected * (1 + shared), expected]
        for key, change in new.items():
            totals[key] = totals[key] * (1 - idea.fade) + change
    return result


# --- Putting it together ----------------------------------------------------


def extra_inputs(ideas):
    return tuple(pair for idea in ideas for pair in idea.inputs)


def apply_corrections(rows, ideas, actual, average_work):
    """Return what to multiply each projection by. `rows` needs `mean` and `style_group`."""
    factor = pd.Series(1.0, index=rows.index)
    for idea in ideas:
        if not (idea.position_key or idea.player_key):
            continue
        # Each idea only sees what the ones before it leave unexplained.
        table = rows.assign(expected=rows["mean"] * factor, actual=actual)
        factor = factor * (1 + find_corrections(table, idea, average_work))
    return factor
