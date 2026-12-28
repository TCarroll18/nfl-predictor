"""An adjustment for a team's players when its top receiver has just gone out.

This was the owner's decision. It hasn't passed the usual test. The definitions are fixed in
outputs/top_receiver_rules.md, and the sizes in outputs/top_receiver.json.
"""

from pathlib import Path

import pandas as pd

TOP_RECEIVER = Path("outputs/top_receiver.json")
UNADJUSTED_LOG = Path("predictions/props_unadjusted_log.csv")
VERSION = "props-v7"  # the version of an adjusted projection. The others keep theirs
RECEIVERS = ["WR", "TE"]
TEAM_GAMES = 4  # who counts as one of the team's receivers
LATELY = 2  # he must have played in one of its last 2 games
LEAST_TARGETS = 7
USUAL_GAMES = 8
MISSING = 1.0  # Out, Doubtful or on a reserve list. Questionable counts as less


def find_top_receivers_out(games, player_games, statuses, wanted):
    """Return {(game, team): the top receiver who has just gone out}, for the `wanted` games.

    `games` has every game in order, and only those on earlier days are used. `statuses` maps
    (season, week, team) to {player: how likely he is to miss it}.
    """
    kickoffs = games.set_index("game_id")["kickoff"]
    rows = player_games[player_games["game_id"].isin(kickoffs.index)]
    rows = rows.assign(kickoff=rows["game_id"].map(kickoffs)).sort_values("kickoff", kind="stable")
    usual = rows.groupby("player_id")["targets"].rolling(USUAL_GAMES, min_periods=1).mean()
    rows = rows.assign(usual=usual.droplevel(0))
    rows = rows[rows["position"].isin(RECEIVERS)]
    by_game = dict(list(rows.groupby(["game_id", "team"])))
    sides = pd.concat([games.assign(team=games["home_team"]), games.assign(team=games["away_team"])])
    days = sides["kickoff"].dt.normalize()
    schedule = {team: some.sort_values("kickoff") for team, some in sides.assign(day=days).groupby("team")}
    found = {}
    for game in games[games["game_id"].isin(wanted)].itertuples():
        for team in [game.home_team, game.away_team]:
            earlier = schedule[team]
            earlier = earlier[earlier["day"] < game.kickoff.normalize()]["game_id"].tail(TEAM_GAMES)
            status = statuses.get((game.season, game.week, team), {})
            lately, order = {}, list(earlier)
            for number, game_id in enumerate(order):
                for row in by_game.get((game_id, team), pd.DataFrame()).itertuples():
                    if row.player_id in status:  # still on the team
                        lately[row.player_id] = (row.usual, number)
            if not lately:
                continue
            top = max(lately, key=lambda player: (lately[player][0], player))
            targets, number = lately[top]
            if targets >= LEAST_TARGETS and number >= len(order) - LATELY and status[top] >= MISSING:
                found[game.game_id, team] = top
    return found


def loses_top_receiver(rows, found):
    """Whether each player's own team has just lost its top receiver."""
    return pd.Series([key in found for key in zip(rows["game_id"], rows["team"])], index=rows.index)


def find_change(rows, market_name, is_main, settings, found):
    """What to add to each player's projection, such as 0.05 for 5% or −0.03, or 0."""
    if not settings or not settings["in_use"]:
        return pd.Series(0.0, index=rows.index)
    sizes = settings["changes"].get(market_name, {})
    sizes = is_main.map({True: sizes.get("main", 0.0), False: sizes.get("expanded role", 0.0)})
    return sizes.where(loses_top_receiver(rows, found or {}), 0.0)
