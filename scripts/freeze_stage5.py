"""Save the model chosen in stage 5, with its weights from 2016-2022.

The weights were already learned by compare_stage5, so nothing is fitted here.
Run from the project folder: python -m scripts.freeze_stage5
"""

import json

from scripts.compare_stage5 import LOGISTIC, OUTPUTS


def main():
    results = json.loads((OUTPUTS / "stage5_results.json").read_text())
    if results["chosen_model"] != LOGISTIC:
        raise ValueError("This script only knows how to freeze model (a).")
    model = {
        "version": "logistic-all-v1",
        "trained_on": "2016-2022",
        "inputs": {
            name: {
                "weight": values["weight_per_typical_change"],
                "typical_change": values["typical_change"],
            }
            for name, values in results["logistic_weights_2016_2022"].items()
        },
    }
    (OUTPUTS / "final_model.json").write_text(json.dumps(model, indent=2) + "\n")
    print("Saved outputs/final_model.json")


if __name__ == "__main__":
    main()
