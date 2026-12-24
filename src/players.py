"""Measure how much of each team's usual lineup is missing before a game.

Elo already reflects long absences, because the team has been playing without
those players. So the model input is the CHANGE: how much is missing this week
compared with the team's recent games.
"""

from collections import defaultdict, deque

import nflreadpy as nfl
import pandas as pd

from src.data import MOVED_TEAMS

# Before 2016, the weekly rosters don't show who was on a reserve list at the
# time. Snap counts from 2015 are only used as history.
FIRST_PLAYER_SEASON = 2016

# How much each injury report status counts as missing. In
# 2016-2017, Questionable regulars lost about 30% of their usual snaps.
REPORT_WEIGHTS = {"Out": 1.0, "Doubtful": 1.0, "Questionable": 0.30}

# Lists of players who can't play: injured reserve, physically unable to
# perform, non-football injury and suspended.
RESERVE_STATUSES = ["RES", "PUP", "NFI", "NWT", "SUS"]
# INA (inactive) is only announced shortly before kickoff, so it is treated
# exactly like ACT (active): the player is on the team, and nothing more.
ON_TEAM_STATUSES = ["ACT", "INA"] + RESERVE_STATUSES

# QBs are left out because the QB change input already covers them.
POSITION_GROUPS = {
    "offensive_line": ["T", "G", "C", "OL", "OT", "OG"],
    "receivers": ["WR", "TE"],
    "running_backs": ["RB", "FB", "HB"],
    "defensive_front": ["DE", "DT", "NT", "DL", "LB", "OLB", "ILB", "MLB"],
    "secondary": ["CB", "FS", "SS", "S", "DB"],
}
GROUP_OF_POSITION = {
    position: group
    for group, positions in POSITION_GROUPS.items()
    for position in positions
}
OFFENSE = ["offensive_line", "receivers", "running_backs"]
DEFENSE = ["defensive_front", "secondary"]

# Three levels of detail: one total, two sides of the ball, or five groups.
DETAILS = {
    "total": {"total": OFFENSE + DEFENSE},
    "sides": {"offense": OFFENSE, "defense": DEFENSE},
    "groups": {group: [group] for group in POSITION_GROUPS},
}

REGULAR_SHARE = 0.5  # a regular usually plays at least half the snaps
TEAM_UPDATE_WEIGHT = 0.06  # the same speed as the team's QB average


def load_snaps(seasons):
    """Download snap counts and return each player's share of his side's snaps."""
    snaps = nfl.load_snap_counts(list(seasons)).to_pandas()
    players = nfl.load_players().to_pandas()
    # Snap counts use a different player ID, so translate it.
    ids = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id")
    snaps["player_id"] = snaps["pfr_player_id"].map(ids.set_index("pfr_id")["gsis_id"])
    return clean_snaps(snaps)


def clean_snaps(snaps):
    """Keep players in a position group who were on the field."""
    # A few positions are combined, such as "C/G". Use the first one.
    group = snaps["position"].str.split("/").str[0].map(GROUP_OF_POSITION)
    share = snaps["offense_pct"].where(group.isin(OFFENSE), snaps["defense_pct"])
    snaps = snaps.assign(
        team=snaps["team"].replace(MOVED_TEAMS), group=group, share=share
    )
    snaps = snaps.dropna(subset=["group", "player_id"])
    return snaps[snaps["share"] > 0][["game_id", "team", "player_id", "group", "share"]]


def load_statuses(seasons, games):
    """Download rosters and injury reports, and combine them."""
    # One season at a time, because the column types differ between seasons.
    rosters = pd.concat(
        [nfl.load_rosters_weekly([season]).to_pandas() for season in seasons]
    )
    injuries = nfl.load_injuries(list(seasons)).to_pandas()
    return combine_statuses(rosters, injuries, games)


