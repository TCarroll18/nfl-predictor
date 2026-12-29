"""Show a player projection set by hand, from hand_projections.csv, for one week.

Only the Player props page reads this. The model's own number is still the one that is logged,
graded and used by Quick picks. A row with a mistake is ignored, so it can't break the page.
"""

from dataclasses import replace

import pandas as pd

HAND_FILE = "hand_projections.csv"
COLUMNS = ["season", "week", "team", "player", "market", "projection", "reason"]


def read_hand(table, season, week):
    """Return {(team, player, market): (number, reason)} for one week."""
    if table is None or list(table.columns) != COLUMNS:
        return {}
    numbers = pd.to_numeric(table["projection"], errors="coerce")
    good = numbers.between(0, 600) & table["reason"].notna()
    rows = table[good & (table["season"] == season) & (table["week"] == week)]
    return {
        (row["team"], row["player"], row["market"]): (float(row["projection"]), str(row["reason"]))
        for row in rows.to_dict("records")
    }


def add_hand(props, hand):
    """Add the hand-set numbers to {game: its props}, and put each game's largest first."""
    result = {}
    for game, players in props.items():
        changed = []
        for prop in players:
            number, reason = hand.get((prop.team, prop.player, prop.market), (None, ""))
            changed.append(replace(prop, hand=number, hand_reason=reason))
        result[game] = sorted(changed, key=lambda prop: (prop.is_hidden, -prop.shown))
    return result
