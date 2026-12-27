"""Stage 23: a Role Score for running backs, their expected carries from their recent role.

The rules are in outputs/stage23_definitions.md. It works like the receivers' score in
src/prop_role.py. Games are gone through in order, and only earlier games are used.
"""

from collections import defaultdict, deque

import numpy as np
import pandas as pd

from src.prop_models import MIN_GAMES, apply_ridge, fit_ridge
from src.prop_role import RECENT, SHORT, average, left_injured

INPUTS = [
    "share_1", "share_3", "share_8", "snaps_1", "snaps_3", "snaps_8", "carries_per_snap",
    "recent_yards", "young", "team_usual",
]  # fmt: skip
LEAST_CARRIES = 4  # a game over his last 8, to be learned from
COLUMNS = ["player_id", "carries", "rushing_yards", "offense_snaps", "offense_pct", "part_carries", "injured"]


def add_carry_share(roles):
    """Add each player's part of his team's carries in each game."""
    team = roles.groupby(["game_id", "team"])["carries"].transform("sum")
    return roles.assign(part_carries=(roles["carries"] / team.where(team > 0)).fillna(0.0))


def describe_back(games):
    """The score's inputs from a back's earlier games, oldest first."""
    left = left_injured(games)
    row = {"left_injured": left, "enough_games": len(games) >= MIN_GAMES,
           "usual_carries": average(game["carries"] for game in games[-RECENT:])}  # fmt: skip
    games = games[:-1] if left else games
    last = games[-RECENT:]
    counted = [game for game in last if pd.notna(game["offense_snaps"])]
    snaps = sum(game["offense_snaps"] for game in counted)
    for count in (1, SHORT, RECENT):
        row[f"share_{count}"] = average(game["part_carries"] for game in games[-count:])
        row[f"snaps_{count}"] = average(game["offense_pct"] for game in games[-count:])
    row["carries_per_snap"] = sum(g["carries"] for g in counted) / snaps if snaps else np.nan
    row["recent_yards"] = average(game["rushing_yards"] for game in last)
    return row


def describe_backs(games, roles, wanted):
    """Return a row for each wanted back and game. `wanted` maps (game, team) to players."""
    played = defaultdict(list)
    for game, row in zip(roles["game_id"], roles[COLUMNS].to_dict("records")):
        played[game].append(row)
    histories = defaultdict(lambda: deque(maxlen=RECENT + 1))  # one more, if a game is left out
    rows = []
    for game in games.itertuples():
        for team in [game.home_team, game.away_team]:
            for player in wanted.get((game.game_id, team), []):
                rows.append({"game_id": game.game_id, "player_id": player} | describe_back(list(histories[player])))
        # Only now look at what happened, for use in later games.
        for row in played.get(game.game_id, []):
            histories[row["player_id"]].append(row)
    return pd.DataFrame(rows).set_index(["game_id", "player_id"])


def list_backs(rows):
    """{(game, team): the running backs in these rows}."""
    backs = rows[rows["position"] == "RB"]
    return backs.groupby(["game_id", "team"])["player_id"].agg(list).to_dict()


def fit_score(rows):
    """Learn expected carries. `rows` needs `actual_carries`."""
    rows = rows.dropna(subset=INPUTS)
    return fit_ridge(rows[INPUTS], rows["actual_carries"])


def back_score(rows, model):
    """His expected share of the team's carries. A missing input counts as average."""
    centers = {name: value["center"] for name, value in model["inputs"].items()}
    return apply_ridge(model, rows[list(centers)].fillna(centers)) / rows["team_usual"]


def add_back_scores(tables, games, roles, model):
    """Add the frozen score to live tables' running backs, and who left his last game injured.

    `games` has the finished games and then the upcoming ones. `roles` has the finished ones.
    Everyone else keeps a blank score, which nothing uses. The tables need `young`.
    """
    found = describe_backs(games, add_carry_share(roles), list_backs(next(iter(tables.values()))))
    result = {}
    for weight, table in tables.items():
        # Only what the score needs, because the receivers' score uses some of the same names.
        rows = table[["game_id", "player_id", "position", "young"]].join(found, on=["game_id", "player_id"])
        rows = rows.assign(team_usual=table["team_carries"])
        is_back = rows["position"] == "RB"
        left = table["left_injured"] | rows["left_injured"].eq(True)
        result[weight] = table.assign(back_role=back_score(rows, model).where(is_back), left_injured=left)
    return result
