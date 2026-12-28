"""A boost for receivers when the opponent is missing two or more starting cornerbacks.

This was the owner's decision. It hasn't passed the usual test. The definitions are fixed in
outputs/corner_boost_rules.md, and the two boosts in outputs/corner_boost.json.
"""

from pathlib import Path

import pandas as pd

from src.data import MOVED_TEAMS

BOOST = Path("outputs/corner_boost.json")
UNBOOSTED_LOG = Path("predictions/props_unboosted_log.csv")
VERSION = "props-v6"  # the version of a boosted projection. The others keep theirs
CORNER = "CB"
STARTER_SHARE = 0.60  # of his team's defensive snaps, on average
FEWEST_GAMES = 3
RECENT_GAMES = 4  # he must have played in one of his team's last 4
FEWEST_MISSING = 2
MISSING = 1.0  # Out, Doubtful or on a reserve list. Questionable counts as less


def find_corner_snaps(snaps, rosters, players):
    """Return each player's share of his team's defensive snaps in each game, and if he is a corner.

    Snap counts sometimes only say DB. Then that week's roster says whether he is a corner.
    """
    ids = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id")
    snaps = snaps.assign(
        player_id=snaps["pfr_player_id"].map(ids.set_index("pfr_id")["gsis_id"]),
        team=snaps["team"].replace(MOVED_TEAMS),
        share=snaps["defense_pct"],
    )
    snaps = snaps[snaps["defense_snaps"] > 0].dropna(subset=["player_id"])
    listed = rosters[rosters["depth_chart_position"] == CORNER]
    listed = set(zip(listed["season"], listed["week"], listed["gsis_id"]))
    keys = zip(snaps["season"], snaps["week"], snaps["player_id"])
    on_roster = pd.Series([key in listed for key in keys], index=snaps.index)
    is_corner = (snaps["position"] == CORNER) | ((snaps["position"] == "DB") & on_roster)
    return snaps.assign(is_corner=is_corner)[["game_id", "team", "player_id", "share", "is_corner"]]


def find_missing_corners(games, corner_snaps, statuses, wanted):
    """Return {(game, team): the starting corners it is missing}, for the `wanted` games.

    `games` has every game this season and earlier, in order. Only games on earlier days are used.
    `statuses` maps (season, week, team) to {player: how likely he is to miss it}.
    """
    by_team = dict(list(corner_snaps.groupby("team")))
    days = games["kickoff"].dt.normalize()
    found = {}
    for game in games[games["game_id"].isin(wanted)].itertuples():
        earlier = games[(games["season"] == game.season) & (days < game.kickoff.normalize())]
        for team in [game.home_team, game.away_team]:
            played = earlier[(earlier["home_team"] == team) | (earlier["away_team"] == team)]
            order = {game_id: number for number, game_id in enumerate(played["game_id"])}
            status = statuses.get((game.season, game.week, team), {})
            rows = by_team.get(team)
            rows = [] if rows is None else rows[rows["game_id"].isin(order)]
            missing = []
            for player, his in rows.groupby("player_id") if len(rows) else []:
                numbers = his["game_id"].map(order)
                is_starter = (
                    his.loc[numbers.idxmax(), "is_corner"]
                    and len(his) >= FEWEST_GAMES
                    and his["share"].mean() >= STARTER_SHARE
                    and numbers.max() >= len(order) - RECENT_GAMES
                )
                if is_starter and status.get(player, 0.0) >= MISSING:
                    missing.append(player)
            found[game.game_id, team] = missing
    return found


def faces_missing_corners(rows, missing):
    """Whether each player's opponent is missing two or more starting corners."""
    keys = zip(rows["game_id"], rows["opponent"])
    return pd.Series([len(missing.get(key, [])) >= FEWEST_MISSING for key in keys], index=rows.index)


def find_boost(rows, market_name, settings, missing):
    """What to add to each player's projection, such as 0.024 for 2.4%, or 0."""
    share = settings["boosts"].get(market_name, 0.0) if settings and settings["in_use"] else 0.0
    return faces_missing_corners(rows, missing or {}).map({True: share, False: 0.0})
