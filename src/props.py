"""Describe every player before each game, for the stage 10 projections.

Games are gone through in order. Each player's row is written BEFORE looking at what
he did, so it can only use earlier games. Upcoming games work the same way.
"""

from collections import defaultdict, deque

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src.data import MOVED_TEAMS
from src.epa import EpaSettings, run_epa_ratings

FIRST_HISTORY_SEASON = 2012  # earlier seasons only settle the averages
FIRST_SNAP_SEASON = 2013
FIRST_ROW_SEASON = 2017  # the first with our own spread and total
RECENT = 8  # the bar to beat uses a player's last 8 games
TEAM_RECENT = 4  # a teammate counts as missed if he played in the last 4 games

STATS = ["carries", "rushing_yards", "targets", "receptions", "receiving_yards",
         "attempts", "passing_yards"]  # fmt: skip
VOLUMES = ["carries", "targets", "attempts"]
# Which positions share each kind of volume.
SHARED_BY = {"carries": ["RB"], "targets": ["RB", "WR", "TE"], "attempts": ["QB"]}
POSITIONS = ["QB", "RB", "WR", "TE"]
# Whose usual work decides who a team's main player is, for each kind of volume.
MAIN_AMONG = {"carries": ["RB"], "targets": ["WR", "TE"]}
# Stage 24: a missing teammate is a star from this much work a game over his last 8.
STARS = {"carries": 15, "targets": 8}

# Efficiency: what is gained, and the volume it is gained on.
RATES = {
    "yards_per_carry": ("rushing_yards", "carries"),
    "yards_per_target": ("receiving_yards", "targets"),
    "catch_rate": ("receptions", "targets"),
    "yards_per_attempt": ("passing_yards", "attempts"),
}

# The team ratings use the same method as the EPA ratings.
TEAM_VOLUME = EpaSettings(update_weight=0.10, season_reset=0.33, adjust_for_opponent=False)
TEAM_RATE = EpaSettings(update_weight=0.06, season_reset=0.33, adjust_for_opponent=False)
RATE_FADE = 0.05  # how much older games fade in a player's own efficiency


# --- Downloading ------------------------------------------------------------


def load_player_games(seasons):
    """Return one row for each QB, RB, WR and TE in each game he played."""
    stats = nfl.load_player_stats(list(seasons)).to_pandas()
    snap_seasons = [season for season in seasons if season >= FIRST_SNAP_SEASON]
    snaps = nfl.load_snap_counts(snap_seasons).to_pandas()
    players = nfl.load_players().to_pandas()
    return clean_player_games(stats, snaps, players)


def clean_player_games(stats, snaps, players):
    """Combine stats and snaps. Someone who played but did nothing gets zeros."""
    stats = stats[stats["position"].isin(POSITIONS)]
    stats = stats[["game_id", "team", "player_id", "position"] + STATS]
    stats = stats[(stats[VOLUMES] > 0).any(axis=1)]

    ids = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id")
    snaps = snaps[(snaps["offense_snaps"] > 0) & snaps["position"].isin(POSITIONS)]
    snaps = snaps.assign(
        player_id=snaps["pfr_player_id"].map(ids.set_index("pfr_id")["gsis_id"])
    ).dropna(subset=["player_id"])
    # QBs count as having played only if they threw a pass.
    snaps = snaps[snaps["position"] != "QB"][["game_id", "team", "player_id", "position"]]

    both = pd.concat([stats, snaps.assign(**dict.fromkeys(STATS, 0.0))], ignore_index=True)
    both["team"] = both["team"].replace(MOVED_TEAMS)
    both = both.drop_duplicates(["game_id", "player_id"])  # keeps the row with stats
    return both.reset_index(drop=True)


def find_starting_qbs(plays, qb_ids):
    """Map (game, team) to the first QB to drop back, in every season."""
    dropbacks = plays[
        (plays["pass"] == 1) & (plays["two_point_attempt"] != 1) & plays["passer_id"].isin(qb_ids)
    ]
    starters = dropbacks.groupby(["game_id", "posteam"])["passer_id"].first()
    return {(game, MOVED_TEAMS.get(team, team)): qb for (game, team), qb in starters.items()}


