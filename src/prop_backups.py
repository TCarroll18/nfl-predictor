"""Stage 20: who takes over the carries when a team's lead running back is out.

The rules are in outputs/stage20_definitions.md. Games are gone through in order, and only what was
known before each kickoff is used, as in src/props.py.
"""

from collections import defaultdict, deque

import pandas as pd

from src.props import TEAM_RECENT, VOLUMES, Player

INPUTS = [("share", "lead_out_next"), ("share", "lead_out_other")]


def find_missing_leads(games, player_games, statuses, share_weight):
    """Return {(game, team): his usual share of the carries} where the lead back is out."""
    played = defaultdict(list)
    for row in player_games.to_dict("records"):
        played[row["game_id"], row["team"]].append(row)
    players, found = {}, {}
    lineups = defaultdict(lambda: deque(maxlen=TEAM_RECENT))
    for game in games.itertuples():
        for team in [game.home_team, game.away_team]:
            status = statuses.get((game.season, game.week, team), {})
            lately = {p: share for lineup in lineups[team] for p, share in lineup.items()}
            if lately and status:
                lead = max(lately, key=lambda p: (lately[p], p))
                if status.get(lead, 1) >= 1:  # not listed means no longer on the team
                    found[game.game_id, team] = lately[lead]
        for team in [game.home_team, game.away_team]:
            stats = played.get((game.game_id, team))
            if not stats:
                continue
            volumes = {volume: sum(row[volume] for row in stats) for volume in VOLUMES}
            for row in stats:
                state = players.setdefault(row["player_id"], Player(row["position"]))
                state.position = row["position"]
                state.add_game(row, volumes, share_weight)
            lineups[team].append(
                {row["player_id"]: players[row["player_id"]].share("carries")
                 for row in stats if row["position"] == "RB"}
            )  # fmt: skip
    return found


def add_missing_lead(rows, missing):
    """Add the lead back's share to the next back's row, and to every other back's."""
    share = pd.Series([missing.get(key, 0.0) for key in zip(rows["game_id"], rows["team"])], rows.index)
    backs = rows[rows["position"] == "RB"].sort_values(
        ["share_carries", "player_id"], ascending=[False, True]
    )
    next_up = backs.drop_duplicates(["game_id", "team"]).index
    is_next = rows.index.isin(next_up)
    return rows.assign(
        lead_out=share, lead_out_next=share.where(is_next, 0.0), lead_out_other=share.where(~is_next, 0.0)
    )
