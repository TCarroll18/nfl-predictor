"""Stage 16: fit the version that passed on 2017-2022 and freeze it.

Only the stats that passed get one. It is the stage 14 version, with the same settings and pull,
plus whether a receiver is in his first two seasons.

Run once from the project folder, after compare_prop_experience:
    python -m scripts.freeze_prop_experience
"""

import json

from scripts.compare_prop_experience import (
    OUTPUTS,
    RESULTS,
    SAVED,
    STAGE14,
    STATS,
    build_young_table,
    keep_players,
    load_inputs,
    load_rookie_seasons,
    prepare,
)
from scripts.freeze_prop_volume import FROZEN as BEFORE
from src.prop_models import Settings, fit_market
from src.prop_volume import EXPERIENCE_INPUTS, average_shares, idea_inputs

FROZEN = OUTPUTS / "stage16_models.json"
VERSION = "props-v3"


def freeze(rows, market, settings, kept, pull):
    rows = keep_players(rows, market)
    rows = prepare(rows, market, settings.pull, rows["season"] > 0)
    extra = [pair for idea in kept for pair in idea_inputs(idea, market)] + EXPERIENCE_INPUTS
    model = fit_market(rows, market, settings, extra=extra, volume_penalty=pull)
    return model | {"share_averages": average_shares(rows, market.volume), "volume_pull": pull}


def main():
    results, chosen, stage14, before = [
        json.loads(path.read_text()) for path in (SAVED, RESULTS, STAGE14, BEFORE)
    ]
    inputs, rookies, models = load_inputs(), load_rookie_seasons(), {}
    for market in STATS:
        if not results[market.name]["passed"]:
            continue
        settings = Settings(**chosen[market.name]["final_settings"])
        rows = build_young_table(*inputs, rookies, settings.share_weight)
        pull = before["models"][market.name]["volume_pull"]
        models[market.name] = freeze(rows, market, settings, stage14[market.name]["kept"], pull)
        print(f"{market.label}: {settings}, pull on volume {pull}")
    frozen = {"version": VERSION, "trained_on": "2017-2022", "models": models}
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")


if __name__ == "__main__":
    main()
