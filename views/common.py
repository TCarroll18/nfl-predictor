"""Load the saved files and final scores that the pages share."""

import io
import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
import requests
import streamlit as st

from src.lines import find_finished
from src.live_props import PROPS_LOG
from src.live_scores import SCORE_LOG, scores_that_count
from src.prop_cards import draw_key_matchups, key_matchups
from src.prop_reasons import CUTOFFS, DETAILS
from src.status import draw_status, long_time, read_schedule

FOLDER = Path(__file__).parent.parent
PROP_LINES = "https://api.github.com/repos/TCarroll18/nfl-props-data/contents/prop_lines.csv"


def read_json(name):
    path = FOLDER / name
    return json.loads(path.read_text()) if path.exists() else {}


def load_log():
    return pd.read_csv(FOLDER / "predictions" / "live_log.csv")


def load_score_log():
    return pd.read_csv(FOLDER / SCORE_LOG)


def load_forecasts():
    """The margin, total and score that count for each game."""
    return scores_that_count(load_score_log())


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


@st.cache_data(ttl="10m", show_spinner="Loading lines...")
def download_prop_lines():
    """Read the saved lines from the private repo, with a key that can only read it."""
    answer = requests.get(
        PROP_LINES,
        headers={
            "Authorization": f"Bearer {st.secrets['PROPS_READ_TOKEN']}",
            "Accept": "application/vnd.github.raw+json",
        },
        timeout=15,
    )
    answer.raise_for_status()
    return pd.read_csv(io.StringIO(answer.text))


def load_prop_lines():
    """Return the saved lines, or None if they can't be read for any reason."""
    try:
        return download_prop_lines()
    except Exception:  # no key yet, no lines yet, or GitHub can't be reached
        return None


def show_last_updated():
    """Show when the last automatic run finished with no problems."""
    finished = read_json("predictions/last_run.json").get("finished_at_utc")
    if finished:
        st.caption(f"Last updated: {long_time(pd.Timestamp(finished))}")


def show_status():
    """Show when injuries and QBs were checked, and when the next update is due."""
    workflow = FOLDER / ".github" / "workflows" / "update.yml"
    schedule = read_schedule(workflow.read_text()) if workflow.exists() else []
    last_run = read_json("predictions/last_run.json")
    st.html(draw_status(last_run, schedule, pd.Timestamp.now(tz="UTC")))


def load_key_matchups(picks, season, week, teams):
    """Return {game: its key matchups as HTML}. A problem here only leaves them out."""
    try:
        log = pd.read_csv(FOLDER / PROPS_LOG)
        found = key_matchups(log, season, week, teams, read_json(DETAILS), read_json(CUTOFFS))
        return {
            pick.game_id: draw_key_matchups(pick, found.get(pick.game_id)) for pick in picks
        }
    except Exception:  # nothing saved yet, or a damaged file. The picks still show.
        return {}
