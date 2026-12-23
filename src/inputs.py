"""Build one table with every input used in stage 5, using frozen settings.

Nothing is chosen here. Every setting was fixed in stages 1 to 4.
"""

import json
from pathlib import Path

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src import epa, matchups, qb
from src.data import load_games
from src.elo import EloSettings, run_elo
from src.live import (
    FIRST_PLAY_BY_PLAY_STARTERS,
    first_dropback_starters,
    use_play_by_play_starters,
)
from src.model import FIRST_TRAINING_SEASON, add_features
from src.players import (
    FIRST_PLAYER_SEASON,
    load_snaps,
    load_statuses,
    run_missing_players,
)
from src.rest import add_rest_features

OUTPUTS = Path("outputs")
FIRST_RATING_SEASON = 2015

# Each input, and the only direction it may push a home win: 1 = up, -1 = down.
# Every input is the home team compared with the away team.
DIRECTIONS = {
    "elo_log_odds": 1,  # includes home advantage
    "qb_change": 1,
    "off_epa_gap": 1,
    "def_epa_gap": -1,  # EPA allowed, so higher is worse
    "rest_gap": 1,
    "missing_regulars": -1,
    "run_matchup": 1,
}
ALL_INPUTS = list(DIRECTIONS)


def load_plays(seasons):
    """Download the plays once, with the columns every rating needs."""
    columns = epa.PLAY_COLUMNS + qb.QB_PLAY_COLUMNS + matchups.PLAY_COLUMNS
    columns = list(dict.fromkeys(columns))
    return pd.concat(
        [nfl.load_pbp([season]).select(columns).to_pandas() for season in seasons],
        ignore_index=True,
    )


def fix_starters(history, plays):
    """From 2023 on, use the first QB to drop back instead of the schedule's."""
    if history["season"].max() < FIRST_PLAY_BY_PLAY_STARTERS:
        return history
    players = nfl.load_players().to_pandas().dropna(subset=["gsis_id"])
    names = dict(zip(players["gsis_id"], players["display_name"]))
    qb_ids = set(players[players["position"] == "QB"]["gsis_id"])
    return use_play_by_play_starters(
        history, first_dropback_starters(plays, qb_ids), names
    )


def build_inputs(last_season, last_date=None):
    """Return every game from 2016 on, with its inputs from before kickoff.

    `last_date` leaves out later games, so a result can be repeated exactly.
    """
    history = load_games(list(range(qb.FIRST_HISTORY_SEASON, last_season + 1)))
    if last_date is not None:
        history = history[history["kickoff"] < pd.Timestamp(last_date) + pd.Timedelta(days=1)]
    all_plays = load_plays(range(qb.FIRST_HISTORY_SEASON, last_season + 1))
    history = fix_starters(history, all_plays)

    live = json.loads((OUTPUTS / "live_settings.json").read_text())
    default, challenger = live["default"], live["challenger"]
    epa_choices = json.loads((OUTPUTS / "epa_settings.json").read_text())

    games = history[history["season"] >= FIRST_RATING_SEASON].reset_index(drop=True)
    plays = all_plays[all_plays["season"] >= FIRST_RATING_SEASON]

    # Stages 1 and 2: Elo and EPA. Rest is from stage 3.
    games = run_elo(games, EloSettings(**default["elo"]))
    epa_settings = epa.EpaSettings(
        epa_choices["update_weight"],
        epa_choices["season_reset"],
        epa_choices["adjust_for_opponent"],
    )
    summary = epa.summarize_epa(plays, epa_choices["drop_lopsided"])
    games = epa.run_epa_ratings(games, summary, epa_settings)
    games = add_rest_features(add_features(games))

    # Stage 3: QB changes, which need the full history.
    rated, _ = qb.run_qb_ratings(
        history,
        qb.summarize_qb_games(all_plays),
        default["qb_starting_value"],
        qb.QbSettings(**default["qb"]),
    )
    qb_change = rated.set_index("game_id")["qb_change_gap"]

    # Stage 4: missing players and the run matchup.
    missing = run_missing_players(
        games,
        load_snaps(range(FIRST_RATING_SEASON, last_season + 1)),
        load_statuses(range(FIRST_PLAYER_SEASON, last_season + 1), games),
        challenger["window"],
        challenger["regulars_only"],
    )
    matched = matchups.run_matchups(
        games, matchups.summarize_matchups(plays), challenger["matchup_update_weight"]
    )

    elo_prob = games["home_win_prob"]
    games = games.assign(
        elo_log_odds=np.log(elo_prob / (1 - elo_prob)),
        qb_change=games["game_id"].map(qb_change),
        missing_regulars=missing["missing_total_total"],
        run_matchup=matched["matchup_run_success"],
    )
    games = games[games["season"] >= FIRST_TRAINING_SEASON]
    if games[ALL_INPUTS].isna().any().any():
        raise ValueError("Some games are missing an input.")
    return games
