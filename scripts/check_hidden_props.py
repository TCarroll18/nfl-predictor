"""Grade the numbers hidden as "Not enough history", which the site never counts.

It also compares expanded role receivers by recent targets, to check the cutoff after the season.
It saves nothing, and prints totals only. Lines are optional, and must stay private.

Run from the project folder:
    python -m scripts.check_hidden_props
    python -m scripts.check_hidden_props <private lines csv>
"""

import json
import sys

import pandas as pd

from src.live_props import PROPS_LOG, last_rows
from src.prop_reasons import CUTOFFS, DETAILS
from src.prop_record import PLAYED, RESULTS, count_sides, grade_props
from src.thin_history import HIDDEN_LOG, KEYS, STATS, find_hidden, split_hidden

BANDS = [(0, 8), (8, 16), (16, 1000)]  # targets in his last 8 games


def compare(rows):
    """Our average miss beside the last-8 average's, for everyone who played."""
    miss = (rows["ours"] - rows["actual"]).abs().mean()
    return f"{len(rows)} graded, our average miss {miss:.2f}, last-8 average's {(rows['last8'] - rows['actual']).abs().mean():.2f}"


def report(log, choices, results, lines, details, cutoffs):
    """Return the lines to print."""
    text, hidden = [], split_hidden(log, find_hidden(choices))[1]
    rows = grade_props(hidden, results, lines, details, cutoffs)
    for market in STATS:
        some = rows[(rows["market"] == market) & (rows["status"] == PLAYED)]
        text.append(f"Hidden, {market}: {compare(some) if len(some) else 'none graded yet'}")
        if lines is not None:
            sides = count_sides(some)
            text.append(f"  Our side of the line: {sides['wins']}-{sides['losses']}-{sides['pushes']}")
    # Everyone with a saved choice, shown or hidden, by recent targets.
    last = last_rows(choices, KEYS).set_index(KEYS)["targets"]
    for low, high in BANDS:
        keys = set(last[(last >= low) & (last < high)].index)
        wanted = {key: "" for key in keys}
        rows = grade_props(split_hidden(log, wanted)[1], results, None, details, cutoffs)
        for market in STATS:
            some = rows[(rows["market"] == market) & (rows["status"] == PLAYED)]
            name = f"{low} or more" if high == 1000 else f"{low} to {high - 1}"
            text.append(f"{name} targets, {market}: {compare(some) if len(some) else 'none graded yet'}")
    return text


def main():
    if not HIDDEN_LOG.exists():
        sys.exit("No choices are saved yet.")
    lines = pd.read_csv(sys.argv[1]) if len(sys.argv) > 1 else None
    files = [json.loads(path.read_text()) for path in [RESULTS, DETAILS, CUTOFFS]]
    print("\n".join(report(pd.read_csv(PROPS_LOG), pd.read_csv(HIDDEN_LOG), files[0], lines, *files[1:])))


if __name__ == "__main__":
    main()
