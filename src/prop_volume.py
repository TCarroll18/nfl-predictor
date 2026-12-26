"""Extra inputs for stage 14: a player's record, recent trends and quality of chances.

The rules are in outputs/stage14_definitions.md. Each player's games are gone through in order,
and his numbers are written BEFORE looking at the game, as in src/props.py.
"""

from collections import defaultdict, deque

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src.props import RATE_FADE, RATES, RECENT

SHORT = 3  # games in a recent trend
USUAL_LENGTH = 8  # a record this long counts half
YOUNG_SEASONS = 2  # stage 16: his first two seasons
TARGETS_JUMP = 1.5  # last 3 games over last 8, for the "Rising young receiver" tag
CLOSE = 10  # yards from the goal line
CHANCES = {"targets": "air", "attempts": "pass_air", "carries": "close_carries"}

LESS_PULL, TRENDS, QUALITY = "Less pulling", "Recent trends", "Quality of chances"
IDEAS = [LESS_PULL, TRENDS, QUALITY]


# --- Downloading ------------------------------------------------------------


def load_chances(seasons):
    """Return {(game, player): snap share, air yards and carries close to the goal line}."""
    stats = nfl.load_player_stats(list(seasons)).to_pandas()
    snaps = nfl.load_snap_counts([s for s in seasons if s >= 2013]).to_pandas()
    players = nfl.load_players().to_pandas()
    columns = ["game_id", "rusher_player_id", "rush_attempt", "two_point_attempt", "yardline_100"]
    plays = pd.concat([nfl.load_pbp([s]).select(columns).to_pandas() for s in seasons])
    return combine_chances(stats, snaps, players, plays)


def find_snap_shares(snaps, players):
    """Return each player's share of offensive snaps in each game."""
    ids = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id")
    snaps = snaps.assign(player_id=snaps["pfr_player_id"].map(ids.set_index("pfr_id")["gsis_id"]))
    snaps = snaps[snaps["offense_snaps"] > 0].dropna(subset=["player_id"])
    snaps = snaps.rename(columns={"offense_pct": "snap_share"})
    return snaps.drop_duplicates(["game_id", "player_id"]).set_index(["game_id", "player_id"])[["snap_share"]]


def combine_chances(stats, snaps, players, plays):
    key = ["game_id", "player_id"]
    air = stats.rename(columns={"receiving_air_yards": "air", "passing_air_yards": "pass_air"})
    air = air.drop_duplicates(key).set_index(key)[["air", "pass_air"]]
    snaps = find_snap_shares(snaps, players)["snap_share"]
    close = plays[
        (plays["rush_attempt"] == 1)
        & (plays["two_point_attempt"] != 1)
        & (plays["yardline_100"] <= CLOSE)
    ]
    close = close.groupby(["game_id", "rusher_player_id"]).size().rename("close_carries")
    close.index.names = key
    return pd.concat([air, snaps, close], axis=1)


# --- One player's record ----------------------------------------------------


def steadiness(values):
    """1 means the same every game. It never goes below 0."""
    average = np.mean(values) if values else 0
    return max(0.0, 1 - np.std(values) / average) if average > 0 else 0.0


def trend(values):
    """The last 3 games minus the last 8."""
    values = list(values)
    return float(np.mean(values[-SHORT:]) - np.mean(values)) if values else 0.0


def describe_records(games, player_games, chances, qbs):
    """Return a row for each player and game, from his earlier games only.

    A QB's record only counts his starts. `qbs` maps (game, team) to the starting QB.
    """
    return go_through(games, player_games, chances, qbs)[0]


def latest_records(finished, player_games, snap_shares):
    """Return each RB, WR and TE's record after his last finished game, for upcoming ones."""
    unused = dict.fromkeys(CHANCES.values(), 0.0)  # quality of chances wasn't kept
    histories = go_through(finished, player_games, snap_shares.assign(**unused), {})[1]
    records = {player: history.describe() for player, history in histories.items()}
    return pd.DataFrame.from_dict(records, orient="index")


def go_through(games, player_games, chances, qbs):
    """Return (a row for each player and game, each player's history after the last one)."""
    order = dict(zip(games["game_id"], range(len(games))))
    table = player_games[player_games["game_id"].isin(order)].join(chances, on=["game_id", "player_id"])
    for volume in CHANCES:
        team = table.groupby(["game_id", "team"])[volume].transform("sum")
        table[f"part_{volume}"] = (table[volume] / team.where(team > 0)).fillna(0.0)
    table = table.assign(order=table["game_id"].map(order)).sort_values("order", kind="stable")
    histories, rows = defaultdict(History), []
    for row in table.to_dict("records"):
        history = histories[row["player_id"]]
        is_start = row["position"] != "QB" or qbs.get((row["game_id"], row["team"])) == row["player_id"]
        rows.append({"game_id": row["game_id"], "player_id": row["player_id"]} | history.describe())
        history.add(row, is_start)
    return pd.DataFrame(rows).set_index(["game_id", "player_id"]), dict(histories)


