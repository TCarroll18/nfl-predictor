"""Player projections for games that haven't been played yet.

They go in their own add-only log. A row is added when a projection changes, or when a
player drops out. The last row before kickoff counts. Nothing is scored.
"""

from pathlib import Path

import pandas as pd

from src.adjustments import Adjustments, multiply
from src.live import LiveDataError, format_utc
from src.prop_models import MARKETS, expanded_group, main_group, project
from src.prop_totals import add_teams, add_up_yards, predict_points
from src.props import RATES, VOLUMES, build_rows, rate_teams, summarize_teams
from src.scores import RECENT_GAMES

PROPS_LOG = Path("predictions/props_log.csv")
TOTAL_LOG = Path("predictions/props_total_log.csv")
OLD_LOG = Path("predictions/props_old_log.csv")  # the version each stat used before, for comparison
MAIN, EXPANDED = "main", "expanded role"
ACTIVE, REMOVED = "active", "removed"
CLEAR_EXTRA = 0.05  # worth a mention: 5% of the team's work, from missing teammates


def add_placeholders(teams, upcoming):
    """Give unplayed games made-up zeros. They only affect ratings nobody uses."""
    kinds = VOLUMES + list(RATES)
    blank = [
        {"game_id": game.game_id, "team": team} | {f"off_{kind}": 0.0 for kind in kinds}
        for game in upcoming.itertuples()
        for team in [game.home_team, game.away_team]
    ]
    return pd.concat([teams, pd.DataFrame(blank)], ignore_index=True)


def build_live_tables(finished, upcoming, player_games, statuses, charts, qbs, lines, wind, weights):
    """Return {share weight: a row for each available player in the upcoming games}.

    Finished games come first, so the code is the same as for past seasons.
    """
    games = pd.concat([finished, upcoming], ignore_index=True)
    player_games = player_games[player_games["game_id"].isin(finished["game_id"])]
    ratings = rate_teams(games, add_placeholders(summarize_teams(player_games), upcoming))
    tables = {}
    for weight in weights:
        rows = build_rows(
            games, player_games, statuses, charts, qbs, ratings, lines, wind, weight,
            first_season=int(upcoming["season"].iloc[0]),
        )  # fmt: skip
        if rows.empty:
            raise LiveDataError("No players were found for these games.")
        tables[weight] = rows[rows["game_id"].isin(upcoming["game_id"])].reset_index(drop=True)
    return tables


def usual_rates(player_games, games, season):
    """The league's average efficiency per team and game, since last season.

    Opponents' ratings are averages of games too, so this is a fair comparison.
    """
    recent = set(games[games["season"] >= season - 1]["game_id"])
    teams = summarize_teams(player_games[player_games["game_id"].isin(recent)])
    return {rate: float(teams[f"off_{rate}"].mean()) for rate in RATES}


def project_players(tables, models, usual, adjustments=Adjustments()):
    """Return a projection for each player in the main or expanded group."""
    found = []
    for market in MARKETS:
        if market.name not in models:
            continue  # it failed, so it isn't shown
        model = models[market.name]
        rows = tables[model["share_weight"]]
        is_main, is_expanded = main_group(rows, market), expanded_group(rows, market)
        rows = rows.assign(group=is_main.map({True: MAIN, False: EXPANDED}))
        rows = rows[is_main | is_expanded]
        if rows.empty:
            continue
        rows = rows.join(project(rows, market, model))
        rows["projection"] *= multiply(adjustments.find(rows, market.name, rows["group"] == MAIN))
        found.append(
            pd.DataFrame(
                {
                    "game_id": rows["game_id"],
                    "team": rows["team"],
                    "opponent": rows["opponent"],
                    "player_id": rows["player_id"],
                    "position": rows["position"],
                    "market": market.name,
                    "group": rows["group"],
                    "status": ACTIVE,
                    "projection": rows["projection"].round(1),
                    "volume": rows["volume"].round(1),
                    "efficiency": rows["rate"].round(3),
                    "last8_average": rows[f"last8_{market.name}"].round(1),
                    "last8_median": rows[f"last8_median_{market.name}"].round(1),
                    # How much more the opponent allows on each carry, target or pass.
                    "opponent_gap": (
                        rows[f"opponent_{market.rate}"] / usual[market.rate] - 1
                    ).round(3),
                    "teammates_out": (rows[f"extra_{market.volume}"] >= CLEAR_EXTRA)
                    & (market.name != "passing_yards"),
                    "questionable": rows["questionable"] > 0,
                    "wind_knots": rows["wind"],
                }
            )
        )
    return pd.concat(found, ignore_index=True)


