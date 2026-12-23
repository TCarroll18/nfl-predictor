"""Tracked signals for games that haven't been played yet.

A row is added when a signal turns on, turns off, or its side or line changes. The
last row before kickoff counts. Nothing already logged is ever edited.
"""

from pathlib import Path

import pandas as pd

from src.live import LiveDataError, format_utc, make_placeholders
from src.matchups import MATCHUPS
from src.signals import NEW_QB, UNDER, WIND, add_measures, find_signals

SIGNAL_LOG = Path("predictions/signal_log.csv")
FINAL_LINES = Path("predictions/signal_final_lines.csv")


def pick_games(log, upcoming, now):
    """Return the upcoming games with a logged pick, using that pick's QBs."""
    last = log[pd.to_datetime(log["kickoff_utc"], utc=True) > now].groupby("game_id").tail(1)
    last = last.set_index("game_id")
    games = upcoming[upcoming["game_id"].isin(last.index)].copy()
    for side in ["home", "away"]:
        games[f"{side}_qb_id"] = games["game_id"].map(last[f"{side}_qb_id"])
    return games


def keep_measured_games(started, upcoming, plays):
    """Return the finished games, after checking none we need is missing."""
    is_done = started["home_score"].notna() & started["game_id"].isin(plays["game_id"])
    season = upcoming["season"].iloc[0]
    teams = set(upcoming["home_team"]) | set(upcoming["away_team"])
    is_needed = (started["season"] == season) & (
        started["home_team"].isin(teams) | started["away_team"].isin(teams)
    )
    missing = list(started[is_needed & ~is_done]["game_id"])
    if missing:
        raise LiveDataError(f"Earlier games are missing data: {', '.join(missing)}")
    return started[is_done]


def find_live_signals(finished, upcoming, plays, winds, cutoffs):
    """Return the signals for the upcoming games."""
    games = pd.concat([finished, upcoming], ignore_index=True)
    measured = add_measures(games, plays, winds, make_placeholders(upcoming, MATCHUPS))
    return find_signals(measured.tail(len(upcoming)), cutoffs)


def latest_winds(forecasts):
    """Return {game: knots} from the last forecast saved for each game."""
    last = forecasts.groupby("game_id").tail(1)
    return dict(zip(last["game_id"], last["wind_knots"]))


def state(row):
    """What must change for a new row to be worth logging."""
    line = None if pd.isna(row["line"]) else float(row["line"])
    return bool(row["is_on"]), row["side"], line


def make_signal_rows(signals, upcoming, log, settings, code_commit, now):
    """Return a row for each signal that is new, changed or no longer on."""
    games = {game["game_id"]: game for game in upcoming.to_dict("records")}
    found = {(s.game_id, s.signal): (True, s.side, s.value) for s in signals.itertuples()}
    before = {}
    if log is not None:
        last = log.groupby(["game_id", "signal"]).tail(1).to_dict("records")
        before = {(row["game_id"], row["signal"]): row for row in last}
        for key, row in before.items():
            if row["is_on"] and key not in found and key[0] in games:
                found[key] = (False, row["side"], None)

    rows = []
    for (game_id, signal), (is_on, side, value) in found.items():
        game = games[game_id]
        row = {
            "logged_at_utc": format_utc(now),
            "kickoff_utc": format_utc(game["kickoff_utc"]),
            "game_id": game_id,
            "season": game["season"],
            "week": game["week"],
            "signal": signal,
            "is_on": is_on,
            "side": side,
            "line_type": "total" if signal in (WIND, NEW_QB) else "home_spread",
            "line": game["total_line"] if side == UNDER else game["spread_line"],
            "value": None if value is None else round(float(value), 5),
            "label": settings["labels"][signal],
            "version": settings["version"],
            "code_commit": code_commit,
        }
        key = (game_id, signal)
        if key not in before or state(before[key]) != state(row):
            rows.append(row)
    return pd.DataFrame(rows)


def make_final_lines(log, saved, games, now):
    """Return the final lines of finished games that ever had a signal."""
    done = games[games["home_score"].notna() & games["game_id"].isin(log["game_id"])]
    if saved is not None:
        done = done[~done["game_id"].isin(saved["game_id"])]
    done = done.dropna(subset=["spread_line", "total_line"])
    return pd.DataFrame(
        {
            "saved_at_utc": format_utc(now),
            "game_id": done["game_id"],
            "final_home_spread": done["spread_line"],
            "final_total": done["total_line"],
        }
    )