class History:
    def __init__(self):
        self.games = 0
        self.recent = {volume: deque(maxlen=RECENT) for volume in CHANCES}
        self.snaps = deque(maxlen=RECENT)
        self.targets = deque(maxlen=RECENT)  # the count, for the tag. The model uses shares
        self.faded = dict.fromkeys(CHANCES.values(), 0.0)

    def describe(self):
        row = {"length": self.games / (self.games + USUAL_LENGTH), "snap_trend": trend(self.snaps)}
        row["targets_jump"] = trend(self.targets)
        row["usual_attempts"] = np.mean(self.recent["attempts"]) if self.games else np.nan
        for volume, chance in CHANCES.items():
            row[f"steady_{volume}"] = steadiness(self.recent[volume])
            row[f"trend_{volume}"] = trend(self.recent[volume])
            row[f"faded_{chance}"] = self.faded[chance]
        return row

    def add(self, row, is_start):
        for chance in self.faded:
            value = 0.0 if pd.isna(row[chance]) else row[chance]
            self.faded[chance] = (1 - RATE_FADE) * self.faded[chance] + value
        if not is_start:
            return
        self.games += 1
        self.targets.append(row["targets"])
        for volume in CHANCES:  # a QB's passes are counted, everyone else's share is used
            value = row["attempts"] if volume == "attempts" else row[f"part_{volume}"]
            self.recent[volume].append(value)
        if pd.notna(row["snap_share"]):
            self.snaps.append(row["snap_share"])


def add_records(rows, records, chances):
    """Join the records to stage 10's rows, and what each chance count then was."""
    actual = chances[list(CHANCES.values())].fillna(0.0).add_prefix("actual_")
    key = ["game_id", "player_id"]
    rows = rows.join(records, on=key).join(actual, on=key)
    names = list(actual.columns)
    return rows.assign(**rows[names].fillna(0.0))


# --- Inputs for one market --------------------------------------------------


def average_shares(training, volume):
    return training.groupby("position")[f"share_{volume}"].mean().to_dict()


def pull_inputs(rows, volume, averages):
    """How far his share is from average, times how long and how steady his record is."""
    far = rows[f"share_{volume}"] - rows["position"].map(averages)
    return {"far_x_length": far * rows["length"], "far_x_steady": far * rows[f"steady_{volume}"]}


def add_frozen_inputs(rows, volume, averages):
    """The inputs of the frozen versions, which don't use any for QBs."""
    rows = rows.assign(**pull_inputs(rows, volume, averages), own_trend=rows[f"trend_{volume}"])
    return add_experience(rows, volume) if "young" in rows else rows


# --- Stage 16: experience ---------------------------------------------------


def find_young(rows, rookie_seasons):
    """1 for a player in his first two seasons. `rookie_seasons` maps each player to his first."""
    seasons = rows["season"] - rows["player_id"].map(rookie_seasons)
    return seasons.between(0, YOUNG_SEASONS - 1).astype(float)  # not known counts as no


def add_experience(rows, volume):
    """Let a recent trend count differently for young players. The model has both already."""
    return rows.assign(young_x_trend=rows["young"] * rows[f"trend_{volume}"])


EXPERIENCE_INPUTS = [("share", "young"), ("share", "young_x_trend")]


def is_rising(rows):
    """A young receiver whose last-3 targets are well above his last 8. Only a tag uses this."""
    is_receiver = rows["position"].isin(["WR", "TE"])
    return is_receiver & (rows["young"] == 1) & (rows["targets_jump"] >= TARGETS_JUMP)


def add_inputs(rows, market, pull, is_training):
    """Add the ideas' columns. Averages come from the training rows only."""
    volume, chance = market.volume, CHANCES[market.volume]
    training = rows[is_training]
    if volume == "attempts":
        far = (rows["usual_attempts"] - rows["team_attempts"]).fillna(0.0)
        pulls = {"own_far": far, "far_x_length": far * rows["length"],
                 "far_x_steady": far * rows["steady_attempts"]}  # fmt: skip
    else:
        pulls = pull_inputs(rows, volume, average_shares(training, volume))
    groups = training.groupby("position")
    usual = groups[f"actual_{chance}"].sum() / groups[f"actual_{volume}"].sum()
    faded = rows[f"faded_{RATES[market.rate][1]}"]
    return rows.assign(
        **pulls,
        own_trend=rows[f"trend_{volume}"],
        chance_quality=(rows[f"faded_{chance}"] + pull * rows["position"].map(usual)) / (faded + pull),
    )


def idea_inputs(idea, market):
    """Return the inputs an idea adds, as (part of the model, column)."""
    is_qb = market.volume == "attempts"
    if idea == QUALITY:
        return [("rate", "chance_quality")]
    if idea == TRENDS:
        return [("team", "own_trend")] if is_qb else [("share", "snap_trend"), ("share", "own_trend")]
    names = ["far_x_length", "far_x_steady"]
    return [("team", name) for name in ["own_far", *names]] if is_qb else [("share", name) for name in names]


# --- Judging -----------------------------------------------------------------


def beat_rates(rows, projection, market):
    """How often each quarter of players beat a projection, lowest quarter first."""
    quarter = pd.qcut(rows[f"last8_{market.name}"], 4, labels=False)
    beat = rows[f"actual_{market.name}"] > projection
    return [float(rate) for rate in beat.groupby(quarter).mean()]


def passes_final_check(before, after, most_worse=0.02):
    """Top and bottom closer to 50%, and no middle quarter more than 2 points further."""
    far = [(abs(b - 0.5), abs(a - 0.5)) for b, a in zip(before, after)]
    ends = all(now < then for then, now in (far[0], far[3]))
    return ends and all(now - then <= most_worse + 1e-12 for then, now in far[1:3])