def load_starting_qbs(seasons):
    columns = ["game_id", "posteam", "pass", "two_point_attempt", "passer_id"]
    plays = pd.concat([nfl.load_pbp([s]).select(columns).to_pandas() for s in seasons])
    players = nfl.load_players().to_pandas()
    return find_starting_qbs(plays, set(players[players["position"] == "QB"]["gsis_id"]))


# --- Depth charts -----------------------------------------------------------


def clean_weekly_charts(charts):
    """Through 2024 there is one chart a week: {(season, week, team): chart}.

    A chart maps each player to (position, rank), where rank 1 is a starter.
    """
    charts = charts[charts["position"].isin(POSITIONS) & (charts["formation"] == "Offense")]
    charts = charts.dropna(subset=["week", "gsis_id"])
    result = defaultdict(dict)
    for row in charts.itertuples():
        key = (int(row.season), int(row.week), MOVED_TEAMS.get(row.club_code, row.club_code))
        rank = int(row.depth_team)
        known = result[key].get(row.gsis_id)
        if known is None or rank < known[1]:
            result[key][row.gsis_id] = (row.position, rank)
    return dict(result)


def pick_dated_charts(charts, games):
    """From 2025 there are dated charts: use each team's last one before kickoff.

    They number receivers across all the starting spots, so rank each spot on its own.
    """
    charts = charts[charts["pos_abb"].isin(POSITIONS)].dropna(subset=["gsis_id"])
    charts = charts.assign(
        team=charts["team"].replace(MOVED_TEAMS), time=pd.to_datetime(charts["dt"], utc=True)
    )
    by_team = {team: group for team, group in charts.groupby("team")}
    result = {}
    for game in games.itertuples():
        for team in [game.home_team, game.away_team]:
            before = by_team[team][by_team[team]["time"] < game.kickoff_utc]
            newest = before[before["time"] == before["time"].max()]
            chart = {}
            spots = defaultdict(int)
            for row in newest.sort_values("pos_rank").itertuples():
                spots[row.pos_abb, row.pos_slot] += 1
                chart.setdefault(row.gsis_id, (row.pos_abb, spots[row.pos_abb, row.pos_slot]))
            result[game.season, game.week, team] = chart
    return result


# --- Teams ------------------------------------------------------------------


def summarize_teams(player_games):
    """Return each team's volume and efficiency in each game."""
    teams = player_games.groupby(["game_id", "team"])[STATS].sum().reset_index()
    for rate, (gained, volume) in RATES.items():
        teams[f"off_{rate}"] = teams[gained] / teams[volume].clip(lower=1)
    return teams.rename(columns={volume: f"off_{volume}" for volume in VOLUMES})


def rate_teams(games, teams):
    """Return {(game, team): what it does, and what its opponent allows}."""
    volume = run_epa_ratings(games, teams, TEAM_VOLUME, kinds=VOLUMES)
    rate = run_epa_ratings(games, teams, TEAM_RATE, kinds=list(RATES))
    result = {}
    for table, kinds in [(volume, VOLUMES), (rate, list(RATES))]:
        for team, opponent in [("home", "away"), ("away", "home")]:
            numbers = {
                name: table[column].to_numpy()
                for kind in kinds
                for name, column in [
                    (f"team_{kind}", f"{team}_off_{kind}_rating"),
                    (f"opponent_{kind}", f"{opponent}_def_{kind}_rating"),
                ]
            }
            keys = zip(table["game_id"], table[f"{team}_team"])
            for number, key in enumerate(keys):
                result.setdefault(key, {}).update(
                    {name: values[number] for name, values in numbers.items()}
                )
    return result


# --- Players ----------------------------------------------------------------


