"""Freeze the stage 18 total, with the weights learned on 2016-2022 when the test ran.

Stage 18 FAILED its rule. The owner chose to use it live anyway, on December 26, 2026. This
copies the numbers from the test's results, so nothing is learned again.
Run once from the project folder: python -m scripts.freeze_stage18
"""

import json
from pathlib import Path

import pandas as pd

from scripts.compare_stage18 import PREDICTIONS, RESULTS
from scripts.freeze_stage12 import LIKELY

FROZEN = Path("outputs/stage18_total.json")


def main():
    results, table = json.loads(RESULTS.read_text()), pd.read_csv(PREDICTIONS)
    misses = (table["total_together"] - table["total"]).abs()
    frozen = {
        "version": "total-v3",
        "passed_its_rule": results["rule"]["passed"],
        "used_because": "Owner's decision on December 26, 2026, after it failed its rule",
        # To switch back to the previous total, set this to false.
        "in_use": True,
        "trained_on": "2016-2022",
        "likely_range": round(float(misses.quantile(LIKELY)), 4),
        "adjustment": results["versions"]["together"]["points"],
    }
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")
    print(FROZEN.read_text())


if __name__ == "__main__":
    main()
