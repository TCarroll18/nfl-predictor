"""Work out the reasons and missing players behind logged predictions.

These are only for the dashboard. They never change a prediction or the log.
"""

import json
from pathlib import Path

from src.players import REGULAR_SHARE, REPORT_WEIGHTS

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


def build_details(predicted, logged, finished, snaps, statuses, injuries, roster, settings):
    """Return {game: its reasons and missing players}, and the games left out.

    `predicted` has the model's inputs, and `logged` the rows from the log. A game
    is left out if its inputs don't give exactly the number that was logged.
    """
    predicted = predicted.set_index("game_id", drop=False)
    people = {
        row.gsis_id: (row.full_name, row.position)
        for row in roster.dropna(subset=["gsis_id"]).itertuples()
    }
    details, left_out = {}, []
    for row in logged.to_dict("records"):
        game = predicted.loc[row["game_id"]]
        if not abs(game["chosen_home_prob"] - row["chosen_home_prob"]) <= TOLERANCE:
            left_out.append(row["game_id"])
            continue
        season, week = game["season"], game["week"]
        this_week = injuries[(injuries["season"] == season) & (injuries["week"] == week)]
        reports = dict(zip(this_week["gsis_id"], this_week["report_status"]))
        details[row["game_id"]] = {
            "logged_at_utc": row["logged_at_utc"],
            "log_odds_parts": explain_inputs(game, settings),
            "missing": {
                team: list_missing(
                    team, finished, snaps, statuses[season, week, team], reports,
                    people, settings["challenger"]["window"],
                )  # fmt: skip
                for team in [game["away_team"], game["home_team"]]
            },
        }
    return details, left_out


def save_details(new, path=DETAILS):
    """Add these games to the file, replacing only their earlier reasons."""
    saved = json.loads(path.read_text()) if path.exists() else {}
    text = json.dumps(saved | new, indent=1) + "\n"  # before touching the file
    path.write_text(text)
