"""Record when an automatic run finished with no problems, for the dashboard.

The workflow runs this only if every earlier step worked.

Run from the project folder: python -m scripts.save_last_run
"""

import json
from pathlib import Path

from scripts.predict_live import utc_now
from src.live import format_utc

LAST_RUN = Path("predictions/last_run.json")


def main():
    LAST_RUN.write_text(json.dumps({"finished_at_utc": format_utc(utc_now())}) + "\n")
    print(f"Saved the time to {LAST_RUN}.")


if __name__ == "__main__":
    main()