def project_totals(tables, models, points_model, finished, upcoming):
    """Return {game: the player-based total}. Our spread and total aren't used."""
    points = predict_points(add_up_yards(tables, models), points_model)
    totals = finished["home_score"] + finished["away_score"]
    days = finished["kickoff"].dt.normalize()
    recent = {
        game.game_id: totals[days < game.kickoff.normalize()].tail(RECENT_GAMES).mean()
        for game in upcoming.itertuples()
    }
    return add_teams(points, recent)


def replaced_on(log, version):
    """When a version was first logged, Eastern time, or None."""
    if log is None or "version" not in log or not (log["version"] == version).any():
        return None
    first = pd.to_datetime(log["logged_at_utc"], utc=True)[log["version"] == version].min()
    return first.tz_convert("America/New_York")


# --- Logs -------------------------------------------------------------------


def last_rows(log, keys):
    """The last row for each key that was logged before kickoff."""
    logged = pd.to_datetime(log["logged_at_utc"], utc=True)
    before = log[logged < pd.to_datetime(log["kickoff_utc"], utc=True)]
    return before.groupby(keys, sort=False).tail(1)


def add_run_details(rows, upcoming, version, code_commit, now):
    games = upcoming.set_index("game_id")
    first = pd.DataFrame(
        {
            "logged_at_utc": format_utc(now),
            "kickoff_utc": rows["game_id"].map(games["kickoff_utc"].map(format_utc)),
            "season": rows["game_id"].map(games["season"]),
            "week": rows["game_id"].map(games["week"]),
        },
        index=rows.index,
    )
    return pd.concat([first, rows], axis=1).assign(version=version, code_commit=code_commit)


def make_player_rows(players, names, log, upcoming, version, code_commit, now):
    """Return a row for each new or changed projection, and each player who dropped out.

    `version` maps each market to the version that projects it. A new version counts as a change.
    Adjusted players come with a version of their own.
    """
    players = players.assign(player=players["player_id"].map(names).fillna(players["player_id"]))
    players = players[players["game_id"].isin(upcoming["game_id"])]
    versions = players["market"].map(version)
    if "own_version" in players:
        versions = players["own_version"].fillna(versions)
        players = players.drop(columns="own_version")
    rows = add_run_details(players, upcoming, versions, code_commit, now)
    if log is None:
        return rows
    key = ["game_id", "player_id", "market"]
    last = last_rows(log[log["game_id"].isin(upcoming["game_id"])], key)
    known = {
        tuple(row[k] for k in key): (row["group"], row["status"], row["projection"], row["version"])
        for row in last.to_dict("records")
    }
    new_keys = list(zip(*(rows[k] for k in key)))
    states = zip(rows["group"], rows["status"], rows["projection"], rows["version"])
    changed = rows[[known.get(k) != state for k, state in zip(new_keys, states)]]

    gone = last[last["status"] == ACTIVE]
    if gone.empty:  # nobody is logged yet, as when a new week starts
        return changed
    gone = gone[[k not in set(new_keys) for k in zip(*(gone[k] for k in key))]]
    gone = gone.assign(
        logged_at_utc=format_utc(now), status=REMOVED, version=gone["market"].map(version),
        code_commit=code_commit,
    )
    return pd.concat([changed, gone[rows.columns]], ignore_index=True) if len(gone) else changed


def make_total_rows(totals, scores, log, upcoming, version, code_commit, now):
    """Return a row for each new or changed total, beside the stage 8 one."""
    games = upcoming[upcoming["game_id"].isin(totals)]
    rows = pd.DataFrame(
        {
            "game_id": games["game_id"],
            "away_team": games["away_team"],
            "home_team": games["home_team"],
            "players_total": [round(totals[game], 1) for game in games["game_id"]],
            "stage8_total": [round(scores[game]["total"], 1) for game in games["game_id"]],
        }
    )
    rows = add_run_details(rows, upcoming, version, code_commit, now)
    if log is None:
        return rows
    last = last_rows(log, ["game_id"]).set_index("game_id")["players_total"].to_dict()
    return rows[[last.get(g) != t for g, t in zip(rows["game_id"], rows["players_total"])]]
