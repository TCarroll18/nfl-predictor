"""Work out the reasons and missing players behind logged predictions.

These are only for the dashboard. They never change a prediction or the log.
"""

import json
from pathlib import Path

from src.players import REGULAR_SHARE, REPORT_WEIGHTS

DETAILS = Path("predictions/live_details.json")
LISTED_SHARE = 1 / 3  # the injury report lists anyone who usually plays this much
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


def missing_points(game, settings):
    """How many points each team's missing regulars move its own spread.

    This compares the team with its own recent games, as the model does. So a team
    that is healthier than usual gains points. The spread is a sum of its inputs,
    which makes this exact.
    """
    values = settings["chosen"]["inputs"]["missing_regulars"]
    points = settings["points_per_log_odds"] * values["weight"] / values["typical_change"]
    return {
        game[f"{side}_team"]: round(float(game[f"{side}_missing_change"] * points), 2)
        for side in ["away", "home"]
    }


def find_first_out(name, out_last_game, earlier, logged_at):
    """Return when an update first showed this player out, or None if it isn't known.

    `earlier` lists the team's missing players in the game's last saved update.
    """
    for player in earlier:
        if player["name"] == name and player["status"] != "Questionable":
            return player.get("first_out_at_utc")
    return None if out_last_game else logged_at


def list_missing(
    team, finished, snaps, statuses, reports, people, window,
    last_statuses=None, earlier=(), logged_at=None, by_hand=None,
):  # fmt: skip
    """Return the players who are out or in doubt, biggest role first.

    It lists anyone who averaged a third of the snaps in the recent games he played.
    `counted` is how much the model counts him as missing, from 0 to 1. The model
    only counts regulars, who averaged at least half. `last_statuses` holds the
    statuses for the team's last game. `by_hand` maps players to the (status, reason) someone
    set. They are always listed, even if active.
    """
    played = finished[(finished["home_team"] == team) | (finished["away_team"] == team)]
    recent = played.tail(window)
    mine = snaps[(snaps["team"] == team) & snaps["game_id"].isin(recent["game_id"])]
    players = []
    for player, rows in mine.groupby("player_id"):
        usual = rows["share"].mean()
        out = statuses.get(player, 0)
        set_status = (by_hand or {}).get(player)
        if not set_status and (out == 0 or usual < LISTED_SHARE):
            continue
        last = recent[recent["game_id"].isin(rows["game_id"])].iloc[-1]
        report = reports.get(player)
        name, position = people.get(player, (player, ""))
        first_out = None
        if out == 1:
            out_last_game = (last_statuses or {}).get(player, 0) == 1
            first_out = find_first_out(name, out_last_game, earlier, logged_at)
        players.append(
            {
                "name": name,
                "position": position,
                "status": set_status[0] if set_status
                else report if report in REPORT_WEIGHTS else "On a reserve list",
                "usual_share": round(float(usual), 3),
                "counted": out if usual >= REGULAR_SHARE else 0.0,
                "first_out_at_utc": first_out,
                "last_season": int(last["season"]),
                "last_week": int(last["week"]),
            }
            | ({"set_by_hand": set_status[1]} if set_status else {})
        )
    return sorted(players, key=lambda player: -player["usual_share"])


def statuses_last_game(team, finished, statuses):
    """Who was out for the team's last game."""
    played = finished[(finished["home_team"] == team) | (finished["away_team"] == team)]
    if played.empty:
        return {}
    last = played.iloc[-1]
    return statuses.get((last["season"], last["week"], team), {})


def build_details(
    predicted, logged, finished, snaps, statuses, injuries, roster, settings,
    updated=None, by_hand=None, earlier=None,
):  # fmt: skip
    """Return {game: its reasons and missing players}, and the games left out.

    `predicted` has the model's inputs, and `logged` the rows from the log. A game
    is left out if its inputs don't give exactly the number that was logged.
    `updated` says when nflverse last updated the injury and roster files, `by_hand` maps
    teams to the statuses set by hand, and `earlier` is what this returned for the last update.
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
        before = (earlier or {}).get(row["game_id"], {}).get("missing", {})
        details[row["game_id"]] = {
            "logged_at_utc": row["logged_at_utc"],
            "log_odds_parts": explain_inputs(game, settings),
            "missing": {
                team: list_missing(
                    team, finished, snaps, statuses[season, week, team], reports,
                    people, settings["challenger"]["window"],
                    last_statuses=statuses_last_game(team, finished, statuses),
                    earlier=before.get(team, []), logged_at=row["logged_at_utc"],
                    by_hand=(by_hand or {}).get(team),
                )  # fmt: skip
                for team in [game["away_team"], game["home_team"]]
            },
            "missing_points": missing_points(game, settings),
            **(updated or {}),
        }
    return details, left_out


def read_details(path=DETAILS):
    return json.loads(path.read_text()) if path.exists() else {}


def save_details(new, path=DETAILS):
    """Add these games to the file, replacing only their earlier reasons."""
    text = json.dumps(read_details(path) | new, indent=1) + "\n"  # before touching the file
    path.write_text(text)
