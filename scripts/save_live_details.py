"""Save the reasons behind the latest logged predictions, if predict_live couldn't.

predict_live already does this. This is the backup: it downloads the data again,
and keeps a game's reasons only if they give exactly the logged number. It never
changes the log, and it scores nothing.

Run from the project folder: python -m scripts.save_live_details
"""

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import LOG, load_schedule, source_times, updated_at
from src.details import build_details, read_details, save_details
from src.inputs import load_plays
from src.live import (
    first_dropback_starters,
    keep_finished_games,
    load_settings,
    predict,
    standard_team_codes,
    use_play_by_play_starters,
)
from src.player_overrides import load_set_by_hand, set_statuses
from src.players import FIRST_PLAYER_SEASON, combine_statuses, load_snaps
from src.qb import FIRST_HISTORY_SEASON


def main():
    log = pd.read_csv(LOG)
    log = log[log["logged_at_utc"] == log["logged_at_utc"].max()]
    logged_at = pd.Timestamp(log["logged_at_utc"].iloc[0])
    season = int(log["season"].iloc[0])

    print("Downloading fresh data (about a minute)...")
    update_config(cache_mode="off")
    settings = load_settings()
    games, _ = load_schedule()
    plays = load_plays(range(FIRST_HISTORY_SEASON, season + 1))
    snaps = load_snaps(range(2015, season + 1))
    seasons = range(FIRST_PLAYER_SEASON, season + 1)
    rosters = [nfl.load_rosters_weekly([year]) for year in seasons]
    injuries = nfl.load_injuries(list(seasons))
    sources = source_times(updated_at(injuries), updated_at(rosters[-1]))
    rosters = [roster.to_pandas() for roster in rosters]
    injuries = standard_team_codes(injuries.to_pandas())
    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])

    names = dict(zip(players["gsis_id"], players["display_name"]))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    roster = rosters[-1]
    qb_ids |= set(roster[roster["position"] == "QB"]["gsis_id"].dropna())

    # Use only what had been played when the predictions were logged.
    upcoming = games[games["game_id"].isin(log["game_id"])].copy()
    started = games[games["kickoff_utc"] <= logged_at]
    finished = keep_finished_games(started, upcoming, plays, snaps)
    finished = use_play_by_play_starters(
        finished, first_dropback_starters(plays, qb_ids), names
    )
    by_game = log.set_index("game_id")
    for side in ["home", "away"]:
        upcoming[f"{side}_qb_id"] = upcoming["game_id"].map(by_game[f"{side}_qb_id"])
        upcoming[f"{side}_qb_name"] = upcoming["game_id"].map(by_game[f"{side}_qb"])
    statuses = combine_statuses(
        pd.concat(rosters), injuries, pd.concat([finished, upcoming])
    )
    week = int(log["week"].iloc[0])
    week_roster = standard_team_codes(roster)
    week_roster = week_roster[week_roster["week"] == week]
    by_hand, _ = load_set_by_hand(season, week, upcoming, set(week_roster["team"]), week_roster)
    statuses = set_statuses(statuses, by_hand, season, week)
    predicted = predict(finished, upcoming, plays, snaps, statuses, settings)
    details, left_out = build_details(
        predicted, log, finished, snaps, statuses, injuries, roster, settings,
        sources, by_hand, earlier=read_details(),
    )  # fmt: skip
    save_details(details)
    print(f"Saved the reasons for {len(details)} of {len(log)} predictions.")
    if left_out:
        print(f"The data has changed since these were logged: {', '.join(left_out)}")


if __name__ == "__main__":
    main()
