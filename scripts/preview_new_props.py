"""Show the stage 19 projections for this week. NOT LIVE, NOT GRADED.

It uses the same downloads and rows as the live projections, but writes only a preview file, and
never the site's logs. Run from the project folder: python -m scripts.preview_new_props
"""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd

from scripts import predict_props as live
from scripts.freeze_new_props import FROZEN
from scripts.predict_live import AUTO_MARGIN, LOG, load_schedule, utc_now
from src.live import format_utc, split_games
from src.live_props import build_live_tables
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_signals import latest_winds, pick_games
from src.picks import picks_for_week
from src.prop_new import RUN_COLUMNS, list_starts, project_upcoming, split_runs
from src.prop_volume import find_snap_shares
from src.props import (
    FIRST_HISTORY_SEASON,
    clean_player_games,
    load_starting_qbs,
    pick_dated_charts,
)

PREVIEW = Path("outputs/stage19_preview.csv")


def main():
    frozen, now = json.loads(FROZEN.read_text()), utc_now()
    log, scores = pd.read_csv(LOG), scores_that_count(pd.read_csv(SCORE_LOG))
    games, _ = load_schedule()
    games = games[games["season"] >= FIRST_HISTORY_SEASON]
    started, week_games = split_games(games, now)
    upcoming = pick_games(log, week_games, now + AUTO_MARGIN).reset_index(drop=True)
    season, week = int(upcoming["season"].iloc[0]), int(upcoming["week"].iloc[0])

    stats, snaps, players = live.load_players_and_stats(season)
    finished = started[started["game_id"].isin(stats["game_id"])].reset_index(drop=True)
    qbs = {
        (game["game_id"], game[f"{side}_team"]): game[f"{side}_qb_id"]
        for game in upcoming.to_dict("records") for side in ["home", "away"]
    }  # fmt: skip
    this_season = pd.concat([finished[finished["season"] == season], upcoming])
    forecasts = live.read(live.FORECAST_LOG)
    tables = build_live_tables(
        finished, upcoming, clean_player_games(stats, snaps, players),
        statuses=live.load_statuses(season, week, upcoming, now),
        charts=pick_dated_charts(nfl.load_depth_charts([season]).to_pandas(), this_season),
        qbs=qbs,
        lines={game: (row["home_margin"], row["total"]) for game, row in scores.items()},
        wind={} if forecasts is None else latest_winds(forecasts),
        weights=sorted({model["share_weight"] for model in frozen["models"].values()}),
    )  # fmt: skip
    seasons = range(FIRST_HISTORY_SEASON, season + 1)
    runs = split_runs(pd.concat([nfl.load_pbp([s]).select(RUN_COLUMNS).to_pandas() for s in seasons]))
    all_games = pd.concat([finished, upcoming], ignore_index=True)
    starts = list_starts(finished, load_starting_qbs(seasons), runs)
    teams = json.loads(Path("outputs/teams.json").read_text())
    picks = picks_for_week(log, season, week, teams, {}, {}, now)
    unconfirmed = {(p.game_id, side.code) for p in picks for side in [p.away, p.home] if side.qb_uncertain}
    found = project_upcoming(
        tables, frozen["models"], all_games, upcoming, find_snap_shares(snaps, players), starts, unconfirmed
    )
    names = dict(zip(players["gsis_id"], players["display_name"]))
    kickoffs = upcoming.set_index("game_id")["kickoff_utc"].map(format_utc)
    found.insert(0, "label", "NOT LIVE, NOT GRADED")
    found.insert(1, "made_at_utc", format_utc(utc_now()))
    found.insert(2, "kickoff_utc", found["game_id"].map(kickoffs))
    found.insert(3, "player", found["player_id"].map(names))
    found["version"] = frozen["version"]
    found.to_csv(PREVIEW, index=False)
    print(found.groupby("market").size().to_string(), "\nNo QB projection:", sorted(unconfirmed))
    print(found[found["game_id"] == "2026_16_CIN_IND"].drop(columns=["label", "player_id"]).to_string())


if __name__ == "__main__":
    main()
