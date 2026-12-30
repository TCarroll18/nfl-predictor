"""Rate each player prop from 1 to 5 stars, or Skip, by outputs/star_rules.md.

Stars rank how strong the case is for one side of the line. They change no projection. They are
worked out from lines, so they are only saved in the private repo and never printed.
"""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from src.evaluate import moneyline_to_probability
from src.live import format_utc
from src.live_props import EXPANDED, last_rows
from src.prop_cards import MINUSES, PLUSES, last_saved_lines, most_common_lines
from src.prop_new_live import lines_for_new
from src.prop_record import find_break_evens
from src.star_ranges import (
    B,
    INPUTS,
    add_past,
    chance_over,
    find_inputs,
    find_leans,
    find_quantiles,
    is_replacing,
    place,
)

RANGES = Path("outputs/star_ranges.json")
STAR_LOG = Path("star_log.csv")  # in the private repo
HANDOFF = Path("star-inputs")  # one run's inputs, passed between its steps. Git ignores it
VERSION = "stars-v1"

OVER, UNDER = "over", "under"
BASES = [(0.70, 5), (0.65, 4), (0.60, 3), (0.55, 2)]  # below these is 1 star
MOST_STARS, LEAST_STARS = 5, 1
WORST_PRICE = -130
OLD_LINE = pd.Timedelta(hours=24)
STALE = pd.Timedelta(hours=1)
BIG_DISAGREEMENT = 0.75
LOW_VOLUME = 12  # carries a game
MATCHUP_NOT_SCORED = ["rb_receptions", "rb_receiving_yards", "qb_rushing_yards"]
UNRATED = ["qb_rushing_yards"]  # the owner's decision: its chances were too high in testing

REPLACING, NO_QB, NO_HISTORY = "Stepping in for a main starter", "QB unconfirmed", "Not enough history"
NO_LINE, NO_PRICE, OLD, NOT_RATED = "No line", "No price saved", "Old line", "Not rated"
GONE = "No longer projected"

BIG, LAST8, CORNERS, TOP_OUT, LOW, FLIPPED = TAGS = [
    "Big disagreement", "Last-8 disagrees", "Corner boost", "Top receiver out", "Low-volume back", "Flipped side",
]  # fmt: skip

KEYS = ["game_id", "player_id", "market"]
COLUMNS = [
    "rated_at_utc", "kickoff_utc", "season", "week", "game_id", "player_id", "player", "team", "position",
    "market", "group", "projection", "last8_average", "line", "line_saved_at_utc", "side", "chance", "skip",
    "stars", "stars_plain", "base", "matchup", "price_off", "questionable_off", "line_off", "best_price",
    "break_even", "low", "high", "reasons", "tags", "range_version", "version", "code_commit",
]  # fmt: skip
TEXT = ["line_saved_at_utc", "side", "skip", "reasons", "tags"]
BLANK = dict.fromkeys(COLUMNS[COLUMNS.index("line") : COLUMNS.index("range_version")], np.nan) | dict.fromkeys(TEXT, "")


# --- One run's inputs, from the steps that project players ------------------------------------


def make_inputs(rows, stat, past, names, times=1.0):
    """What a rating needs about each player, except the lines. `rows` has his projection.

    `past` comes from `describe_past`. `times` is what our adjustments multiply his projection by.
    """
    rows = rows.assign(times=times, replacing=is_replacing(rows, stat)).reset_index(drop=True)
    rows = add_past(rows, past)
    about = rows[["game_id", "player_id", "team", "position", "group"]].assign(
        market=stat.name, projection=(rows["projection"] * rows["times"]).round(1), plain=rows["projection"],
        last8_average=rows[f"last8_{stat.market.name}"], last8_carries=rows["last8_carries"],
        times=rows["times"], replacing=rows["replacing"], player=rows["player_id"].map(names).fillna(rows["player_id"]),
    )  # fmt: skip
    return pd.concat([about, find_inputs(rows, stat)[INPUTS]], axis=1)


def hand_over(name, parts, now):
    """Keep this run's inputs for the step that rates them. They hold no line."""
    HANDOFF.mkdir(exist_ok=True)
    pd.concat(parts, ignore_index=True).assign(made_at_utc=format_utc(now)).to_csv(HANDOFF / f"{name}.csv", index=False)


def read_handed_over(now):
    """Return this run's inputs, or None. Files left from an earlier run don't count."""
    tables = [pd.read_csv(path) for path in sorted(HANDOFF.glob("*.csv"))]
    tables = [t for t in tables if len(t) and now - pd.Timestamp(t["made_at_utc"].iloc[0]) < STALE]
    return pd.concat(tables, ignore_index=True) if tables else None


# --- Lines ------------------------------------------------------------------------------------


def with_new_stats(lines):
    """Add the same lines under the newer stats' names, such as a QB's rushing line."""
    return pd.concat([lines, lines_for_new(lines)], ignore_index=True)


