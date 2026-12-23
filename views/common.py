"""Load the saved files and final scores that the pages share."""

import json
from pathlib import Path

import nflreadpy as nfl
import pandas as pd
import streamlit as st

from src.live_scores import SCORE_LOG, scores_that_count

FOLDER = Path(__file__).parent.parent


def read_json(name):
    path = FOLDER / name
    return json.loads(path.read_text()) if path.exists() else {}


def load_log():
    return pd.read_csv(FOLDER / "predictions" / "live_log.csv")


def load_forecasts():
    """The margin, total and score that count for each game."""
    path = FOLDER / SCORE_LOG
    return scores_that_count(pd.read_csv(path)) if path.exists() else {}


@st.cache_data(ttl="10m", show_spinner="Checking for final scores...")
def load_scores(season):
    """Return {game: (away score, home score)} for the season's finished games."""
    nfl.clear_cache()  # nflreadpy keeps its own copy, which would go out of date
    games = nfl.load_schedules([season]).to_pandas()
    games = games.dropna(subset=["home_score", "away_score"])
    return {
        game.game_id: (int(game.away_score), int(game.home_score))
        for game in games.itertuples()
    }


def load_scores_or_warn(season):
    try:
        return load_scores(season)
    except Exception:  # no internet, or the data site is down
        st.warning("Final scores couldn't be loaded, so finished games may look unfinished.")
        return {}
