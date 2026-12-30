"""Lock the star ratings' ranges, learned from all of 2018-2022.

Each stat uses the version chosen by the test. The owner saw that test first, and kept every range
and star cutoff as it was (outputs/star_rules.md, section 7).

Run once from the project folder: python -m scripts.freeze_stars
"""

import json

from scripts.compare_stars import SAVED, rebuild_all
from src.star_ranges import ALL_STATS, A, find_inputs, fit_leaning, fit_shared
from src.stars import RANGES, VERSION


def freeze(rows, stat, version):
    if version == A:
        return fit_shared(rows["projection"], rows["actual"])
    return fit_leaning(rows["projection"], rows["actual"], find_inputs(rows, stat))


def main():
    results, tables = json.loads(SAVED.read_text()), rebuild_all()
    models = {stat.name: freeze(tables[stat.name], stat, results[stat.name]["used"]) for stat in ALL_STATS}
    saved = {"version": VERSION, "learned_from": "2018-2022", "rules": "outputs/star_rules.md", "models": models}
    RANGES.write_text(json.dumps(saved, indent=1) + "\n")
    print("Locked:", ", ".join(f"{name} {model['version']}" for name, model in models.items()))


if __name__ == "__main__":
    main()
