"""Stage 17: freeze the Role Score, and the versions that use it, for the stats that passed.

The score's weights come from 2013-2017. The rest is learned on 2017-2022, with the same settings
and pull as before.

Run once from the project folder, after compare_prop_role:
    python -m scripts.freeze_prop_role
"""

import json

from scripts.compare_prop_experience import STAGE14, STATS, keep_players, prepare
from scripts.compare_prop_role import SAVED, build_everything
from scripts.compare_props import OUTPUTS, RESULTS
from scripts.freeze_prop_volume import FROZEN as VOLUME
from src.prop_models import Settings, fit_market
from src.prop_volume import EXPERIENCE_INPUTS, average_shares, idea_inputs

FROZEN = OUTPUTS / "stage17_models.json"
VERSION = "props-v4"


def freeze(rows, market, settings, extra, pull):
    rows = keep_players(rows.assign(role_score=rows["role_A"]), market)
    rows = prepare(rows, market, settings.pull, rows["season"] > 0)
    model = fit_market(
        rows, market, settings, extra=[*extra, ("share", "role_score")], volume_penalty=pull
    )
    return model | {"share_averages": average_shares(rows, market.volume), "volume_pull": pull}


def main():
    results, chosen, stage14, volume = [
        json.loads(path.read_text()) for path in (SAVED, RESULTS, STAGE14, VOLUME)
    ]
    if any(r.get("B", {}).get("passed") for r in results.values()):
        raise ValueError("Part B passed, but this code only freezes Part A.")
    tables, _, scores = build_everything()
    models = {}
    for market in STATS:
        if not results[market.name]["A"]["passed"]:
            continue
        extra = [pair for idea in stage14[market.name]["kept"] for pair in idea_inputs(idea, market)]
        if market.name == "receiving_yards":
            extra += EXPERIENCE_INPUTS
        settings = Settings(**chosen[market.name]["final_settings"])
        pull = volume["models"][market.name]["volume_pull"]
        models[market.name] = freeze(tables[settings.share_weight], market, settings, extra, pull)
        print(f"{market.label}: {settings}, pull on volume {pull}")
    frozen = {"version": VERSION, "trained_on": "2017-2022", "score_trained_on": "2013-2017",
              "role_score": scores["A"][1], "models": models}  # fmt: skip
    FROZEN.write_text(json.dumps(frozen, indent=1) + "\n")


if __name__ == "__main__":
    main()