class Player:
    """What a player has done so far. Newer games count more."""

    def __init__(self, position):
        self.position = position
        self.games = 0
        self.recent = deque(maxlen=RECENT)
        self.shares = dict.fromkeys(VOLUMES, 0.0)  # faded totals, see `share`
        self.share_games = 0.0
        self.faded = dict.fromkeys(STATS, 0.0)

    def share(self, volume):
        """His usual share of the team's volume, in games he played."""
        return self.shares[volume] / self.share_games if self.share_games else 0.0

    def usual(self, volume):
        """His average over his last 8 games."""
        return sum(game[volume] for game in self.recent) / len(self.recent)

    def add_game(self, stats, team_volumes, share_weight):
        self.games += 1
        self.recent.append(stats)
        self.share_games = (1 - share_weight) * self.share_games + 1
        for volume in VOLUMES:
            share = stats[volume] / team_volumes[volume] if team_volumes[volume] else 0.0
            self.shares[volume] = (1 - share_weight) * self.shares[volume] + share
        for stat in STATS:
            self.faded[stat] = (1 - RATE_FADE) * self.faded[stat] + stats[stat]

    def describe(self):
        """The numbers from his earlier games that go in his row."""
        row = {"games": self.games}
        for stat in STATS:
            values = [game[stat] for game in self.recent]
            row[f"last8_{stat}"] = np.mean(values) if values else np.nan
            row[f"last8_median_{stat}"] = np.median(values) if values else np.nan
            row[f"faded_{stat}"] = self.faded[stat]
        return row


def is_starter(player, chart):
    return player in chart and chart[player][1] == 1


def is_moving_up(player, chart, old_charts, unavailable, usual_share):
    """Whether he takes a starting spot because someone ahead of him is out.

    An injured player may be moved down the chart, or taken off it, as soon as he is
    hurt. So look at the team's earlier charts too for who was ahead of him.
    `usual_share` gives a player's usual work, which decides between equal ranks.
    """
    if player not in chart:
        return False
    position = chart[player][0]
    groups = [
        {other: rank for other, (p, rank) in c.items() if p == position}
        for c in [chart, *old_charts]
    ]
    lost_someone_ahead = any(
        other in unavailable and rank < group[player]
        for group in groups
        if player in group
        for other, rank in group.items()
    )
    if not lost_someone_ahead:
        return False
    spots = max(sum(rank == 1 for rank in group.values()) for group in groups)

    def place(name):
        return groups[0][name], -usual_share(name), name

    healthy_ahead = sum(
        other not in unavailable and place(other) < place(player) for other in groups[0]
    )
    return healthy_ahead < max(1, spots)


