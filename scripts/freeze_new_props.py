"""Freeze the stage 19 props that passed, learned on 2017-2022 with the final settings.

Run once from the project folder: python -m scripts.freeze_new_props
"""

import json

from scripts.compare_new_props import RESULTS, build_with_results, load_new
from scripts.compare_stage5 import OUTPUTS
from src.prop_models import Settings
from src.prop_new import STATS, fit_stat

FROZEN = OUTPUTS / "stage19_models.json"


def main():
    results, data = json.loads(RESULTS.read_text()), load_new()
    models, tables = {}, {}
    for stat in STATS:
        if not results[stat.name]["passed"]:
            continue
        settings = Settings(**results[stat.name]["final_settings"])
        if settings.share_weight not in tables:
            tables[settings.share_weight] = build_with_results(*data, settings.share_weight)
        table = tables[settings.share_weight]
        table = table[table["position"].isin(stat.market.positions)]
        models[stat.name] = fit_stat(table, stat, settings)
    frozen = {"version": "props-new-v1", "trained_on": "2017-2022", "models": models}
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")
    print(f"Froze {', '.join(models)}")


if __name__ == "__main__":
    main()
