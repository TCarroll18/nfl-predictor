"""Save the current team and QB ratings for the dashboard's Ratings page.

These are the same ratings the models use, with the same frozen settings. They
are for display only: nothing is predicted, scored or chosen here.

Run from the project folder: python -m scripts.save_ratings
"""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import LOG, load_schedule, utc_now
from src.elo import EloSettings, run_elo
from src.epa import KINDS, EpaSettings, run_epa_ratings, summarize_epa
from src.inputs import load_plays
from src.live import (
    FIRST_RATING_SEASON,
    first_dropback_starters,
    format_utc,
    load_settings,
    make_placeholders,
    use_play_by_play_starters,
)
from src.qb import (
    FIRST_HISTORY_SEASON,
    QbSettings,
    rating_from_history,
    run_qb_ratings,
    summarize_qb_games,
)

RATINGS = Path("predictions/ratings.json")


def make_next_games(teams, last_game):
    """Pair up every team in a made-up game right after the last real one.

    The rating functions record each team's rating before a game, so this reads
    off the current ratings. The pairings and the 0-0 scores change nothing.
    """
    teams = sorted(teams)
    return pd.DataFrame(
        {
            "game_id": [f"next_{i}" for i in range(len(teams) // 2)],
            "season": last_game["season"],
            "week": last_game["week"] + 1,
            "kickoff": last_game["kickoff"] + pd.Timedelta(days=1),
            "home_team": teams[::2],
            "away_team": teams[1::2],
            "home_score": 0.0,
            "away_score": 0.0,
            "neutral_site": True,
        }
    )


def rate_teams(finished, plays, settings):
    """Return each team's current strength, offense and defense ratings."""
    games = finished[finished["season"] >= FIRST_RATING_SEASON]
    current = games[games["season"] == games["season"].max()]
    teams = set(current["home_team"]) | set(current["away_team"])
    upcoming = make_next_games(teams, games.iloc[-1])
    games = pd.concat([games, upcoming], ignore_index=True)

    epa = settings["epa"]
    summary = summarize_epa(
        plays[plays["season"] >= FIRST_RATING_SEASON], epa["drop_lopsided"]
    )
    rated = run_epa_ratings(
        run_elo(games, EloSettings(**settings["default"]["elo"])),
        pd.concat([summary, make_placeholders(upcoming, KINDS)], ignore_index=True),
        EpaSettings(
            epa["update_weight"], epa["season_reset"], epa["adjust_for_opponent"]
        ),
    ).tail(len(upcoming))
    return {
        game[f"{side}_team"]: {
            "elo": round(float(game[f"{side}_rating"]), 2),
            "offense": round(float(game[f"{side}_off_epa_rating"]), 5),
            "defense": round(float(game[f"{side}_def_epa_rating"]), 5),
        }
        for game in rated.to_dict("records")
        for side in ["home", "away"]
    }


def rate_qbs(finished, plays, starters, settings):
    """Return the rating of each team's expected starter."""
    default = settings["default"]
    qb_settings, starting_value = QbSettings(**default["qb"]), default["qb_starting_value"]
    _, histories = run_qb_ratings(
        finished, summarize_qb_games(plays), starting_value, qb_settings
    )
    qbs = {}
    for team, (qb_id, name) in starters.items():
        history = histories.get(qb_id, (0, 0))
        qbs[team] = {
            "name": name,
            "rating": round(rating_from_history(history, starting_value, qb_settings), 5),
            "recent_dropbacks": round(float(history[1]), 1),
        }
    return qbs


def find_starters(finished, log):
    """Each team's QB: from the latest logged prediction, or else its last game."""
    current = finished[finished["season"] == finished["season"].max()]
    starters = {}
    for table, name in [(current, "qb_name"), (log, "qb")]:
        for game in table.to_dict("records"):
            for side in ["home", "away"]:
                starters[game[f"{side}_team"]] = (game[f"{side}_qb_id"], game[f"{side}_{name}"])
    return starters


def main():
    print("Downloading fresh data (about a minute)...")
    update_config(cache_mode="off")
    settings = load_settings()
    games, _ = load_schedule()
    finished = games.dropna(subset=["home_score", "away_score"])
    season = int(finished["season"].max())
    plays = load_plays(range(FIRST_HISTORY_SEASON, season + 1))
    without_plays = ~finished["game_id"].isin(plays["game_id"])
    if without_plays.any():
        print(f"Left out, no plays yet: {', '.join(finished[without_plays]['game_id'])}")
        finished = finished[~without_plays]

    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])
    names = dict(zip(players["gsis_id"], players["display_name"]))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    finished = use_play_by_play_starters(
        finished.reset_index(drop=True), first_dropback_starters(plays, qb_ids), names
    )

    last = finished.iloc[-1]
    log = pd.read_csv(LOG)
    log = log[log["season"] == season]
    report = {
        "saved_at_utc": format_utc(utc_now()),
        "season": season,
        "week": int(last["week"]),
        "last_game_date": str(last["kickoff"].date()),
        "teams": rate_teams(finished, plays, settings),
        "qbs": rate_qbs(finished, plays, find_starters(finished, log), settings),
    }
    RATINGS.write_text(json.dumps(report, indent=1) + "\n")
    print(f"Saved ratings through week {report['week']} to {RATINGS}.")


if __name__ == "__main__":
    main()
