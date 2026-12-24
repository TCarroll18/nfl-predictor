"""Stage 11: what each team loses when players are out, by how good they are.

A player's value is how much he usually plays, adjusted for how well he has played.
A team loses his value minus his likely replacement's. Games are gone through in
order, and each input is written BEFORE looking at that game.

QBs are left out, because the QB change input already covers them.
"""

from collections import defaultdict, deque
from dataclasses import dataclass

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src.data import MOVED_TEAMS
from src.players import (
    DEFENSE,
    FIRST_PLAYER_SEASON,
    GROUP_OF_POSITION,
    OFFENSE,
    POSITION_GROUPS,
    TEAM_UPDATE_WEIGHT,
)

FIRST_VALUE_SEASON = 2013  # the first with snap counts and the stats below
FIRST_CHART_SEASON = 2014
RECENT = 16  # games, the same as for the chosen model's input
AVERAGE_GAMES = 8  # how many games of his position's average are mixed in
ENOUGH_SNAPS = 200  # in a season, to help measure how much players differ
MOST_QUALITY = 2.0  # no snap is worth more than two average ones

# What is counted for each group. The free data has nothing for linemen, so
# only their playing time counts.
STATS = {
    "offensive_line": [],
    "receivers": ["epa", "touches"],
    "running_backs": ["epa", "touches"],
    "defensive_front": ["def_sacks", "def_qb_hits", "def_tackles_for_loss"],
    "secondary": ["def_interceptions", "def_pass_defended"],
}
ALL_STATS = sorted({stat for stats in STATS.values() for stat in stats})
STARTER, BACKUP = "starter", "backup"


@dataclass(frozen=True)
class ValueSettings:
    performance: float  # how much a player's performance changes his value
    clustered: float  # how much extra later injuries in one group count


# A tie goes to the earlier one, so the simplest settings come first.
SETTINGS = [
    ValueSettings(performance, clustered)
    for clustered in [0.0, 0.25, 0.5]
    for performance in [0.0, 0.25, 0.5]
]


# --- Downloading ------------------------------------------------------------


def load_player_games(seasons):
    """Return each player's snaps and stats in each game he played."""
    seasons = list(seasons)
    snaps = nfl.load_snap_counts(seasons).to_pandas()
    stats = nfl.load_player_stats(seasons).to_pandas()
    players = nfl.load_players().to_pandas()
    return clean_player_games(snaps, stats, players)


def clean_player_games(snaps, stats, players):
    ids = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id")
    group = snaps["position"].str.split("/").str[0].map(GROUP_OF_POSITION)
    on_offense = group.isin(OFFENSE)
    snaps = snaps.assign(
        player_id=snaps["pfr_player_id"].map(ids.set_index("pfr_id")["gsis_id"]),
        team=snaps["team"].replace(MOVED_TEAMS),
        group=group,
        share=snaps["offense_pct"].where(on_offense, snaps["defense_pct"]),
        snaps=snaps["offense_snaps"].where(on_offense, snaps["defense_snaps"]),
    ).dropna(subset=["group", "player_id"])
    snaps = snaps[snaps["snaps"] > 0].drop_duplicates(["game_id", "player_id"])
    snaps = snaps[["game_id", "season", "team", "player_id", "group", "share", "snaps"]]

    stats = stats.assign(
        epa=stats["receiving_epa"].fillna(0) + stats["rushing_epa"].fillna(0),
        touches=stats["targets"].fillna(0) + stats["carries"].fillna(0),
    ).drop_duplicates(["game_id", "player_id"])
    snaps = snaps.merge(
        stats[["game_id", "player_id", *ALL_STATS]], on=["game_id", "player_id"], how="left"
    )
    return snaps.fillna(dict.fromkeys(ALL_STATS, 0.0)).reset_index(drop=True)


def clean_charts(charts):
    """Return {(season, week, team): {player: (position, rank)}}. Rank 1 starts."""
    charts = charts[charts["formation"].isin(["Offense", "Defense"])]
    charts = charts.dropna(subset=["week", "gsis_id"])
    result = defaultdict(dict)
    for row in charts.itertuples():
        if row.position not in GROUP_OF_POSITION:
            continue
        key = (int(row.season), int(row.week), MOVED_TEAMS.get(row.club_code, row.club_code))
        rank = int(row.depth_team)
        known = result[key].get(row.gsis_id)
        if known is None or rank < known[1]:
            result[key][row.gsis_id] = (row.position, rank)
    return dict(result)


