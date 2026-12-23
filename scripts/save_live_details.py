"""Save the reasons and missing players behind the latest logged predictions.

The log only holds each prediction. This works out the model's inputs again, with
the logged QBs, and keeps a game's reasons only if they give exactly the logged
number. It never changes the log, and it scores nothing.

Run right after predict_live: python -m scripts.save_live_details
"""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
from nflreadpy.config import update_config

from scripts.predict_live import LOG, load_schedule
from src.inputs import load_plays
from src.live import (
    first_dropback_starters,
    keep_finished_games,
    load_settings,
    predict,
    standard_team_codes,
    use_play_by_play_starters,
)
from src.players import (
    FIRST_PLAYER_SEASON,
    REGULAR_SHARE,
    REPORT_WEIGHTS,
    combine_statuses,
    load_snaps,
)
from src.qb import FIRST_HISTORY_SEASON

DETAILS = Path("predictions/live_details.json")
TOLERANCE = 2e-6  # the log rounds to six decimals


def home_field_share(elo_settings, neutral_site):
    """The part of the Elo log odds that is only home advantage."""
    points = 0 if neutral_site else elo_settings["home_advantage"]
    return points / 400 * 2.302585092994046  # Elo's scale: 400 points = 10 to 1


def explain_inputs(game, settings):
    """How far each input moves the home team's log odds in the chosen model."""
    parts = {
        name: game[name] / values["typical_change"] * values["weight"]
        for name, values in settings["chosen"]["inputs"].items()
    }
    elo = settings["chosen"]["inputs"]["elo_log_odds"]
    home = home_field_share(settings["default"]["elo"], game["neutral_site"])
    parts["home_field"] = home / elo["typical_change"] * elo["weight"]
    parts["elo_log_odds"] -= parts["home_field"]
    return {name: round(float(value), 6) for name, value in parts.items()}


def list_missing(team, finished, snaps, statuses, reports, people, window):
    """Return the regulars who are out or doubtful, biggest role first.

    A regular averaged at least half the snaps in the recent games he played,
    which is the same rule the model uses.
    """
    played = finished[(finished["home_team"] == team) | (finished["away_team"] == team)]
    recent = played.tail(window)
    mine = snaps[(snaps["team"] == team) & snaps["game_id"].isin(recent["game_id"])]
    players = []
    for player, rows in mine.groupby("player_id"):
        usual = rows["share"].mean()
        if statuses.get(player, 0) == 0 or usual < REGULAR_SHARE:
            continue
        last = recent[recent["game_id"].isin(rows["game_id"])].iloc[-1]
        report = reports.get(player)
        name, position = people.get(player, (player, ""))
        players.append(
            {
                "name": name,
                "position": position,
                "status": report if report in REPORT_WEIGHTS else "On a reserve list",
                "usual_share": round(float(usual), 3),
                "last_season": int(last["season"]),
                "last_week": int(last["week"]),
            }
        )
    return sorted(players, key=lambda player: -player["usual_share"])


def main():
    log = pd.read_csv(LOG)
    log = log[log["logged_at_utc"] == log["logged_at_utc"].max()].set_index("game_id")
    logged_at = pd.Timestamp(log["logged_at_utc"].iloc[0])
    season, week = int(log["season"].iloc[0]), int(log["week"].iloc[0])

    print("Downloading fresh data (about a minute)...")
    update_config(cache_mode="off")
    settings = load_settings()
    games, _ = load_schedule()
    plays = load_plays(range(FIRST_HISTORY_SEASON, season + 1))
    snaps = load_snaps(range(2015, season + 1))
    seasons = range(FIRST_PLAYER_SEASON, season + 1)
    rosters = [nfl.load_rosters_weekly([year]).to_pandas() for year in seasons]
    injuries = standard_team_codes(nfl.load_injuries(list(seasons)).to_pandas())
    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])

    names = dict(zip(players["gsis_id"], players["display_name"]))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    roster = rosters[-1].dropna(subset=["gsis_id"])
    qb_ids |= set(roster[roster["position"] == "QB"]["gsis_id"])
    people = {
        row.gsis_id: (row.full_name, row.position) for row in roster.itertuples()
    }

    # Use only what had been played when the predictions were logged.
    upcoming = games[games["game_id"].isin(log.index)].copy()
    started = games[games["kickoff_utc"] <= logged_at]
    finished = keep_finished_games(started, upcoming, plays, snaps)
    finished = use_play_by_play_starters(
        finished, first_dropback_starters(plays, qb_ids), names
    )
    for side in ["home", "away"]:
        upcoming[f"{side}_qb_id"] = upcoming["game_id"].map(log[f"{side}_qb_id"])
        upcoming[f"{side}_qb_name"] = upcoming["game_id"].map(log[f"{side}_qb"])
    statuses = combine_statuses(
        pd.concat(rosters), injuries, pd.concat([finished, upcoming])
    )
    predicted = predict(finished, upcoming, plays, snaps, statuses, settings)

    this_week = injuries[(injuries["season"] == season) & (injuries["week"] == week)]
    reports = dict(zip(this_week["gsis_id"], this_week["report_status"]))
    details = json.loads(DETAILS.read_text()) if DETAILS.exists() else {}
    changed = []
    for game in predicted.to_dict("records"):
        logged = log.loc[game["game_id"]]
        if abs(game["chosen_home_prob"] - logged["chosen_home_prob"]) > TOLERANCE:
            changed.append(game["game_id"])
            continue
        details[game["game_id"]] = {
            "logged_at_utc": logged["logged_at_utc"],
            "log_odds_parts": explain_inputs(game, settings),
            "missing": {
                team: list_missing(
                    team, finished, snaps, statuses[season, week, team], reports,
                    people, settings["challenger"]["window"],
                )  # fmt: skip
                for team in [game["away_team"], game["home_team"]]
            },
        }
    DETAILS.write_text(json.dumps(details, indent=1) + "\n")
    print(f"Matched {len(predicted) - len(changed)} of {len(predicted)} predictions.")
    if changed:
        print(f"The data has changed since these were logged: {', '.join(changed)}")


if __name__ == "__main__":
    main()
