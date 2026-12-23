"""Stage 9: check the four signals against the betting lines.

Run from the project folder, in this order:
    python -m scripts.run_stage9 forecasts   (downloads past wind forecasts, no results)
    python -m scripts.run_stage9 history     (2006-2022: cutoffs and records)
    python -m scripts.run_stage9 final       (2023-2026: runs once, after approval)

The definitions are in outputs/stage9_definitions.md. Nothing changes afterward.
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
import requests

from scripts.predict_live import git
from src.data import clean_games
from src.epa import PLAY_COLUMNS as EPA_COLUMNS
from src.forecasts import download_forecast, find_airport, issue_time, wind_during_game
from src.inputs import fix_starters
from src.live import add_utc_kickoff, format_utc
from src.matchups import PLAY_COLUMNS as MATCHUP_COLUMNS
from src.signals import (
    BREAK_EVEN,
    SIGNALS,
    UNDER,
    VERSION,
    add_measures,
    adjust_for_several,
    find_cutoffs,
    find_signals,
    grade,
    label,
    summarize,
)

FIRST_SEASON, LAST_HISTORY, LAST_SEASON = 2006, 2022, 2026
LAST_DATE = "2026-12-21"
FORECASTS = Path("outputs/stage9_forecasts.csv")
SETTINGS = Path("outputs/stage9_settings.json")
HISTORY = Path("outputs/stage9_history.json")
RESULTS = Path("outputs/stage9_test_results.json")
SIGNAL_COLUMNS = ["special", "epa", "defteam", "passer_id"]


def load_signal_plays(seasons):
    columns = list(dict.fromkeys(MATCHUP_COLUMNS + EPA_COLUMNS + SIGNAL_COLUMNS))
    return pd.concat(
        [nfl.load_pbp([season]).select(columns).to_pandas() for season in seasons],
        ignore_index=True,
    )


def load_lined_games(last_season):
    """Return the finished games through December 21, 2026, with their lines."""
    schedule = nfl.load_schedules(list(range(FIRST_SEASON, last_season + 1))).to_pandas()
    extra = schedule.set_index("game_id")[
        ["spread_line", "total_line", "roof", "stadium", "stadium_id"]
    ]
    games = add_utc_kickoff(clean_games(schedule)).join(extra, on="game_id")
    return games[games["kickoff"] < pd.Timestamp(LAST_DATE) + pd.Timedelta(days=1)]


# --- Past forecasts ---


def get_past_forecast(game):
    """Return one game's forecast row. Retries, because one failure would spoil the file."""
    issued = issue_time(game["kickoff_utc"])
    for attempt in range(3):
        try:
            rows = download_forecast(game["airport"], issued)
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(5)
    wind = wind_during_game(rows, game["kickoff_utc"])
    return {
        "game_id": game["game_id"],
        "airport": game["airport"],
        "issued_utc": format_utc(issued),
        "forecast_for_utc": format_utc(wind[0]) if wind else None,
        "wind_knots": wind[1] if wind else None,
    }


def save_past_forecasts():
    games = load_lined_games(LAST_SEASON)
    games = games.assign(airport=[find_airport(g) for g in games.to_dict("records")])
    outdoor = games.dropna(subset=["airport"]).to_dict("records")
    with ThreadPoolExecutor(5) as pool:
        table = pd.DataFrame(pool.map(get_past_forecast, outdoor))
    table.to_csv(FORECASTS, index=False)
    print(f"Saved {len(table)} forecasts. Missing: {table['wind_knots'].isna().sum()}.")


# --- Records ---


def measure(last_season):
    games = load_lined_games(last_season).reset_index(drop=True)
    plays = load_signal_plays(range(FIRST_SEASON, last_season + 1))
    winds = pd.read_csv(FORECASTS).dropna(subset=["wind_knots"])
    winds = dict(zip(winds["game_id"], winds["wind_knots"]))
    return add_measures(fix_starters(games, plays), plays, winds)


def find_records(measured, cutoffs):
    """Return each signal's record, and the record of every game's under."""
    games = {game["game_id"]: game for game in measured.to_dict("records")}
    signals = find_signals(measured, cutoffs)
    records = {}
    for name in SIGNALS:
        mine = signals[signals["signal"] == name]
        results = [grade(games[s.game_id], s.side) for s in mine.itertuples()]
        records[name] = summarize(results)
    return records, summarize([grade(game, UNDER) for game in games.values()])


def show(records, unders):
    print(f"\n{'Signal':<32}{'Record':<14}{'Rate':<8}{'95% range':<18}p-value")
    for name, title in [*SIGNALS.items(), ("all", "Every game's under")]:
        r = unders if name == "all" else records[name]
        record = f"{r['wins']}-{r['losses']}-{r['pushes']}"
        interval = f"{r['low']:.1%} to {r['high']:.1%}"
        print(f"{title:<32}{record:<14}{r['rate']:<8.1%}{interval:<18}{r['p_value']:.3f}")
    print(f"Break-even is {BREAK_EVEN:.1%}. Records are wins-losses-pushes.")


def run_history():
    """2006-2022 only. Later seasons are never loaded."""
    measured = measure(LAST_HISTORY)
    cutoffs = find_cutoffs(measured)
    records, unders = find_records(measured, cutoffs)
    settings = {
        "version": VERSION,
        "cutoffs_from": f"{FIRST_SEASON}-{LAST_HISTORY}",
        "cutoffs": cutoffs,
        "labels": dict.fromkeys(SIGNALS, "not tested yet"),
    }
    SETTINGS.write_text(json.dumps(settings, indent=1) + "\n")
    report = {"seasons": f"{FIRST_SEASON}-{LAST_HISTORY}", "games": len(measured)}
    report |= {"signals": records, "every_under": unders}
    HISTORY.write_text(json.dumps(report, indent=1) + "\n")
    show(records, unders)


def run_final():
    if RESULTS.exists():
        sys.exit("The test has already run, and it only runs once.")
    if git("status", "--porcelain", "--", "src", "scripts", "outputs"):
        sys.exit("Commit everything first, so the test uses a recorded version.")
    settings, history = json.loads(SETTINGS.read_text()), json.loads(HISTORY.read_text())
    measured = measure(LAST_SEASON)
    test = measured[measured["season"] > LAST_HISTORY]
    records, unders = find_records(test, settings["cutoffs"])
    labels = label(records, history["signals"])
    report = {
        "seasons": f"2023 to {LAST_DATE}",
        "games": len(test),
        "code_commit": git("rev-parse", "HEAD").strip(),
        "signals": records,
        "adjusted_p_values": adjust_for_several({n: records[n]["p_value"] for n in SIGNALS}),
        "labels": labels,
        "every_under": unders,
    }
    RESULTS.write_text(json.dumps(report, indent=1) + "\n")
    SETTINGS.write_text(json.dumps(settings | {"labels": labels}, indent=1) + "\n")
    show(records, unders)
    print(json.dumps({"labels": labels, "adjusted": report["adjusted_p_values"]}, indent=1))


def main():
    steps = {"forecasts": save_past_forecasts, "history": run_history, "final": run_final}
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(f"Choose one step: {', '.join(steps)}")
    steps[sys.argv[1]]()


if __name__ == "__main__":
    main()
