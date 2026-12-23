"""Margin, total and score predictions for games that haven't been played yet.

They go in their own log. The win predictions are made and pushed first, and
nothing here can change them. No model is fitted and nothing is scored.
"""

import json
from pathlib import Path

import pandas as pd

from src.epa import KINDS, EpaSettings, run_epa_ratings, summarize_epa
from src.live import FIRST_RATING_SEASON, LiveDataError, format_utc, make_placeholders
from src.scores import (
    add_total_inputs,
    make_score,
    predict_margin,
    predict_total,
    previous_games_average,
    summarize_scoring,
)

SCORE_LOG = Path("predictions/score_log.csv")
FIRST_AVERAGE_SEASON = 2014  # only for the average of the previous 267 games


def load_frozen(folder=Path("outputs")):
    frozen = json.loads((folder / "stage8_settings.json").read_text())
    frozen["epa"] = json.loads((folder / "epa_settings.json").read_text())
    return frozen


def predict_live_totals(finished, upcoming, stadiums, plays, frozen):
    """Return {game: predicted total} for the upcoming games.

    `stadiums` maps every game to its stadium. As in src/live.py, the upcoming
    games go last with a made-up 0-0 result, which only affects unused ratings.
    """
    settings = frozen["total"]
    finished = finished[finished["season"] >= FIRST_AVERAGE_SEASON]
    summary = summarize_epa(
        plays[plays["season"] >= FIRST_AVERAGE_SEASON], frozen["epa"]["drop_lopsided"]
    )
    finished = finished.assign(
        total=finished["home_score"] + finished["away_score"],
        plays=finished["game_id"].map(summary.groupby("game_id")["off_plays"].sum()),
    ).reset_index(drop=True)
    finished = finished.assign(
        recent_total=previous_games_average(finished, "total", settings["recent_games"]),
        recent_plays=previous_games_average(finished, "plays", settings["recent_games"]),
    )

    # Unplayed games must not count in the averages, so use finished ones only.
    days = finished["kickoff"].dt.normalize()
    recent = {
        name: [
            finished[days < kickoff.normalize()][column]
            .tail(settings["recent_games"])
            .mean()
            for kickoff in upcoming["kickoff"]
        ]
        for name, column in [("recent_total", "total"), ("recent_plays", "plays")]
    }
    upcoming = upcoming.assign(home_score=0.0, away_score=0.0, **recent)

    finished = finished[finished["season"] >= FIRST_RATING_SEASON]
    games = pd.concat([finished, upcoming], ignore_index=True)
    games["stadium_id"] = games["game_id"].map(stadiums)
    if games["stadium_id"].isna().any():
        raise LiveDataError("Some games have no stadium.")

    epa = frozen["epa"]
    games = run_epa_ratings(
        games,
        pd.concat([summary, make_placeholders(upcoming, KINDS)], ignore_index=True),
        EpaSettings(epa["update_weight"], epa["season_reset"], epa["adjust_for_opponent"]),
    )
    scoring = pd.concat(
        [summarize_scoring(finished, summary), make_placeholders(upcoming, ["points", "plays"])],
        ignore_index=True,
    )
    games = add_total_inputs(games, scoring, settings["update_weight"]).tail(len(upcoming))
    totals = predict_total(games, settings)
    if totals.isna().any():
        raise LiveDataError("A total couldn't be calculated.")
    return dict(zip(games["game_id"], totals))


def make_score_rows(win_rows, totals, total_lines, frozen, code_commit, now):
    """Return one row per game, leaving out any that have kicked off.

    The margin and pick come from the win chance exactly as it was logged.
    """
    rows = []
    for game in win_rows.to_dict("records"):
        if pd.Timestamp(game["kickoff_utc"]) <= now:
            continue
        chance, total = game["chosen_home_prob"], totals[game["game_id"]]
        margin = predict_margin(chance, frozen["margin"]["points_per_log_odds"])
        away, home = make_score(chance >= 0.5, margin, total)
        rows.append(
            {
                "logged_at_utc": format_utc(now),
                "win_logged_at_utc": game["logged_at_utc"],
                "kickoff_utc": game["kickoff_utc"],
                "game_id": game["game_id"],
                "season": game["season"],
                "week": game["week"],
                "away_team": game["away_team"],
                "home_team": game["home_team"],
                "version": frozen["version"],
                "chosen_home_prob": chance,
                "home_margin": round(float(margin), 4),
                "total": round(float(total), 4),
                "total_used": frozen["total"]["shown"],
                "away_points": away,
                "home_points": home,
                "margin_range": round(frozen["margin"]["likely_range"], 4),
                "total_range": round(frozen["total"]["likely_range"], 4),
                # The betting lines are only a benchmark, never an input.
                "market_spread_line": game["spread_line"],
                "market_total_line": total_lines.get(game["game_id"]),
                "code_commit": code_commit,
            }
        )
    return pd.DataFrame(rows)


def scores_that_count(log):
    """Return {game: its last score row logged before kickoff}."""
    logged = pd.to_datetime(log["logged_at_utc"], utc=True)
    before = log[logged < pd.to_datetime(log["kickoff_utc"], utc=True)]
    last = before.groupby("game_id", sort=False).tail(1)
    return {row["game_id"]: row for row in last.to_dict("records")}
