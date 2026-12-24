"""Freeze the stage 12 total: the adjustment learned on 2006-2022 when the test ran.

It copies the numbers from the test's results, so nothing is learned again.
Run once from the project folder: python -m scripts.freeze_stage12
"""

import json
from pathlib import Path

import pandas as pd

from scripts.compare_stage12 import PREDICTIONS, RESULTS

FROZEN = Path("outputs/stage12_total.json")
LIKELY = 0.80  # as in stage 8, the likely range should hold 8 games in 10


def main():
    results, table = json.loads(RESULTS.read_text()), pd.read_csv(PREDICTIONS)
    if not results["rule"]["passed"]:
        raise SystemExit("It didn't pass, so the stage 8 total stays.")
    misses = (table["total_together"] - table["total"]).abs()
    frozen = {
        "version": "total-v2",
        "trained_on": "2006-2022",
        "likely_range": round(float(misses.quantile(LIKELY)), 4),
        "adjustment": results["versions"]["together"]["points"],
    }
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")
    print(FROZEN.read_text())


if __name__ == "__main__":
    main()
