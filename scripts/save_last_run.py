"""Record when an automatic run finished with no problems, for the dashboard.

The workflow runs this only if every earlier step worked. It also keeps when the
injury and QB data was downloaded. A run that didn't need that data, such as one in
the offseason, leaves the earlier times in place.

Run from the project folder: python -m scripts.save_last_run
"""

import json
from pathlib import Path

from scripts.predict_live import DATA_CHECK, utc_now
from src.live import format_utc

LAST_RUN = Path("predictions/last_run.json")


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def main():
    times = read_json(LAST_RUN) | read_json(DATA_CHECK)
    times["finished_at_utc"] = format_utc(utc_now())
    LAST_RUN.write_text(json.dumps(times, indent=1) + "\n")
    print(f"Saved the time to {LAST_RUN}.")


if __name__ == "__main__":
    main()
