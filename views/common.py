"""Load the saved files and final scores that the pages share."""

import io
import json
import os
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
import requests
import streamlit as st

from src.breakdown import collect_extras
from src.lines import find_finished
from src.live_props import PROPS_LOG
from src.live_scores import SCORE_LOG, scores_that_count
from src.live_totals import INJURY_LOG, TOTAL_LOG, shown_totals, use_totals
from src.prop_cards import draw_key_matchups, key_matchups
from src.prop_new_live import NEW_CUTOFFS, NEW_DETAILS, NEW_LOG
from src.prop_reasons import CUTOFFS, DETAILS
from src.site_data import DATA, Store
from src.status import describe_update, draw_status, long_time, read_schedule
from src.stars import STAR_LOG
from src.thin_history import HIDDEN_LOG, find_hidden

FOLDER = Path(__file__).parent.parent
PRIVATE = "https://api.github.com/repos/TCarroll18/nfl-props-data/contents/"


@st.cache_resource
def get_store():
    return Store()


def refresh_files():
    """Choose where this page's data comes from: GitHub, or the copy beside the app.

    Set SITE_DATA=local to always use the copy on this computer.
    """
    snapshot, offline = None, False
    if os.environ.get("SITE_DATA") != "local":
        snapshot, offline = get_store().get(pd.Timestamp.now(tz="UTC"))
    st.session_state["snapshot"], st.session_state["offline"] = snapshot, offline


def read_text(name):
    """Return a saved file's text, or None if there isn't one.

    Everything a run changes comes from the same place, never some from each.
    """
    name = Path(name).as_posix()
    snapshot = st.session_state.get("snapshot")
    if snapshot is not None and name.startswith(DATA):
        data = snapshot.files.get(name)
        return None if data is None else data.decode()
    path = FOLDER / name
    return path.read_text() if path.exists() else None


def read_json(name):
    text = read_text(name)
    return {} if text is None else json.loads(text)


def read_csv(name):
    """Return a saved table, or None if there isn't one."""
    text = read_text(name)
    return None if text is None else pd.read_csv(io.StringIO(text))


def load_log():
    return read_csv("predictions/live_log.csv")


def load_score_log():
    return read_csv(SCORE_LOG)


def load_forecasts():
    """The margin, total and score that count for each game."""
    return use_totals(scores_that_count(load_score_log()), load_total_log())


def load_or_none(path):
    """A log, or None if there isn't one yet or the file is damaged."""
    try:
        return read_csv(path)
    except ValueError:
        return None


def load_total_log():
    """The totals we showed that are newer than stage 8, or None if there are none yet."""
    return shown_totals(load_or_none(TOTAL_LOG), load_injury_log())


def load_injury_log():
    return load_or_none(INJURY_LOG)


@st.cache_data(ttl="10m", show_spinner="Checking for final scores...")
def load_finished(season):
    """Return the final score and lines of each of the season's finished games."""
    nfl.clear_cache()  # nflreadpy keeps its own copy, which would go out of date
    return find_finished(nfl.load_schedules([season]).to_pandas())


def load_finished_or_warn(season):
    try:
        return load_finished(season)
    except Exception:  # no internet, or the data site is down
        st.warning("New final scores couldn't be loaded, so some finished games may look unfinished.")
        saved = read_json("predictions/final_scores.json")
        return {game: saved[game] for game in saved if game.startswith(f"{season}_")}


def load_scores_or_warn(season):
    """Return {game: (away score, home score)} for the season's finished games."""
    finished = load_finished_or_warn(season)
    return {game: tuple(result["score"]) for game, result in finished.items()}


def read_private(name):
    """Read a file from the private repo, with a key that can only read it."""
    answer = requests.get(
        PRIVATE + name,
        headers={
            "Authorization": f"Bearer {st.secrets['PROPS_READ_TOKEN']}",
            "Accept": "application/vnd.github.raw+json",
        },
        timeout=15,
    )
    answer.raise_for_status()
    return pd.read_csv(io.StringIO(answer.text))


@st.cache_data(ttl="5m", show_spinner="Loading lines...")
def download_prop_lines():
    return read_private("prop_lines.csv")


@st.cache_data(ttl="5m", show_spinner="Loading stars...")
def download_star_log():
    return read_private(STAR_LOG.as_posix())


def load_star_log():
    """Return the saved star ratings, or None if they can't be read for any reason."""
    try:
        return download_star_log()
    except Exception:  # none saved yet, no key, or GitHub can't be reached
        return None


def load_prop_lines():
    """Return the saved lines, or None if they can't be read for any reason."""
    try:
        return download_prop_lines()
    except Exception:  # no key yet, no lines yet, or GitHub can't be reached
        return None


def show_update_notice():
    """Say so if some files are newer than others, or if they may be out of date."""
    if st.session_state.get("offline"):
        st.warning("GitHub couldn't be reached, so this may not be the latest update.")
    logged = [load_log()["logged_at_utc"].max(), load_score_log()["logged_at_utc"].max()]
    notice = describe_update(
        read_json("predictions/last_run.json"),
        read_json("predictions/props_run.json"),
        pd.Timestamp(max(logged)),
        pd.Timestamp.now(tz="UTC"),
    )
    if notice:
        st.info(notice)


def show_last_updated():
    """Show when the last automatic run finished with no problems."""
    finished = read_json("predictions/last_run.json").get("finished_at_utc")
    if finished:
        st.caption(f"Last updated: {long_time(pd.Timestamp(finished))}")


def show_status():
    """Show when injuries and QBs were checked, and when the next update is due."""
    workflow = read_text(".github/workflows/update.yml")
    schedule = read_schedule(workflow) if workflow else []
    last_run = read_json("predictions/last_run.json")
    st.html(draw_status(last_run, schedule, pd.Timestamp.now(tz="UTC")))


def load_extras(picks):
    """Return {game: its saved wind, signals and past results}, for the breakdowns.

    A missing or damaged file only leaves its own part out.
    """

    def try_reading(read, name):
        try:
            return read(name)
        except ValueError:  # a damaged file
            return None

    files = {
        "forecasts": try_reading(read_csv, "predictions/forecast_log.csv"),
        "signals": try_reading(read_csv, "predictions/signal_log.csv"),
        "backtest": try_reading(read_json, "outputs/line_backtest.json"),
        "signal_tests": (try_reading(read_json, "outputs/stage9_test_results.json") or {}).get("signals"),
    }
    return collect_extras([pick.game_id for pick in picks], **files)


def load_new_props():
    """Return the stage 19 stats' (log, reasons, matchup cutoffs). A problem only leaves them out."""
    try:
        log = read_csv(NEW_LOG)
        return (None, {}, {}) if log is None else (log, read_json(NEW_DETAILS), read_json(NEW_CUTOFFS))
    except ValueError:  # a damaged file
        return None, {}, {}


def load_hidden():
    """Return {(game, player): why his number says "Not enough history"}."""
    return find_hidden(load_or_none(HIDDEN_LOG))


def load_key_matchups(picks, season, week, teams):
    """Return {game: its key matchups as HTML}. A problem here only leaves them out."""
    try:
        log = read_csv(PROPS_LOG)
        found = key_matchups(log, season, week, teams, read_json(DETAILS), read_json(CUTOFFS), load_hidden())
        return {
            pick.game_id: draw_key_matchups(pick, found.get(pick.game_id)) for pick in picks
        }
    except Exception:  # nothing saved yet, or a damaged file. The picks still show.
        return {}