def build_rows(
    games, player_games, statuses, charts, qbs, ratings, lines, wind, share_weight,
    first_season=FIRST_ROW_SEASON,
):  # fmt: skip
    """Return one row for each available QB, RB, WR and TE before each game.

    `statuses` maps (season, week, team) to {player: how much he counts as missing}.
    `charts`, `qbs`, `ratings`, `lines` and `wind` are looked up by game or team.
    Only games with played stats update what is known, so unplayed ones are safe.
    """
    if not games["kickoff"].is_monotonic_increasing:
        raise ValueError("Games must be sorted by kickoff time.")
    records = player_games[["player_id", "position"] + STATS].to_dict("records")
    played = defaultdict(list)
    for game_id, team, row in zip(player_games["game_id"], player_games["team"], records):
        played[game_id, team].append(row)

    players = {}
    lineups = defaultdict(lambda: deque(maxlen=TEAM_RECENT))  # team -> who played lately
    old_charts = defaultdict(lambda: deque(maxlen=TEAM_RECENT))
    rows = []

    for game in games.itertuples():
        for side, other in [("home", "away"), ("away", "home")]:
            if game.season < first_season:
                continue
            team, opponent = getattr(game, f"{side}_team"), getattr(game, f"{other}_team")
            key = (game.season, game.week, team)
            status = statuses.get(key, {})
            chart = charts.get(key, {})
            qb = qbs.get((game.game_id, team))
            available = {
                player for player, missing in status.items() if missing < 1 and player in players
            }
            unavailable = {player for player, missing in status.items() if missing >= 1}
            # Each recent teammate's shares after his last game HERE. If he has moved, his
            # new team's games may be going on at the same time as this one.
            lately = {p: shares for lineup in lineups[team] for p, shares in lineup.items()}
            gone = set(lately) - available - {qb}

            shared = {}
            for volume, positions in SHARED_BY.items():
                def add_up(group):
                    return sum(
                        lately[p][volume] for p in group if players[p].position in positions
                    )
                least = STARS.get(volume, np.inf)
                stars = {p for p in gone if lately[p][f"usual_{volume}"] >= least}
                shared[volume] = (add_up(gone), add_up(available & set(lately)), add_up(stars))

            # Whether the back or receiver with the most work a game is out. No fixed cutoff.
            main_out = {}
            for volume, positions in MAIN_AMONG.items():
                def most(group):
                    return max(
                        (lately[p][f"usual_{volume}"] for p in group
                         if players[p].position in positions), default=0.0,
                    )  # fmt: skip
                main_out[f"main_out_{volume}"] = most(gone) > most(available & set(lately))

            home_margin, total = lines.get(game.game_id, (np.nan, np.nan))
            about_game = {
                "game_id": game.game_id,
                "season": game.season,
                "week": game.week,
                "kickoff": game.kickoff,
                "team": team,
                "opponent": opponent,
                "our_margin": home_margin if side == "home" else -home_margin,
                "our_total": total,
                "wind": wind.get(game.game_id, 0.0),  # indoors and abroad count as calm
            } | main_out | ratings[game.game_id, team]

            def usual_share(name):
                if name not in players:
                    return 0.0
                state = players[name]
                return state.share("carries" if state.position == "RB" else "targets")

            for player in available | ({qb} if qb in players else set()):
                state = players[player]
                if (state.position == "QB") != (player == qb):
                    continue  # only the starting QB gets a row
                row = about_game | {
                    "player_id": player,
                    "position": state.position,
                    "questionable": float(0 < status.get(player, 0) < 1),
                    "starter": float(player == qb or is_starter(player, chart)),
                    "moving_up": is_moving_up(
                        player, chart, old_charts[team], unavailable, usual_share
                    ),
                }
                for volume, (missing, present, stars) in shared.items():
                    share = state.share(volume)
                    row[f"share_{volume}"] = share
                    # His part of the missing teammates' work, if split by usual shares.
                    # Someone who hasn't played lately joins those who have.
                    splitting = present + (0.0 if player in lately else share)
                    row[f"extra_{volume}"] = missing * share / splitting if splitting else 0.0
                    if volume in STARS:  # the same, counting only the stars
                        row[f"star_{volume}"] = stars * share / splitting if splitting else 0.0
                rows.append(row | state.describe())

        # Only now look at what happened, for use in later games.
        for team in [game.home_team, game.away_team]:
            old_charts[team].append(charts.get((game.season, game.week, team), {}))
            stats = played.get((game.game_id, team))
            if not stats:
                continue
            volumes = {volume: sum(row[volume] for row in stats) for volume in VOLUMES}
            for row in stats:
                state = players.setdefault(row["player_id"], Player(row["position"]))
                state.position = row["position"]
                state.add_game(row, volumes, share_weight)
            lineups[team].append(
                {
                    row["player_id"]: {v: players[row["player_id"]].share(v) for v in VOLUMES}
                    | {f"usual_{v}": players[row["player_id"]].usual(v) for v in VOLUMES}
                    for row in stats
                }
            )
    return pd.DataFrame(rows)


def add_results(rows, player_games):
    """Add what each player and team then did. Those who didn't play are left out."""
    actual = player_games.set_index(["game_id", "player_id"])[STATS].add_prefix("actual_")
    teams = player_games.groupby(["game_id", "team"])[VOLUMES].sum().add_prefix("team_actual_")
    return rows.join(actual, on=["game_id", "player_id"], how="inner").join(
        teams, on=["game_id", "team"]
    )