def previous_charts(charts, games):
    """Return {(game, team): the team's chart from before that week}.

    The weekly charts have no dates, so a game's own chart might have been changed
    after kickoff. The one before it can't have been. In week 1 that is the last
    chart of the season before.
    """
    weeks = defaultdict(list)
    for season, week, team in sorted(charts):
        weeks[team].append((season, week))
    result = {}
    for game in games.itertuples():
        for team in [game.home_team, game.away_team]:
            earlier = [when for when in weeks[team] if when < (game.season, game.week)]
            result[game.game_id, team] = charts[(*earlier[-1], team)] if earlier else {}
    return result


# --- What is normal for each position ---------------------------------------


def measure_positions(player_games):
    """Return each group's usual rates per snap, how much players differ, and more.

    `player_games` must only hold seasons before the one being predicted.
    """
    normal = {}
    for group, rows in player_games.groupby("group"):
        stats = STATS[group]
        seasons = rows.groupby(["season", "player_id"])[["snaps", *stats]].sum()
        seasons = seasons[seasons["snaps"] >= ENOUGH_SNAPS]
        spreads = {stat: (seasons[stat] / seasons["snaps"]).std(ddof=0) for stat in stats}
        if not all(spread > 0 for spread in spreads.values()):
            raise ValueError(f"The {group} can't be compared, because they are all alike.")
        normal[group] = {
            "rates": {stat: rows[stat].sum() / rows["snaps"].sum() for stat in stats},
            "spreads": spreads,
            "snaps": rows["snaps"].mean(),
            "shares": {
                role: rows.loc[rows["role"] == role, "share"].mean() for role in [STARTER, BACKUP]
            },
        }
    return normal


def rate_performance(games, group, normal):
    """How far above average he has played, per snap. Little data gives about zero.

    `games` holds his (snaps, stats) in recent games. Zero is average, and 1 is one
    typical gap between players. Each stat counts equally.
    """
    if not STATS[group] or not games:
        return 0.0
    usual = normal[group]
    extra = AVERAGE_GAMES * usual["snaps"]
    snaps = sum(count for count, _ in games)
    scores = []
    for stat in STATS[group]:
        average = usual["rates"][stat]
        rate = (sum(stats[stat] for _, stats in games) + extra * average) / (snaps + extra)
        scores.append((rate - average) / usual["spreads"][stat])
    return float(np.mean(scores))


def usual_share(shares, group, role, normal):
    """The median of his recent snap shares, pulled toward his position's average.

    The median means a game he left early doesn't make him look like a part-timer.
    """
    average = normal[group]["shares"][role]
    if not shares:
        return average
    return (len(shares) * np.median(shares) + AVERAGE_GAMES * average) / (
        len(shares) + AVERAGE_GAMES
    )


def value_of(share, performance, strength):
    return share * min(max(1 + strength * performance, 0.0), MOST_QUALITY)


# --- What a team loses ------------------------------------------------------


def find_replacement(player, group, position, missing_chart, chart, healthy, used):
    """Return the next healthy player in his group, or None.

    Someone who already started beside him can't replace him. `missing_chart` is
    the chart from his last game, and `healthy` maps players to their usual share.
    """
    options = []
    for other, (other_position, rank) in chart.items():
        if other == player or other in used or other not in healthy:
            continue
        if GROUP_OF_POSITION[other_position] != group:
            continue
        if missing_chart.get(other, ("", 2))[1] == 1:
            continue
        options.append((other_position != position, rank, -healthy[other], other))
    return min(options)[-1] if options else None


def add_losses(losses, clustered):
    """Add up one group's losses. All but the biggest count extra."""
    losses = sorted(losses, reverse=True)
    return sum(loss * (1 if place == 0 else 1 + clustered) for place, loss in enumerate(losses))


class Team:
    """What a team's players have done in its recent games."""

    def __init__(self):
        self.lineups = deque(maxlen=RECENT)  # {player: (group, share)} for each game
        self.charts = deque(maxlen=RECENT)
        self.averages = {}  # setting -> the usual loss in recent games