def find_lines(lines, now):
    """Return what each prop's line was in its game's first and last saves, with its prices.

    {key: {"line", "first", "saved", "over", "under" (the best prices) and both break-evens}}
    """
    if lines is None or lines.empty:
        return {}
    saved, kickoff = (pd.to_datetime(lines[c], utc=True) for c in ["saved_at_utc", "kickoff_utc"])
    lines = lines[lines["matched"] & (saved < kickoff) & (saved <= now)]
    if lines.empty:
        return {}
    earliest = lines.groupby("game_id")["saved_at_utc"].transform("min")
    first = most_common_lines(with_new_stats(lines[lines["saved_at_utc"] == earliest]))
    last = with_new_stats(last_saved_lines(lines))
    common = most_common_lines(last)
    rates = find_break_evens(last, common)
    keys = list(zip(last["game_id"], last["player_id"], last["market"]))
    at_line = last[[common[key][0] == line for key, line in zip(keys, last["line"])]]
    best = at_line.groupby(KEYS)[["over_price", "under_price"]].max()
    times = last.groupby("game_id")["saved_at_utc"].max()
    return {
        key: {
            "line": line, "first": first.get(key, (None,))[0], "saved": times[key[0]],
            OVER: best.loc[key, "over_price"], UNDER: best.loc[key, "under_price"],
            "break_even": dict(zip([OVER, UNDER], rates.get(key, (np.nan, np.nan)))),
        }
        for key, (line, _, _) in common.items()
    }  # fmt: skip


# --- One rating -------------------------------------------------------------------------------


def find_base(chance):
    return next((stars for least, stars in BASES if chance >= least), LEAST_STARS)


def score_matchup(label, side):
    """Half a star for a matchup that supports our side, or minus half for one against it."""
    helps_over = 1 if label in PLUSES else -1 if label in MINUSES else 0
    return 0.5 * helps_over * (1 if side == OVER else -1)


def keep_in_range(stars):
    return min(max(stars, LEAST_STARS), MOST_STARS)


def is_flipped(side, projection, line):
    """Whether his range leans the other way from our projection. Exactly on the line has no side to flip."""
    return projection != line and (projection > line) != (side == OVER)


def find_tags(chance, side, line, last8, found, position, carries, projection):
    """Tracked, and never scored."""
    tags = {
        BIG: chance >= BIG_DISAGREEMENT,
        LAST8: pd.notna(last8) and last8 != line and (last8 > line) != (side == OVER),
        CORNERS: bool(found.get("corners_share")),
        TOP_OUT: bool(found.get("top_out_share")),
        LOW: position == "RB" and carries < LOW_VOLUME,
        FLIPPED: is_flipped(side, projection, line),
    }
    return [name for name in TAGS if tags[name]]


def is_worse(price, limit=WORST_PRICE):
    """Whether American odds cost more than the limit, such as -135 against -130."""
    return moneyline_to_probability(price) > moneyline_to_probability(limit) + 1e-9


WHEN_NONE = {"missing": "nobody_missing", "wind": "calm", "questionable": "healthy"}


def pick_reasons(leans, inputs, side):
    """The two inputs that push this player's range most toward our side.

    Having no wind, for one, can push it too, because the average player has some.
    """
    toward = leans if side == OVER else -leans
    toward = toward[toward > 0].sort_values(ascending=False)
    return [WHEN_NONE.get(name, name) if inputs[name] == 0 else name for name in toward.index[:2]]


def rate(row, model, found, label, lines, unconfirmed, hidden, now):
    """Rate one player's prop. `found` is what drives his projection, and `label` his matchup."""
    stat = row["market"]
    priced = lines.get((row["game_id"], row["player_id"], stat))
    result = BLANK | {"range_version": model["version"]}
    inputs = pd.DataFrame([{name: row[name] for name in INPUTS}]).astype(float)
    center, width = place(model, [row["plain"]], inputs)
    low, high = find_quantiles(model, center, width, times=row["times"])
    result |= {"low": round(float(low[0]), 1), "high": round(float(high[0]), 1)}
    if priced is not None:
        result |= {"line": priced["line"], "line_saved_at_utc": priced["saved"]}

    skip = ""
    if row["replacing"]:
        skip = REPLACING
    elif (row["game_id"], row["team"]) in unconfirmed:
        skip = NO_QB
    elif (row["game_id"], row["player_id"]) in hidden and row["group"] == EXPANDED and stat in ("receiving_yards", "receptions"):
        skip = NO_HISTORY
    elif priced is None:
        skip = NO_LINE
    elif now - pd.Timestamp(priced["saved"]) > OLD_LINE:
        skip = OLD
    if skip:
        return result | {"skip": skip}

    line = priced["line"]
    over = float(chance_over(model, center, width, line, times=row["times"])[0])
    # Exactly even goes with our projection.
    side = OVER if over > 0.5 or (over == 0.5 and row["projection"] >= line) else UNDER
    chance, price = max(over, 1 - over), priced[side]
    result |= {"side": side, "chance": round(chance, 4)}
    if pd.isna(price):
        return result | {"skip": NO_PRICE}
    leaning = model["version"] == B
    matchup = 0.0 if leaning or stat in MATCHUP_NOT_SCORED else score_matchup(label, side)
    moved = 0 if priced["first"] is None else line - priced["first"]
    off = {
        "price_off": -1 if is_worse(price) else 0,
        "questionable_off": -1 if row["questionable"] and not leaning else 0,
        "line_off": -1 if moved * (1 if side == OVER else -1) < 0 else 0,
    }
    base = find_base(chance)
    plain = base + sum(off.values())
    tags = find_tags(chance, side, line, row["last8_average"], found, row["position"], row["last8_carries"], row["projection"])
    return result | off | {
        "skip": NOT_RATED if stat in UNRATED else "", "base": base, "matchup": matchup,
        "stars": keep_in_range(plain + matchup), "stars_plain": keep_in_range(plain),
        "best_price": price, "break_even": priced["break_even"][side],
        "reasons": "|".join(pick_reasons(find_leans(model, inputs).iloc[0], inputs.iloc[0], side)) if leaning else "",
        "tags": "|".join(tags),
    }  # fmt: skip


