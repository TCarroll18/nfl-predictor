"""Stage 14: fit the version that passed on 2017-2022 and freeze it.

Only the stats that passed get one. The settings are stage 10's, with the ideas that were kept and
the pull that had the lowest average miss in volume on 2018-2022. Rushing and passing yards, and
the player-based game total, keep the stage 10 version.

Run once from the project folder, after compare_prop_volume:
    python -m scripts.freeze_prop_volume
"""

import json

import numpy as np

from scripts.compare_prop_volume import (
    PENALTIES,
    SAVED,
    build_table,
    load_inputs,
    misses,
    predict_season,
)
from scripts.compare_props import OUTPUTS, RESULTS, TEST_YEARS
from src.prop_models import MARKETS, Settings, expanded_group, fit_market, main_group
from src.prop_volume import LESS_PULL, QUALITY, add_inputs, average_shares, idea_inputs

FROZEN = OUTPUTS / "stage14_models.json"
VERSION = "props-v2"


def choose_pull(tables, market, chosen):
    """The pull with the lowest average miss in volume over all the test seasons."""
    averages = [
        np.concatenate(
            [
                misses(predict_season(tables, market, Settings(**chosen[str(s)]), [LESS_PULL], s, pull), market)[0]
                for s in TEST_YEARS
            ]
        ).mean()
        for pull in PENALTIES
    ]  # fmt: skip
    return PENALTIES[int(np.argmin(averages))]


def freeze(rows, market, settings, kept, pull):
    if QUALITY in kept:
        raise ValueError("Quality of chances was kept, but this code doesn't freeze it.")
    rows = rows[rows["position"].isin(market.positions)]
    rows = rows[main_group(rows, market) | expanded_group(rows, market)]
    rows = add_inputs(rows, market, settings.pull, rows["season"] > 0)
    extra = [pair for idea in kept for pair in idea_inputs(idea, market)]
    model = fit_market(rows, market, settings, extra=extra, volume_penalty=pull)
    return model | {"share_averages": average_shares(rows, market.volume), "volume_pull": pull}


def main():
    results, phase_b = json.loads(SAVED.read_text()), json.loads(RESULTS.read_text())
    inputs = load_inputs()
    markets = [market for market in MARKETS if results[market.name]["passed"]]
    used = {phase_b[m.name]["final_settings"]["share_weight"] for m in markets}
    used |= {s["share_weight"] for m in markets for s in phase_b[m.name]["settings_used"].values()}
    tables = {weight: build_table(*inputs, weight) for weight in sorted(used)}
    models = {}
    for market in markets:
        settings = Settings(**phase_b[market.name]["final_settings"])
        pull = choose_pull(tables, market, phase_b[market.name]["settings_used"])
        rows, kept = tables[settings.share_weight], results[market.name]["kept"]
        models[market.name] = freeze(rows, market, settings, kept, pull)
        print(f"{market.label}: {settings}, pull on volume {pull}, {', '.join(kept)}")
    frozen = {"version": VERSION, "trained_on": "2017-2022", "models": models}
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")


if __name__ == "__main__":
    main()
