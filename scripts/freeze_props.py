"""Stage 10: fit the final projections on 2017-2022 and freeze them.

It uses the markets that passed, the settings phase B chose on 2018-2022, and the
matchup ideas phase C kept. The second version, without our spread and total, is only
for the player-based game total.

Run once from the project folder: python -m scripts.freeze_props
"""

import json

from scripts.compare_prop_matchups import SAVED as MATCHUPS
from scripts.compare_props import OUTPUTS, RESULTS, build_tables, load_everything
from src.prop_models import MARKETS, Settings, fit_market

FROZEN = OUTPUTS / "stage10_models.json"
VERSION = "props-v1"


def freeze(tables, phase_b, phase_c):
    models = {"version": VERSION, "trained_on": "2017-2022", "with_lines": {}, "without_lines": {}}
    models["failed"] = [m.name for m in MARKETS if not phase_b[m.name]["passed"]]
    for market in MARKETS:
        if phase_b[market.name]["passed"] and phase_c[market.name]["kept"]:
            raise ValueError("A matchup idea was kept, but this code doesn't freeze any.")
        settings = Settings(**phase_b[market.name]["final_settings"])
        rows = tables[settings.share_weight]
        if phase_b[market.name]["passed"]:
            models["with_lines"][market.name] = fit_market(rows, market, settings)
        models["without_lines"][market.name] = fit_market(rows, market, settings, use_lines=False)
    return models


def main():
    phase_b, phase_c = json.loads(RESULTS.read_text()), json.loads(MATCHUPS.read_text())
    models = freeze(build_tables(load_everything()), phase_b, phase_c)
    FROZEN.write_text(json.dumps(models, indent=1) + "\n")
    print(f"Froze {', '.join(models['with_lines'])} in {FROZEN}.")


if __name__ == "__main__":
    main()