# --- A whole run ------------------------------------------------------------------------------


def rate_all(inputs, ranges, lines, find_reason, find_label, unconfirmed, hidden, upcoming, commit, now):
    """Return a row for each projected prop in the upcoming games.

    `find_reason(row)` gives what drives his projection, and `find_label(row, found)` his matchup.
    """
    priced, games, rows = find_lines(lines, now), upcoming.set_index("game_id"), []
    for row in inputs[inputs["game_id"].isin(games.index)].to_dict("records"):
        found = find_reason(row) or {}
        game = games.loc[row["game_id"]]
        about = {
            "rated_at_utc": format_utc(now), "kickoff_utc": format_utc(game["kickoff_utc"]), "season": game["season"],
            "week": game["week"],
            "version": ranges["version"], "code_commit": commit,
        }  # fmt: skip
        about |= {name: row[name] for name in ["game_id", "player_id", "player", "team", "position", "market", "group", "projection"]}
        about["last8_average"] = round(row["last8_average"], 2)
        rows.append(about | rate(row, ranges["models"][row["market"]], found, find_label(row, found),
                                 priced, unconfirmed, hidden, now))  # fmt: skip
    return pd.DataFrame(rows, columns=COLUMNS)


UNCHANGED = [c for c in COLUMNS if c not in ("rated_at_utc", "code_commit", "kickoff_utc")]


def keep_new(rows, log, upcoming, commit, now):
    """Return only new or changed ratings, and a Skip for anyone who is no longer projected."""
    if log is None or log.empty:
        return rows
    last = last_rows(log.rename(columns={"rated_at_utc": "logged_at_utc"}), KEYS)
    last = last[last["game_id"].isin(upcoming["game_id"])]

    def simple(row):
        return tuple("" if pd.isna(row[c]) else round(row[c], 6) if isinstance(row[c], float) else row[c] for c in UNCHANGED)

    known = {tuple(row[k] for k in KEYS): row for row in last.to_dict("records")}
    keys = list(zip(*(rows[k] for k in KEYS)))
    is_new = [key not in known or simple(known[key]) != simple(row) for key, row in zip(keys, rows.to_dict("records"))]
    gone = [row | {"rated_at_utc": format_utc(now), "skip": GONE, "stars": np.nan, "code_commit": commit}
            for key, row in known.items() if key not in set(keys) and row["skip"] != GONE]  # fmt: skip
    changed = rows[pd.Series(is_new, index=rows.index, dtype=bool)]
    return pd.concat([changed, pd.DataFrame(gone)[COLUMNS]], ignore_index=True) if gone else changed


# --- Reading it back --------------------------------------------------------------------------


def last_ratings(log):
    """Return {(game, player, market): the last rating saved before kickoff}."""
    if log is None or log.empty:
        return {}
    last = last_rows(log.rename(columns={"rated_at_utc": "logged_at_utc"}), KEYS)
    last[TEXT] = last[TEXT].fillna("").astype(str)
    return {tuple(row[k] for k in KEYS): row for row in last.to_dict("records")}


def add_ratings(props, ratings):
    """Give each prop on the page its last rating, if it was made from the numbers shown."""
    result = []
    for prop in props:
        rating = ratings.get((prop.game_id, prop.player_id, prop.market))
        if rating is None or not fits(rating, prop.projection, prop.line):
            result.append(prop)
            continue
        rated = not rating["skip"]
        result.append(replace(
            prop, rating=rating, skip=rating["skip"], stars=float(rating["stars"]) if rated else 0.0,
            side=rating["side"] if rated else "", chance=float(rating["chance"]) if rated else 0.0,
        ))  # fmt: skip
    return result


def fits(rating, projection, line):
    """Whether a rating was made from the projection and line the page shows."""
    same_line = pd.isna(rating["line"]) if line is None else rating["line"] == line
    return rating["projection"] == projection and bool(same_line)