def team_losses(team, statuses, chart, histories, normal):
    """Return {setting: what this team loses this week}."""
    shares, groups, last_chart = defaultdict(list), {}, {}
    for lineup, old_chart in zip(team.lineups, team.charts):
        for player, (group, share) in lineup.items():
            shares[player].append(share)
            groups[player], last_chart[player] = group, old_chart

    def role(player):
        started = last_chart.get(player, {}).get(player, ("", 2))[1] == 1
        return STARTER if started else BACKUP

    # Anyone on this week's roster and chart could step in, even with no games yet.
    for player, (position, _) in chart.items():
        groups.setdefault(player, GROUP_OF_POSITION[position])
    known = {player: group for player, group in groups.items() if player in statuses}
    usual = {
        player: usual_share(shares[player], group, role(player), normal)
        for player, group in known.items()
    }
    performance = {
        player: rate_performance(histories.get(player, ()), group, normal)
        for player, group in known.items()
    }
    healthy = {player: usual[player] for player in known if statuses[player] < 1}

    # Match replacements, with certain absences and big roles first. A player who
    # never played for this team lately can't be missed by it.
    out = [player for player in known if statuses[player] > 0 and shares[player]]
    out.sort(key=lambda player: (-statuses[player], -usual[player], player))
    used, pairs = set(), []
    for player in out:
        group, then = known[player], last_chart[player]
        position = then.get(player, chart.get(player, ("", 2)))[0]
        other = find_replacement(player, group, position, then, chart, healthy, used)
        used.add(other)
        pairs.append((player, other))

    result = {}
    for setting in SETTINGS:
        losses = defaultdict(list)
        for player, other in pairs:
            group = known[player]
            value = value_of(usual[player], performance[player], setting.performance)
            if other is None:  # nobody is listed, so assume an average backup
                backup = normal[group]["shares"][BACKUP]
            else:
                backup = value_of(usual[other], performance[other], setting.performance)
            losses[group].append(statuses[player] * max(0.0, value - backup))
        result[setting] = sum(add_losses(group, setting.clustered) for group in losses.values())
    return result


def run_player_values(games, player_games, statuses, charts):
    """Return a table with one column per setting, for every game from 2016 on.

    Each input is the home team's change minus the away team's, as for the chosen
    model's input. So a sensible model gives it a NEGATIVE weight. `charts` comes
    from `previous_charts`.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")
    played = defaultdict(list)
    for row in player_games.to_dict("records"):
        played[row["game_id"], row["team"]].append(row)

    # Each player's role in each game, from the chart before it.
    is_starter = [
        charts.get((game, team), {}).get(player, ("", 2))[1] == 1
        for game, team, player in zip(
            player_games["game_id"], player_games["team"], player_games["player_id"]
        )
    ]
    with_roles = player_games.assign(role=np.where(is_starter, STARTER, BACKUP))
    has_chart = [bool(charts.get(key)) for key in zip(with_roles["game_id"], with_roles["team"])]
    with_roles.loc[~np.array(has_chart, dtype=bool), "role"] = None

    teams = defaultdict(Team)
    histories = defaultdict(lambda: deque(maxlen=RECENT))
    normal, normal_season = None, None
    rows = {}
    for game in games.itertuples():
        if game.season >= FIRST_PLAYER_SEASON:
            if game.season != normal_season:
                normal = measure_positions(with_roles[with_roles["season"] < game.season])
                normal_season = game.season
            changes = {}
            for side in ["home", "away"]:
                name = getattr(game, f"{side}_team")
                team = teams[name]
                now = team_losses(
                    team, statuses.get((game.season, game.week, name), {}),
                    charts.get((game.game_id, name), {}), histories, normal,
                )  # fmt: skip
                before = team.averages or now
                changes[side] = {s: now[s] - before[s] for s in SETTINGS}
                team.averages = {
                    s: before[s] + TEAM_UPDATE_WEIGHT * changes[side][s] for s in SETTINGS
                }
            rows[game.Index] = {s: changes["home"][s] - changes["away"][s] for s in SETTINGS}

        # Only now look at this game, for use in later ones.
        for name in [game.home_team, game.away_team]:
            lineup = played.get((game.game_id, name), [])
            teams[name].lineups.append({r["player_id"]: (r["group"], r["share"]) for r in lineup})
            teams[name].charts.append(charts.get((game.game_id, name), {}))
            for row in lineup:
                histories[row["player_id"]].append(
                    (row["snaps"], {stat: row[stat] for stat in ALL_STATS})
                )
    return pd.DataFrame.from_dict(rows, orient="index")[SETTINGS]


def load_player_values(games, statuses, last_season):
    """Download everything stage 11 needs through `last_season`, and run it."""
    player_games = load_player_games(range(FIRST_VALUE_SEASON, last_season + 1))
    charts = nfl.load_depth_charts(list(range(FIRST_CHART_SEASON, last_season + 1))).to_pandas()
    return run_player_values(
        games, player_games, statuses, previous_charts(clean_charts(charts), games)
    )


assert set(STATS) == set(POSITION_GROUPS) == set(OFFENSE + DEFENSE)
