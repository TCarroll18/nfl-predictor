"""Count the players newly missing from a game, for the stage 18 total.

New total = the stage 12 total + an adjustment for missing players on both teams. The
definitions are fixed in outputs/stage18_definitions.md.
"""

from collections import defaultdict, deque

import pandas as pd

from src.players import DEFENSE, FIRST_PLAYER_SEASON, OFFENSE

MISSING_OFFENSE, MISSING_DEFENSE = "missing_offense", "missing_defense"
INPUTS = [MISSING_OFFENSE, MISSING_DEFENSE]
SIDE_OF_GROUP = dict.fromkeys(OFFENSE, MISSING_OFFENSE) | dict.fromkeys(DEFENSE, MISSING_DEFENSE)
WINDOW = 16  # games, the same as for the win model's input
FADE = 0.85  # what is left of an absence after each game, as in the total's team averages


def count_missing(recent_games, statuses):
    """Return one team's newly missing offense and defense, in full-time players.

    `recent_games` holds one {player: (group, share)} for each recent game, oldest first.
    `statuses` maps each player on the team to how likely he is to miss this game.
    """
    shares, last_played = defaultdict(list), {}
    for number, lineup in enumerate(recent_games):
        for player, (group, share) in lineup.items():
            shares[player].append(share)
            last_played[player] = (number, group)
    missing = dict.fromkeys(INPUTS, 0.0)
    for player, played in shares.items():
        number, group = last_played[player]
        games_missed = len(recent_games) - 1 - number
        usual = sum(played) / len(played)
        missing[SIDE_OF_GROUP[group]] += usual * statuses.get(player, 0.0) * FADE**games_missed
    return missing


def run_missing(games, snaps, statuses):
    """Return both inputs for every game from 2016 on, added up across the two teams.

    Games are gone through in order, and each input is worked out BEFORE using that game.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")
    lineups = defaultdict(dict)
    for row in snaps.itertuples():
        lineups[row.game_id, row.team][row.player_id] = (row.group, row.share)

    recent = defaultdict(lambda: deque(maxlen=WINDOW))  # team -> its last lineups
    rows = {}
    for game in games.itertuples():
        teams = [game.home_team, game.away_team]
        if game.season >= FIRST_PLAYER_SEASON:
            counts = [
                count_missing(recent[team], statuses.get((game.season, game.week, team), {}))
                for team in teams
            ]
            rows[game.game_id] = {name: sum(count[name] for count in counts) for name in INPUTS}
        for team in teams:  # only now, for use in later games
            recent[team].append(lineups.get((game.game_id, team), {}))
    return pd.DataFrame.from_dict(rows, orient="index", columns=INPUTS)
