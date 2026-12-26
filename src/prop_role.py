"""Stage 17: the Role Score, a receiver's expected targets from his recent role.

The rules are in outputs/stage17_definitions.md. Games are gone through in order, and each
player's numbers are written BEFORE looking at the game, as in src/props.py. Upcoming games work
the same way, so the live code and the test are one piece of code.
"""

from collections import defaultdict, deque

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src.data import MOVED_TEAMS
from src.prop_models import MIN_GAMES, apply_ridge, fit_ridge
from src.props import FIRST_SNAP_SEASON, TEAM_RECENT

RECENT, SHORT = 8, 3
LEFT_EARLY = 0.75  # under this part of his usual snap share, if he was also named as injured
LATE_GAMES, LOSING, RANKS = 13, 0.35, (3, 4, 5)
FIRST_LEARNED, LAST_LEARNED = 2013, 2017

INPUTS = [
    "share_1", "share_3", "share_8", "snaps_1", "snaps_3", "snaps_8", "targets_per_snap",
    "air_share", "recent_yards", "is_te", "young", "team_usual",
]  # fmt: skip
LATE = "out_of_race"

OLD_CODES = {"ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU", "SL": "LA"} | MOVED_TEAMS
INJURED = r"([A-Z]{2,3})-\s?(\d+)-[A-Z][\w\.\-']+(?: [A-Z][\w\-']+)? was injured"


# --- Downloading ------------------------------------------------------------


def load_rosters(seasons):
    """Weekly rosters with today's team codes. One season at a time: column types differ."""
    columns = ["season", "week", "team", "gsis_id", "status", "jersey_number"]
    tables = [nfl.load_rosters_weekly([s]).select(columns).to_pandas() for s in seasons]
    rosters = pd.concat(tables)
    return rosters.assign(team=rosters["team"].replace(OLD_CODES))


def find_injured(plays, rosters):
    """Return {(game, player)} for everyone play-by-play names as injured."""
    named = plays["desc"].fillna("").str.extractall(INJURED).reset_index(level=1, drop=True)
    named.columns = ["team", "number"]
    named = named.join(plays[["game_id", "season", "week"]])
    named = named.assign(
        team=named["team"].replace(OLD_CODES), number=pd.to_numeric(named["number"]).astype(float)
    )
    rosters = rosters.assign(number=pd.to_numeric(rosters["jersey_number"], errors="coerce"))
    rosters = rosters.dropna(subset=["number", "gsis_id"]).astype({"number": float})
    key = ["season", "week", "team", "number"]
    found = named.merge(rosters[key + ["gsis_id"]].drop_duplicates(key), on=key)
    return set(zip(found["game_id"], found["gsis_id"]))


def load_injured(seasons, rosters):
    columns = ["game_id", "season", "week", "desc"]
    plays = pd.concat(
        [nfl.load_pbp([s]).select(columns).to_pandas() for s in seasons], ignore_index=True
    )
    return find_injured(plays, rosters)


def combine_roles(player_games, stats, snaps, players, injured):
    """Add snaps, air yards and injuries to each player's games, and his part of the team's."""
    key = ["game_id", "player_id"]
    ids = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id")
    snaps = snaps.assign(player_id=snaps["pfr_player_id"].map(ids.set_index("pfr_id")["gsis_id"]))
    snaps = snaps[snaps["offense_snaps"] > 0].dropna(subset=["player_id"]).drop_duplicates(key)
    snaps = snaps.set_index(key)[["offense_snaps", "offense_pct"]]
    air = stats.drop_duplicates(key).set_index(key)["receiving_air_yards"].rename("air")
    table = player_games.join(snaps, on=key).join(air, on=key)
    table["air"] = table["air"].fillna(0.0)
    for column in ["targets", "air"]:
        team = table.groupby(["game_id", "team"])[column].transform("sum")
        table[f"part_{column}"] = (table[column] / team.where(team > 0)).fillna(0.0)
    named = [pair in injured for pair in zip(table["game_id"], table["player_id"])]
    return table.assign(injured=named)


# --- One player's record ----------------------------------------------------


def average(values):
    values = [value for value in values if pd.notna(value)]
    return float(np.mean(values)) if values else np.nan


def left_injured(games):
    """Whether he was named as injured in his last game and played far less than usual."""
    if len(games) < 2 or not games[-1]["injured"]:
        return False
    usual = average(game["offense_pct"] for game in games[:-1][-RECENT:])
    return bool(games[-1]["offense_pct"] < LEFT_EARLY * usual)  # not known counts as no


def describe(games):
    """The Role Score's inputs from a player's earlier games, oldest first."""
    left = left_injured(games)
    row = {"left_injured": left, "enough_games": len(games) >= MIN_GAMES,
           "usual_targets": average(game["targets"] for game in games[-RECENT:])}  # fmt: skip
    games = games[:-1] if left else games
    last = games[-RECENT:]
    counted = [game for game in last if pd.notna(game["offense_snaps"])]
    snaps = sum(game["offense_snaps"] for game in counted)
    for count in (1, SHORT, RECENT):
        row[f"share_{count}"] = average(game["part_targets"] for game in games[-count:])
        row[f"snaps_{count}"] = average(game["offense_pct"] for game in games[-count:])
    row["targets_per_snap"] = sum(g["targets"] for g in counted) / snaps if snaps else np.nan
    row["air_share"] = average(game["part_air"] for game in last)
    row["recent_yards"] = average(game["receiving_yards"] for game in last)
    return row


