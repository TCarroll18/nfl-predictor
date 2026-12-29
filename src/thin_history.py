"""Show "Not enough history" for expanded role receivers with too few recent targets.

This only changes what the pages show. The number is still logged, and graded in the background.
The definitions are fixed in outputs/not_enough_history_rules.md. The choice is saved before
kickoff in its own add-only log, and the last one saved counts.
"""

from pathlib import Path

import pandas as pd

from src.live import format_utc
from src.live_props import EXPANDED, last_rows
from src.prop_models import MARKETS, expanded_group

THIN = Path("outputs/not_enough_history.json")
HIDDEN_LOG = Path("predictions/props_hidden_log.csv")
STATS = ["receiving_yards", "receptions"]
KEYS = ["game_id", "player_id"]
COLUMNS = ["logged_at_utc", "kickoff_utc", "season", "week", "game_id", "team", "player_id", "player",
           "games", "targets", "hidden", "code_commit"]  # fmt: skip


# --- Choosing, before kickoff ---------------------------------------------------------


def find_choices(tables, models, settings):
    """Return a row for each expanded role receiver, with whether his number is hidden.

    `games` is how many of his last 8 games he has played, and `targets` his total in them.
    """
    found = []
    for market in MARKETS:
        if market.name not in STATS or market.name not in models:
            continue
        rows = tables[models[market.name]["share_weight"]]
        rows = rows[expanded_group(rows, market) & rows["position"].isin(settings["positions"])]
        games = rows["games"].clip(upper=settings["recent_games"]).astype(int)
        targets = (rows["last8_targets"] * games).round().astype(int)
        hidden = targets < games * settings["least_targets_a_game"]
        found.append(rows[[*KEYS, "team"]].assign(games=games, targets=targets, hidden=hidden))
    return pd.concat(found, ignore_index=True).drop_duplicates(KEYS)


def make_choice_rows(choices, names, log, upcoming, settings, code_commit, now):
    """Return a row for each new or changed choice, in games that haven't started."""
    first = pd.Timestamp(settings["first_day"], tz="America/New_York")
    games = upcoming[(upcoming["kickoff_utc"] >= first) & (upcoming["kickoff_utc"] > now)]
    games = games.set_index("game_id")
    rows = choices[choices["game_id"].isin(games.index)]
    if rows.empty:
        return pd.DataFrame(columns=COLUMNS)
    rows = rows.assign(
        logged_at_utc=format_utc(now),
        kickoff_utc=rows["game_id"].map(games["kickoff_utc"]).map(format_utc),
        season=rows["game_id"].map(games["season"]),
        week=rows["game_id"].map(games["week"]),
        player=rows["player_id"].map(names).fillna(rows["player_id"]),
        code_commit=code_commit,
    )[COLUMNS]
    if log is None:
        return rows
    state = ["games", "targets", "hidden"]
    known = {tuple(row[KEYS]): tuple(row[state]) for _, row in last_rows(log, KEYS).iterrows()}
    is_new = [known.get(tuple(row[KEYS])) != tuple(row[state]) for _, row in rows.iterrows()]
    return rows[pd.Series(is_new, index=rows.index, dtype=bool)]


# --- Using the saved choices -----------------------------------------------------------


def explain(games):
    """Why a number is hidden, in plain words."""
    if games == 1:
        reason = "No targets in his only game"
    else:
        last = "last " if games == 8 else ""
        reason = f"Fewer than {games} targets in his {last}{games} games"
    return f"{reason}, so we don’t have enough to go on."


def find_hidden(log):
    """Return {(game, player): why}, from the last choice saved before each kickoff."""
    if log is None:
        return {}
    last = last_rows(log, KEYS)
    last = last[last["hidden"].astype(bool)]
    return {(row.game_id, row.player_id): explain(row.games) for row in last.itertuples()}


def is_hidden(row, hidden):
    """Whether this projection is hidden. A player in the main group never is."""
    return (
        row["group"] == EXPANDED
        and row["market"] in STATS
        and (row["game_id"], row["player_id"]) in hidden
    )


def split_hidden(log, hidden):
    """Return (the log without hidden projections, only the hidden ones), whole history included."""
    if log is None or not hidden:
        return log, None if log is None else log.iloc[:0]
    keys = ["game_id", "player_id", "market"]
    last = last_rows(log, keys)
    out = {tuple(row[k] for k in keys) for row in last.to_dict("records") if is_hidden(row, hidden)}
    mask = pd.Series([key in out for key in zip(*(log[k] for k in keys))], index=log.index, dtype=bool)
    return log[~mask], log[mask]
