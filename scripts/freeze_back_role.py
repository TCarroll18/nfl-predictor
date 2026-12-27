"""Stage 23: freeze the running backs' Role Score, and the rushing yards version that uses it.

The score's weights come from 2013-2017. The rest is learned on 2017-2022, with the same
settings as before.

Run once from the project folder, after compare_back_role:
    python -m scripts.freeze_back_role
"""

import json

from scripts.compare_back_role import EXTRA, SAVED, build_everything
from scripts.compare_props import OUTPUTS, RESULTS
from scripts.compare_stage20 import RUSHING
from src.prop_models import Settings, fit_market

FROZEN = OUTPUTS / "stage23_models.json"
VERSION = "props-v5"


def main():
    if not json.loads(SAVED.read_text())["passed"]:
        raise ValueError("It didn't pass, so there is nothing to freeze.")
    settings = Settings(**json.loads(RESULTS.read_text())["rushing_yards"]["final_settings"])
    tables, _, scores = build_everything()
    model = fit_market(tables[settings.share_weight], RUSHING, settings, extra=EXTRA)
    frozen = {"version": VERSION, "trained_on": "2017-2022", "score_trained_on": "2013-2017",
              "back_score": scores[1], "models": {RUSHING.name: model}}  # fmt: skip
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")
    print(f"Froze {RUSHING.label} in {FROZEN}, with {settings}.")


if __name__ == "__main__":
    main()