def rank_receivers(lately, status, histories):
    """Return {player: his rank in recent targets} among those who can play, before kickoff.

    `lately` holds everyone who played for the team in its last 4 games. `status` maps those on
    its roster to how much they count as missing.
    """
    can_play = [player for player in lately if status.get(player, 1) < 1]

    def order(player):
        last = histories[player][-RECENT:]
        return (-average(g["targets"] for g in last), -average(g["receiving_yards"] for g in last), player)

    receivers = [p for p in can_play if histories[p][-1]["position"] in ("RB", "WR", "TE")]
    return {player: place for place, player in enumerate(sorted(receivers, key=order), start=1)}


def is_out_of_race(results):
    return len(results) >= LATE_GAMES and np.mean(results) < LOSING


def describe_roles(games, roles, statuses, wanted):
    """Return a row for each wanted player and game, from earlier games only.

    `wanted` maps (game, team) to the players to describe. It never affects anyone's numbers.
    Only games with played stats and a score update what is known, so upcoming ones are safe.
    """
    played = {key: group for key, group in _by_team(roles)}
    histories = defaultdict(lambda: deque(maxlen=RECENT + 1))  # one more, if a game is left out
    lineups = defaultdict(lambda: deque(maxlen=TEAM_RECENT))
    results = defaultdict(list)  # (season, team) -> 1 for a win, half for a tie
    rows = []
    for game in games.itertuples():
        for team in [game.home_team, game.away_team]:
            players = wanted.get((game.game_id, team), [])
            late = {}
            if players and game.game_type == "REG" and is_out_of_race(results[game.season, team]):
                lately = {player for lineup in lineups[team] for player in lineup}
                status = statuses.get((game.season, game.week, team), {})
                late = rank_receivers(lately, status, {p: list(histories[p]) for p in lately})
            for player in players:
                row = {"game_id": game.game_id, "player_id": player}
                rows.append(
                    row | describe(list(histories[player])) | {LATE: float(late.get(player) in RANKS)}
                )
        # Only now look at what happened, for use in later games.
        for team in [game.home_team, game.away_team]:
            stats = played.get((game.game_id, team), [])
            for row in stats:
                histories[row["player_id"]].append(row)
            if stats:
                lineups[team].append([row["player_id"] for row in stats])
        if game.game_type == "REG" and pd.notna(game.home_score) and pd.notna(game.away_score):
            home = np.sign(game.home_score - game.away_score) / 2 + 0.5
            results[game.season, game.home_team].append(home)
            results[game.season, game.away_team].append(1 - home)
    return pd.DataFrame(rows).set_index(["game_id", "player_id"])


def _by_team(roles):
    columns = ["player_id", "position", "targets", "receiving_yards", "offense_snaps", "offense_pct",
               "part_targets", "part_air", "injured"]  # fmt: skip
    groups = defaultdict(list)
    records = roles[columns].to_dict("records")
    for game, team, row in zip(roles["game_id"], roles["team"], records):
        groups[game, team].append(row)
    return groups.items()


def list_wanted(rows):
    """{(game, team): the WRs and TEs in these rows}."""
    rows = rows[rows["position"].isin(["WR", "TE"])]
    return rows.groupby(["game_id", "team"])["player_id"].agg(list).to_dict()


# --- The score --------------------------------------------------------------


def add_player_facts(rows):
    """What isn't in his record: his position and his team's rating."""
    return rows.assign(
        is_te=(rows["position"] == "TE").astype(float), team_usual=rows["team_targets"]
    )


def fit_score(rows, names=tuple(INPUTS)):
    """Learn expected targets. `rows` needs `actual_targets`."""
    rows = rows.dropna(subset=list(names))
    return fit_ridge(rows[list(names)], rows["actual_targets"])


def role_score(rows, model):
    """His expected share of the team's targets. A missing input counts as average."""
    centers = {name: value["center"] for name, value in model["inputs"].items()}
    targets = apply_ridge(model, rows[list(centers)].fillna(centers))
    return targets / rows["team_usual"]


def add_role_scores(tables, games, roles, model):
    """Add the frozen score to live tables, and who left his last game injured.

    `games` has the finished games and then the upcoming ones. `roles` has the finished ones.
    """
    wanted = list_wanted(next(iter(tables.values())))
    found = describe_roles(games, roles, {}, wanted)  # no statuses: Part B isn't used
    result = {}
    for weight, table in tables.items():
        rows = add_player_facts(table.join(found, on=["game_id", "player_id"]))
        left = rows["left_injured"].eq(True)  # not known, as for an RB, counts as no
        result[weight] = rows.assign(role_score=role_score(rows, model), left_injured=left)
    return result
