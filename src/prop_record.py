"""Grade the player projections of finished games, for the Track record page.

It only measures projections already logged. Nothing is projected or chosen here, and no
model is changed because of it. The results come from `scripts/save_prop_results.py`.
"""

from pathlib import Path

import pandas as pd

from src.corners import VERSION as BOOSTED
from src.evaluate import moneyline_to_probability
from src.lines import find_result, find_share
from src.live_props import ACTIVE, EXPANDED, last_rows
from src.prop_cards import MINUSES, PLUSES, last_saved_lines, most_common_lines
from src.prop_models import bootstrap_games
from src.prop_new import MEASURED
from src.prop_new_live import NEW_FIRST_DAY, lines_for_new
from src.prop_reasons import MINUS, NEUTRAL, PLUS, label_matchup, reasons_for
from src.props import clean_player_games
from src.top_receiver import VERSION as ADJUSTED

RESULTS = Path("predictions/prop_results.json")
FIRST_DAY = "2026-12-24"  # Eastern time. Earlier games belong to the one-time test.

# Set on December 24, 2026, before any result. They are about 20% and 40% of each number's
# usual miss on 2018-2022, the same scale as 2 and 4 points are for the spread.
GAP_CUTOFFS = {
    "rushing_yards": (5, 10),
    "receiving_yards": (5, 10),
    "receptions": (0.4, 0.8),
    "passing_yards": (12, 24),
}
OFFICIAL = list(GAP_CUTOFFS)  # the stats saved for each player
# Set on December 26, 2026, before any result, on the same scale.
GAP_CUTOFFS |= {
    "rb_receptions": (0.3, 0.6),
    "rb_receiving_yards": (3, 6),
    "qb_rushing_yards": (2, 4),
}
SMALL, MEDIUM, LARGE = GAP_SIZES = ["Small", "Medium", "Large"]
MATCHUPS = [PLUS, NEUTRAL, MINUS]

PLAYED, DID_NOT_PLAY, WAITING = "played", "didn't play", "waiting"
COLUMNS = ["game_id", "kickoff_utc", "player", "team", "opponent", "market", "group", "status",
           "ours", "last8", "line", "actual", "result", "gap", "matchup", "break_even"]  # fmt: skip


# --- What really happened ------------------------------------------------------


def games_to_grade(log, first_day=FIRST_DAY):
    """Keep the projections for games from the first graded day on, Eastern time."""
    kickoff = pd.to_datetime(log["kickoff_utc"], utc=True).dt.tz_convert("America/New_York")
    return log[kickoff >= pd.Timestamp(first_day, tz="America/New_York")]


def find_results(log, final_games, stats, snaps, players):
    """Return {game: {player: his numbers, or None if he didn't play}}.

    A game waits until it is final and both teams have stats and snap counts, so a player
    without stats is never called absent too early. "Played" means the same as in stage 10:
    a snap on offense, or a pass for a QB.
    """
    ready = set(final_games)
    for table in [stats, snaps]:
        teams = table.groupby("game_id")["team"].nunique()
        ready &= set(teams[teams == 2].index)
    logged = log[log["game_id"].isin(ready)].drop_duplicates(["game_id", "player_id"])
    if logged.empty:
        return {}
    stats, snaps = (table[table["game_id"].isin(ready)] for table in [stats, snaps])
    played = clean_player_games(stats, snaps, players)
    played = set(zip(played["game_id"], played["player_id"]))
    numbers = stats.set_index(["game_id", "player_id"])[OFFICIAL].fillna(0).astype(int)
    numbers = numbers.to_dict("index")
    # Snap counts use another ID. Without it, we can't tell whether he played.
    has_snap_id = set(players.dropna(subset=["pfr_id"])["gsis_id"])

    results = {}
    for row in logged.itertuples():
        key = (row.game_id, row.player_id)
        game = results.setdefault(row.game_id, {})
        if key in played:
            game[row.player_id] = numbers.get(key, dict.fromkeys(OFFICIAL, 0))
        elif row.position == "QB" or row.player_id in has_snap_id:
            game[row.player_id] = None
    return results


