"""The four stage 9 signals: ideas about where the betting market might be off.

The exact definitions are in outputs/stage9_definitions.md. Signals are tracked to
see if the ideas hold up. They never change a prediction, and none of them is
advice. Every measure uses only what was known before kickoff.
"""

from collections import defaultdict

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from src.evaluate import win_rate_range
from src.matchups import run_matchups, summarize_matchups

VERSION = "stage9-v1"
WIND, SPECIAL, NEW_QB, RUN = "wind", "special_teams", "new_qb", "run_matchup"
SIGNALS = {
    WIND: "Under in strong forecast wind",
    SPECIAL: "Better recent special teams",
    NEW_QB: "Under with a new starting QB",
    RUN: "Better run matchup",
}
UNDER = "under"  # the side for WIND and NEW_QB. The others name a team.

WINDY_KNOTS = 13  # 15 mph, to the nearest whole number
SPECIAL_WEIGHT = 0.10  # how much the latest game counts
SPECIAL_RESET = 1 / 3  # how far ratings move back to average between seasons
RUN_WEIGHT = 0.06  # the same as in the win model
TOP_SHARE = 0.20
BREAK_EVEN = 110 / 210  # 52.4%: risking 110 to win 100
LEVEL = 0.05


# --- Measures, from earlier games only ---------------------------------------


def summarize_special(plays):
    """Return {(game, team): net EPA on special teams plays}.

    That is every kickoff, punt, field goal and extra point. Net means the
    team's EPA minus the opponent's, so the two teams' numbers are opposites.
    """
    plays = plays[(plays["special"] == 1) & plays["epa"].notna()]
    gained = plays.groupby(["game_id", "posteam"])["epa"].sum()
    allowed = plays.groupby(["game_id", "defteam"])["epa"].sum()
    return gained.sub(allowed, fill_value=0).to_dict()


def run_special(games, net):
    """Return the home team's special teams rating minus the away team's.

    The average rating is 0, because each game's two numbers are opposites.
    Unplayed games aren't in `net`, so they don't change a rating.
    """
    ratings, season, gaps = defaultdict(float), None, []
    for game in games.itertuples():
        if game.season != season:
            season = game.season
            for team in ratings:
                ratings[team] *= 1 - SPECIAL_RESET
        gaps.append(ratings[game.home_team] - ratings[game.away_team])  # before the game
        for team in [game.home_team, game.away_team]:
            if (game.game_id, team) in net:
                change = net[game.game_id, team] - ratings[team]
                ratings[team] += SPECIAL_WEIGHT * change
    return np.array(gaps)


def find_new_starters(games):
    """Return whether either team has a QB making his first start for it this season.

    The team's first game of the season never counts.
    """
    started, found = defaultdict(set), []
    for game in games.itertuples():
        is_new = False
        for team, qb in [(game.home_team, game.home_qb_id), (game.away_team, game.away_qb_id)]:
            earlier = started[game.season, team]
            if pd.isna(qb):
                continue
            is_new |= bool(earlier) and qb not in earlier
            earlier.add(qb)
        found.append(is_new)
    return np.array(found)


def add_measures(games, plays, winds, placeholders=None):
    """Return `games` with the number behind each signal, all from before kickoff.

    `winds` is {game: forecast knots}. `placeholders` holds made-up summary rows
    for games that haven't been played, as in src/live.py.
    """
    summary = summarize_matchups(plays)
    if placeholders is not None:
        summary = pd.concat([summary, placeholders], ignore_index=True)
    return games.assign(
        wind_knots=games["game_id"].map(winds),
        special_gap=run_special(games, summarize_special(plays)),
        new_qb=find_new_starters(games),
        run_gap=run_matchups(games, summary, RUN_WEIGHT)["matchup_run_success"],
    )


def find_cutoffs(measured):
    """Return the gap that only the biggest 20% of mismatches reach."""
    return {
        SPECIAL: float(measured["special_gap"].abs().quantile(1 - TOP_SHARE)),
        RUN: float(measured["run_gap"].abs().quantile(1 - TOP_SHARE)),
    }


def find_signals(measured, cutoffs):
    """Return one row per signal: the game, the signal, its side and its number."""
    rows = []
    for game in measured.itertuples():
        if game.wind_knots >= WINDY_KNOTS:  # False if there is no forecast
            rows.append((game.game_id, WIND, UNDER, game.wind_knots))
        if game.new_qb:
            rows.append((game.game_id, NEW_QB, UNDER, 1))
        for signal, gap in [(SPECIAL, game.special_gap), (RUN, game.run_gap)]:
            if abs(gap) >= cutoffs[signal]:
                side = game.home_team if gap > 0 else game.away_team
                rows.append((game.game_id, signal, side, gap))
    return pd.DataFrame(rows, columns=["game_id", "signal", "side", "value"])


# --- Results -------------------------------------------------------------------


def grade(game, side):
    """Return True if the side beat the line, False if not, or None for a push."""
    if side == UNDER:
        ahead = game["total_line"] - (game["home_score"] + game["away_score"])
    else:
        # The line is how many points the home team was expected to win by.
        ahead = game["home_score"] - game["away_score"] - game["spread_line"]
        if side == game["away_team"]:
            ahead = -ahead
    if pd.isna(ahead):
        raise ValueError(f"No line or score for {game['game_id']}")
    return None if ahead == 0 else bool(ahead > 0)


def summarize(results):
    """Return the record, 95% range and chance of doing this well at break-even."""
    decided = np.array([result for result in results if result is not None], dtype=bool)
    wins, count = int(decided.sum()), len(decided)
    low, high = win_rate_range(decided)
    return {
        "wins": wins, "losses": count - wins, "pushes": len(results) - count,
        "rate": wins / count, "low": low, "high": high,
        "p_value": float(binomtest(wins, count, BREAK_EVEN, alternative="greater").pvalue),
    }  # fmt: skip


def adjust_for_several(p_values):
    """Holm's correction, for testing several ideas at once.

    The smallest p-value is multiplied by the number of ideas, the next by one
    fewer, and so on. An adjusted value can't be below an earlier one.
    """
    adjusted, highest = {}, 0.0
    for place, name in enumerate(sorted(p_values, key=p_values.get)):
        highest = max(highest, min(1.0, (len(p_values) - place) * p_values[name]))
        adjusted[name] = highest
    return adjusted


def label(test, history):
    """Return {signal: "passed" or "not proven"}, by the rule set in advance."""
    adjusted = adjust_for_several({name: test[name]["p_value"] for name in SIGNALS})
    return {
        name: "passed"
        if adjusted[name] < LEVEL and history[name]["rate"] > BREAK_EVEN
        else "not proven"
        for name in SIGNALS
    }
