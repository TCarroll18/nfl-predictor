"""Break each projection into its reasons, and label the matchup.

Start with everything ordinary except the player's own role, then put the real numbers
back one group at a time. The same frozen model projects each step, so the changes always
add up to the projection. Nothing here changes a projection.
"""

import json
from pathlib import Path

import pandas as pd

from src.adjustments import Adjustments, multiply
from src.prop_models import MARKETS, expanded_group, main_group, project
from src.prop_volume import is_rising
from src.props import RATES, VOLUMES
from src.scores import RECENT_GAMES

DETAILS = Path("predictions/props_details.json")
CUTOFFS = Path("outputs/stage10_matchup_cutoffs.json")

# The order matters a little, because the effects overlap, so it is fixed.
STEPS = {
    "injuries": [f"extra_{volume}" for volume in VOLUMES] + ["questionable"],
    "script": ["our_margin", "our_total"],
    "opponent": [f"opponent_{kind}" for kind in [*VOLUMES, *RATES]],
    "wind": ["wind"],
}
REASONS = ["role", *STEPS]
CATCHES = ("receptions", "rb_receptions")  # counted in catches. The others are yards
# Information only. Each is saved only when it is true.
TAGS = ["rising", "left_injured", "set_by_hand", "stepping_in"]
# How often players stepping in for a team's main back or receiver beat our number on 2018-2022, in %.
STEPPING_IN = {"rushing_yards": 62, "receiving_yards": 56}

STRONG_PLUS, PLUS, NEUTRAL = "Strong plus", "Plus", "Neutral"
MINUS, STRONG_MINUS = "Minus", "Strong minus"
QUANTILES = {STRONG_MINUS: 0.10, MINUS: 0.25, PLUS: 0.75, STRONG_PLUS: 0.90}


# --- Reasons ----------------------------------------------------------------


def ordinary_values(teams, finished, season):
    """What counts as ordinary: nobody out, an even game, an average defense and no wind.

    `teams` is each team's numbers in each game. Only `finished` games are used, and
    defenses are averaged since last season.
    """
    recent = finished[finished["season"] >= season - 1]["game_id"]
    teams = teams[teams["game_id"].isin(recent)]
    totals = (finished["home_score"] + finished["away_score"]).tail(RECENT_GAMES)
    values = dict.fromkeys([column for columns in STEPS.values() for column in columns], 0.0)
    values |= {f"opponent_{kind}": teams[f"off_{kind}"].mean() for kind in [*VOLUMES, *RATES]}
    return values | {"our_total": totals.mean()}


def explain(rows, market, model, ordinary, steps=STEPS, project=project):
    """Return what each reason adds, and the opponent's effect as a share, such as 0.05."""
    step = rows.assign(**ordinary)
    before = project(step, market, model)["projection"]
    found = {"role": before}
    for reason, columns in steps.items():
        step = step.assign(**{column: rows[column] for column in columns})
        after = project(step, market, model)["projection"]
        found[reason] = after - before
        if reason == "opponent":
            found["opponent_share"] = (found[reason] / before).where(before > 0, 0.0)
        before = after
    return pd.DataFrame(found)


def decimals(market_name):
    return 2 if market_name in CATCHES else 1


def round_reasons(reasons, market_name):
    """Round for showing. The rounding goes into the role, so the numbers still add up."""
    places = decimals(market_name)
    total = round(sum(reasons[name] for name in REASONS), places)
    shown = {name: round(reasons[name], places) + 0.0 for name in STEPS}  # + 0.0 avoids "-0.0"
    return {"role": round(total - sum(shown.values()), places) + 0.0, **shown, "total": total}


def is_stepping_in(rows, market):
    """Expanded role players whose team's main back or receiver is out, for the stats with a warning."""
    column = f"main_out_{market.volume}"
    if market.name not in STEPPING_IN or column not in rows:
        return pd.Series(False, index=rows.index)
    return expanded_group(rows, market) & rows[column].astype(bool)


def add_adjustments(reasons, corners, top_out, market_name, exact=None):
    """Add what missing cornerbacks and his team's missing top receiver change, if they apply.

    `exact` is his projection before either, unrounded, so the total matches the logged number.
    """
    if not corners and not top_out:
        return reasons
    places, start = decimals(market_name), reasons["total"]
    exact = start if exact is None else exact
    total = round(exact * (1 + corners) * (1 + top_out), places)
    result = reasons | {"total": total}
    if corners:
        added = round(start * corners if top_out else total - start, places)
        result |= {"corners": added, "corners_share": corners}
    if top_out:
        result |= {"top_out": round(total - start - result.get("corners", 0), places), "top_out_share": top_out}
    return result


def explain_players(tables, models, ordinary, adjustments=Adjustments()):
    """Return {game: {market: {player: his reasons}}} for everyone who is projected."""
    found = {}
    for market in MARKETS:
        if market.name not in models:
            continue
        model = models[market.name]
        rows = tables[model["share_weight"]]
        rows = rows[main_group(rows, market) | expanded_group(rows, market)]
        if rows.empty:
            continue
        reasons = explain(rows, market, model, ordinary)
        shares = adjustments.find(rows, market.name, main_group(rows, market))
        exact = project(rows, market, model)["projection"]
        logged = (exact * multiply(shares)).round(1)  # as in the log
        rising = is_rising(rows) if "young" in rows else [False] * len(rows)
        left = rows["left_injured"] if "left_injured" in rows else [False] * len(rows)
        hand = rows["set_by_hand"] if "set_by_hand" in rows else [False] * len(rows)
        for game, player, projection, before, corners, top_out, row, *tags in zip(
            rows["game_id"], rows["player_id"], logged, exact, shares["corners"], shares["top_out"], reasons.to_dict("records"), rising, left, hand,
            is_stepping_in(rows, market),
        ):  # fmt: skip
            found.setdefault(game, {}).setdefault(market.name, {})[player] = {
                "projection": projection,
                **add_adjustments(round_reasons(row, market.name), corners, top_out, market.name, before),
                "opponent_share": round(row["opponent_share"], 4) + 0.0,
            } | {name: True for name, tagged in zip(TAGS, tags) if tagged}
    return found


def add_games(saved, new):
    """Return the file's new text. Only the `new` games are replaced."""
    return json.dumps(saved | new, indent=1) + "\n"


def reasons_for(details, row):
    """A logged projection's reasons, or None unless they give exactly that number."""
    found = details.get(row["game_id"], {}).get(row["market"], {}).get(row["player_id"])
    return found if found and found["projection"] == row["projection"] else None


# --- Labels -----------------------------------------------------------------


def find_cutoffs(shares):
    """The opponent's effect that starts each label, from past projections."""
    return {label: round(float(shares.quantile(q)), 4) for label, q in QUANTILES.items()}


def label_matchup(share, cutoffs):
    if share >= cutoffs[STRONG_PLUS]:
        return STRONG_PLUS
    if share >= cutoffs[PLUS]:
        return PLUS
    if share <= cutoffs[STRONG_MINUS]:
        return STRONG_MINUS
    if share <= cutoffs[MINUS]:
        return MINUS
    return NEUTRAL