def merge_results(saved, new):
    """New numbers replace old ones, so corrections count. A gap in the data erases nothing."""
    return saved | {game: saved.get(game, {}) | players for game, players in new.items()}


# --- One projection --------------------------------------------------------------


def find_gap_size(ours, line, market):
    """How far we were from the line. A gap exactly on either cutoff is Medium."""
    if pd.isna(line):
        return ""
    low, high = GAP_CUTOFFS[market]
    gap = round(abs(ours - line), 6)  # so 0.4 isn't stored as 0.4000000001
    return SMALL if gap < low else MEDIUM if gap <= high else LARGE


def group_matchup(label):
    """Strong plus counts as Plus, and Strong minus as Minus."""
    return PLUS if label in PLUSES else MINUS if label in MINUSES else label


def find_break_evens(lines, common):
    """Return {(game, player, market): (over, under)}, the break-even rates at the line.

    Each is the average over the books that have that line. A missing price is left out.
    """
    lines = last_saved_lines(lines)
    keys = list(zip(lines["game_id"], lines["player_id"], lines["market"]))
    at_line = [common[key][0] == line for key, line in zip(keys, lines["line"])]
    rates = pd.DataFrame(
        {
            "key": keys,
            "over": moneyline_to_probability(lines["over_price"].astype(float)),
            "under": moneyline_to_probability(lines["under_price"].astype(float)),
        }
    )[at_line]
    means = rates.groupby("key")[["over", "under"]].mean()
    return {key: (row.over, row.under) for key, row in zip(means.index, means.itertuples())}


def grade_props(log, results, lines, details, cutoffs):
    """Return a row for each projection in a finished game.

    The last projection and the last line before kickoff count. A player who dropped out of
    the log before kickoff is left out. `lines` is None if they couldn't be loaded.
    """
    log = games_to_grade(log)
    last = last_rows(log, ["game_id", "player_id", "market"])
    last = last[(last["status"] == ACTIVE) & last["game_id"].isin(results)]
    common = {} if lines is None else most_common_lines(lines)
    break_evens = find_break_evens(lines, common) if common else {}
    rows = []
    for row in last.to_dict("records"):
        market, key = row["market"], (row["game_id"], row["player_id"], row["market"])
        players = results[row["game_id"]]
        status = WAITING if row["player_id"] not in players else PLAYED
        if status == PLAYED and players[row["player_id"]] is None:
            status = DID_NOT_PLAY
        actual = players[row["player_id"]][MEASURED.get(market, market)] if status == PLAYED else None
        ours, line = row["projection"], common.get(key, (None,))[0]
        result = find_result(ours, line, actual) if status == PLAYED else ""
        over, under = break_evens.get(key, (None, None))
        reasons = reasons_for(details, row)
        label = label_matchup(reasons["opponent_share"], cutoffs[market]) if reasons else ""
        rows.append(
            (row["game_id"], row["kickoff_utc"], row["player"], row["team"], row["opponent"],
             market, row["group"], status, ours, row["last8_average"], line, actual, result,
             find_gap_size(ours, line, market), group_matchup(label),
             (over if ours > line else under) if result else None)
        )  # fmt: skip
    table = pd.DataFrame(rows, columns=COLUMNS)
    numbers = ["ours", "last8", "line", "actual", "break_even"]
    return table.astype(dict.fromkeys(numbers, float))