def combine_statuses(rosters, injuries, games):
    """Return how much each player on each team counts as missing, by week.

    The result maps (season, week, team) to {player: 0 to 1}.
    """
    kickoffs = {}
    for game in games.itertuples():
        kickoffs[game.season, game.week, game.home_team] = game.kickoff
        kickoffs[game.season, game.week, game.away_team] = game.kickoff

    missing = defaultdict(dict)
    for row in rosters.dropna(subset=["gsis_id"]).itertuples():
        key = (row.season, row.week, MOVED_TEAMS.get(row.team, row.team))
        if key in kickoffs and row.status in ON_TEAM_STATUSES:
            missing[key][row.gsis_id] = float(row.status in RESERVE_STATUSES)

    # Kickoff times are Eastern, and the report's times are in UTC.
    report_times = (
        pd.to_datetime(injuries["date_modified"], utc=True)
        .dt.tz_convert("US/Eastern")
        .dt.tz_localize(None)
    )
    for row, report_time in zip(injuries.itertuples(), report_times):
        key = (row.season, row.week, MOVED_TEAMS.get(row.team, row.team))
        # Skip practice-only listings and anything changed after kickoff.
        if row.report_status not in REPORT_WEIGHTS or key not in kickoffs:
            continue
        if report_time > kickoffs[key]:
            continue
        # The report overrides reserve status, because a player might only
        # have gone on reserve after this game.
        missing[key][row.gsis_id] = REPORT_WEIGHTS[row.report_status]
    return missing


def missing_shares(recent_games, statuses, regulars_only):
    """Return the share of usual playing time that is out this week.

    `recent_games` holds one {player: (group, share)} for each recent game.
    """
    shares = defaultdict(list)
    groups = {}
    for lineup in recent_games:
        for player, (group, share) in lineup.items():
            shares[player].append(share)
            groups[player] = group  # his most recent position

    usual_time = defaultdict(float)
    missing_time = defaultdict(float)
    for player, played in shares.items():
        if player not in statuses:  # he has left the team
            continue
        # Average only the games he played, so an injury doesn't make him
        # look like a part-time player.
        usual = sum(played) / len(played)
        if regulars_only and usual < REGULAR_SHARE:
            continue
        usual_time[groups[player]] += usual
        missing_time[groups[player]] += usual * statuses[player]

    result = {}
    for detail, parts in DETAILS.items():
        for part, part_groups in parts.items():
            usual = sum(usual_time[group] for group in part_groups)
            out = sum(missing_time[group] for group in part_groups)
            result[f"{detail}_{part}"] = out / usual if usual > 0 else 0.0
    return result


def run_missing_players(games, snaps, statuses, window, regulars_only):
    """Return the missing-player inputs for every game from 2016 on.

    Each input is the home team's change minus the away team's. Above zero
    means the home team is missing more than usual, compared with the away
    team, so a sensible model gives these inputs a NEGATIVE weight.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")

    lineups = defaultdict(dict)
    for row in snaps.itertuples():
        lineups[row.game_id, row.team][row.player_id] = (row.group, row.share)

    recent = defaultdict(lambda: deque(maxlen=window))  # team -> last lineups
    team_averages = {}  # team -> its average missing shares in recent games
    rows = {}

    for game in games.itertuples():
        changes = {}
        for side in ["home", "away"]:
            team = getattr(game, f"{side}_team")
            if game.season >= FIRST_PLAYER_SEASON:
                now = missing_shares(
                    recent[team], statuses[game.season, game.week, team], regulars_only
                )
                average = team_averages.get(team, now)
                changes[side] = {part: now[part] - average[part] for part in now}
                team_averages[team] = {
                    part: average[part] + TEAM_UPDATE_WEIGHT * changes[side][part]
                    for part in now
                }
        if changes:
            rows[game.Index] = {
                f"missing_{part}": changes["home"][part] - changes["away"][part]
                for part in changes["home"]
            } | {
                # Each team's own change, to show how far it moves the spread.
                f"{side}_missing_change": changes[side]["total_total"]
                for side in ["home", "away"]
            }

        # Only now add this game's lineups, for use in later games.
        for team in [game.home_team, game.away_team]:
            recent[team].append(lineups[game.game_id, team])

    return pd.DataFrame.from_dict(rows, orient="index")
