"""The stage 19 props for upcoming games: their own log, reasons and matchup labels.

They are kept apart from the first four stats, so a problem here can't affect those. The log
works like the main one: add-only, and the last row before kickoff counts.
"""

from pathlib import Path

import pandas as pd

from src.live_props import ACTIVE, CLEAR_EXTRA
from src.prop_new import MEASURED, QB_RUSHING, project_stat
from src.prop_reasons import STEPS, explain, ordinary_values, round_reasons

NEW_LOG = Path("predictions/props_new_log.csv")
NEW_DETAILS = Path("predictions/props_new_details.json")
NEW_RESULTS = Path("predictions/prop_new_results.json")
NEW_CUTOFFS = Path("outputs/stage19_matchup_cutoffs.json")
# Eastern time. The first games these can be graded for. Set before that night's 8:00 PM kickoff.
# Bengals at Colts, earlier that day, has no logged projections, so it never counts.
NEW_FIRST_DAY = "2026-12-26"

# A QB's opponent is rated by the yards starting QBs gain on it, not by its run defense.
QB_STEPS = STEPS | {"injuries": [], "opponent": ["opponent_runs"]}


def ordinary_for_new(teams, starts, finished, season):
    """What counts as ordinary, with what an average defense allows QBs on runs."""
    recent = starts[starts["season"].ge(season - 1) & starts["game_id"].isin(finished["game_id"])]
    allowed = (recent["yards_designed"] + recent["yards_scramble"]).mean()
    return ordinary_values(teams, finished, season) | {"opponent_runs": allowed}


def explain_stat(rows, stat, model, ordinary):
    """What each reason adds, as for the first four stats."""
    steps = QB_STEPS if stat.market == QB_RUSHING else STEPS
    return explain(
        rows, stat.market, model, ordinary, steps, lambda step, _, model: project_stat(step, stat, model)
    )


def make_log_rows(found, ordinary, usual):
    """Turn the projected rows into the main log's columns. `found` is [(stat, model, rows)]."""
    parts = []
    for stat, _, rows in found:
        market, is_qb = stat.market, stat.market == QB_RUSHING
        if is_qb:
            efficiency = (rows["mean"] / rows["volume"]).where(rows["volume"] > 0, 0.0)
            opponent_gap = rows["opponent_runs"] / ordinary["opponent_runs"] - 1
            teammates_out = pd.Series(False, index=rows.index)
        else:
            efficiency = rows["rate"]
            opponent_gap = rows[f"opponent_{market.rate}"] / usual[market.rate] - 1
            teammates_out = rows[f"extra_{market.volume}"] >= CLEAR_EXTRA
        parts.append(
            rows[["game_id", "team", "opponent", "player_id", "position"]].assign(
                market=stat.name,
                group=rows["group"],
                status=ACTIVE,
                projection=rows["projection"].round(1),
                volume=rows["volume"].round(1),
                efficiency=efficiency.round(3),
                last8_average=rows[f"last8_{market.name}"].round(1),
                last8_median=rows[f"last8_median_{market.name}"].round(1),
                opponent_gap=opponent_gap.round(3),
                teammates_out=teammates_out,
                questionable=rows["questionable"] > 0,
                wind_knots=rows["wind"],
            )
        )
    return pd.concat(parts, ignore_index=True)


def explain_new(found, ordinary, by_hand=()):
    """Return {game: {stat: {player: his reasons}}}, in the same form as the main file."""
    result = {}
    for stat, model, rows in found:
        reasons = explain_stat(rows, stat, model, ordinary).to_dict("records")
        for row, reason in zip(rows.itertuples(), reasons):
            result.setdefault(row.game_id, {}).setdefault(stat.name, {})[row.player_id] = {
                "projection": round(row.projection, 1),
                **round_reasons(reason, stat.market.name),
                "opponent_share": round(reason["opponent_share"], 4) + 0.0,
            } | ({"set_by_hand": True} if row.player_id in by_hand else {})
    return result


def merge_details(saved, new):
    """Both files' reasons together, for the pages."""
    return {game: saved.get(game, {}) | new.get(game, {}) for game in saved | new}


def lines_for_new(lines):
    """The same saved lines, under the new stats' names, such as a QB's rushing line.

    `lines` must already be the last ones saved before each kickoff. Choosing one stat first would
    bring back an old line for a stat that is missing from the last save.
    """
    return pd.concat(
        [lines[lines["market"] == measured].assign(market=name) for name, measured in MEASURED.items()],
        ignore_index=True,
    )