def compare_adjustments(log, unboosted, unadjusted, results):
    """The average misses with and without each adjustment, on the adjusted props of players who played.

    A line isn't needed. Returns {"corners" or "top_out": (player games, {stat: its props and both
    misses})}. If both apply to a player, each one is judged as if it were the only one.
    """
    keys, found = ["game_id", "player_id", "market"], {"corners": (0, {}), "top_out": (0, {})}
    if log is None:
        return found
    rows = last_rows(log, keys)
    rows = rows[rows["status"] == ACTIVE]
    for name, table in {"unboosted": unboosted, "unadjusted": unadjusted}.items():
        if table is None:
            rows = rows.assign(**{name: float("nan")})
            continue
        table = last_rows(table, keys)
        table = table[table["status"] == ACTIVE].set_index(keys)["projection"]
        rows = rows.join(table.rename(name), on=keys)
    numbers = [results.get(game, {}).get(player) for game, player in zip(rows["game_id"], rows["player_id"])]
    actual = [his[market] if his else None for his, market in zip(numbers, rows["market"].replace(MEASURED))]
    rows = rows.assign(actual=pd.Series(actual, index=rows.index, dtype=float)).dropna(subset=["actual"])
    boosted = rows[rows["version"].isin([BOOSTED, ADJUSTED])]
    adjusted = rows[rows["version"] == ADJUSTED]
    adjusted = adjusted.assign(alone=adjusted["unboosted"].fillna(adjusted["projection"]))
    for name, some, with_it, without in [("corners", boosted, "projection", "unboosted"),
                                         ("top_out", adjusted, "alone", "unadjusted")]:  # fmt: skip
        some = some.dropna(subset=[without])
        stats = {
            market: {"props": len(its), "with": float((its[with_it] - its["actual"]).abs().mean()),
                     "without": float((its[without] - its["actual"]).abs().mean())}
            for market, its in some.groupby("market")
        }  # fmt: skip
        found[name] = (len(some.drop_duplicates(["game_id", "player_id"])), stats)
    return found


def grade_new_props(log, results, lines, details, cutoffs):
    """Grade the stage 19 stats by the same rules, for games from their own first day on."""
    lines = None if lines is None else lines_for_new(last_saved_lines(lines))
    return grade_props(games_to_grade(log, NEW_FIRST_DAY), results, lines, details, cutoffs)


# --- Many projections --------------------------------------------------------------


def average_misses(rows):
    """Our average miss, the last-8 average's and the line's, on the same players."""
    lined = rows[rows["status"] == PLAYED].dropna(subset=["line"])
    misses = {
        name: float((lined[name] - lined["actual"]).abs().mean()) if len(lined) else None
        for name in ["ours", "last8", "line"]
    }
    return {"results": len(lined), "games": lined["game_id"].nunique()} | misses


def count_sides(rows):
    """How often the result landed on our side of the line, with its 95% range.

    Pushes, and projections exactly on the line, are left out of the percentage. The range
    draws whole games, because players in the same game are linked. With few games that can
    look far too certain, so it is never narrower than the usual range.
    """
    decided = rows[rows["result"].isin(["win", "loss"])]
    won = decided["result"] == "win"
    share = find_share(int(won.sum()), int((~won).sum()))
    if len(decided):
        low, high = bootstrap_games(won, decided["game_id"])
        share |= {"low": min(low, share["low"]), "high": max(high, share["high"])}
    prices = decided["break_even"].dropna()
    return share | {
        "wins": int(won.sum()),
        "losses": int((~won).sum()),
        "pushes": int((rows["result"] == "push").sum()),
        "on_the_line": int(((rows["status"] == PLAYED) & (rows["ours"] == rows["line"])).sum()),
        "results": share["games"],
        "games": decided["game_id"].nunique(),
        "break_even": float(prices.mean()) if len(prices) else None,
    }


def summarize_all_props(rows):
    """Every stat added up: the main group, then expanded roles, which never join it."""
    is_expanded = rows["group"] == EXPANDED
    return {"main": count_sides(rows[~is_expanded]), "expanded": count_sides(rows[is_expanded])}


def summarize_props(rows, market):
    """Everything the page shows for one stat. Expanded roles never join the main numbers."""
    rows = rows[rows["market"] == market]
    main, expanded = rows[rows["group"] != EXPANDED], rows[rows["group"] == EXPANDED]
    return {
        "miss": average_misses(main),
        "sides": count_sides(main),
        "by_gap": {size: count_sides(main[main["gap"] == size]) for size in GAP_SIZES},
        "by_matchup": {name: count_sides(main[main["matchup"] == name]) for name in MATCHUPS},
        "no_label": count_sides(main[main["matchup"] == ""]),
        "no_line": int(((main["status"] == PLAYED) & main["line"].isna()).sum()),
        "did_not_play": int((main["status"] == DID_NOT_PLAY).sum()),
        "expanded": {"miss": average_misses(expanded), "sides": count_sides(expanded)},
    }
