"""Write the settings and weights used for live predictions to one file.

Everything comes from seasons before 2023. The weights were already learned in
stages 3 and 4, so this only gathers them. The one number it calculates is the
starting value for new QBs, which uses 2015-2017.

Run once from the project folder: python -m scripts.freeze_live_settings
"""

import json

from scripts.tune_stage3 import OUTPUTS, QB_OPTIONS, reject_test_seasons
from scripts.tune_stage4 import QB_INPUT
from src.data import load_games
from src.qb import (
    FIRST_HISTORY_SEASON,
    find_starting_value,
    load_qb_plays,
    summarize_qb_games,
)

LAST_SEASON = 2022
CHALLENGER = "best A + best B"  # the stage 4 name for the challenger


def read(name):
    return json.loads((OUTPUTS / name).read_text())


def main():
    history = load_games(list(range(FIRST_HISTORY_SEASON, LAST_SEASON + 1)))
    reject_test_seasons(history)
    qb_games = summarize_qb_games(
        load_qb_plays(range(FIRST_HISTORY_SEASON, LAST_SEASON + 1))
    )

    stage3 = read("stage3_results.json")
    qb_model = stage3["best_candidates"][stage3["winner"]]
    candidates = {c["name"]: c for c in read("stage4_results.json")["candidates"]}
    weights = candidates[CHALLENGER]["weights"]

    def challenger_input(name):
        return {
            "weight": weights[name]["weight_per_typical_change"],
            "typical_change": weights[name]["typical_change"],
        }

    settings = {
        "trained_on": f"2016-{LAST_SEASON}",
        "default": {
            "version": "elo-qb-v1",
            "elo": read("elo_settings.json"),
            # The first value of each option is the stage 3 winner, qb_change_1.
            "qb": {name: values[0] for name, values in QB_OPTIONS.items()},
            "qb_starting_value": float(find_starting_value(history, qb_games)),
            "qb_weight": qb_model["weights"][f"2016-{LAST_SEASON}"][QB_INPUT],
        },
        "challenger": {
            "version": "elo-qb-missing-run-v1",
            "window": 16,
            "regulars_only": True,
            "matchup_update_weight": 0.06,
            "inputs": {
                "missing_total_total": challenger_input(
                    "missing_total_total (regulars, last 16)"
                ),
                "matchup_run_success": challenger_input(
                    "matchup_run_success (weight 0.06)"
                ),
            },
        },
    }
    (OUTPUTS / "live_settings.json").write_text(json.dumps(settings, indent=2) + "\n")
    print("Saved outputs/live_settings.json")


if __name__ == "__main__":
    main()
