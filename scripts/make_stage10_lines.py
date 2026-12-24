"""Save our own margin and total for 2017-2022, for stage 10 to use as inputs.

Each season comes from models that only saw earlier seasons. 2018-2022 were saved in
stage 8 and are copied. 2017 is made here with the same stage 8 code, from 2016 only.
No existing model or file is changed.

Run once from the project folder: python -m scripts.make_stage10_lines
"""

import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.compare_stage8 import PREDICTIONS, build_tables, predict_total_season
from src.candidates import fit_logistic
from src.scores import SETTINGS, fit_margin, predict_margin

SAVED = OUTPUTS / "stage10_game_lines.csv"
COLUMNS = ["game_id", "season", "home_margin", "total"]
FIRST_SEASON = 2017


def predict_first_season(tables):
    """There is no earlier season to choose the total's settings on, so use the
    most cautious ones, which come first."""
    setting = SETTINGS[0]
    table = tables[setting.update_weight]
    training, test = table[table["season"] < FIRST_SEASON], table[table["season"] == FIRST_SEASON]
    win_model = fit_logistic(training)
    points = fit_margin(win_model(training), training["margin"])
    return test.assign(
        home_margin=predict_margin(win_model(test), points),
        total=predict_total_season(tables, setting, FIRST_SEASON),
    )[COLUMNS]


def main():
    _, tables = build_tables(FIRST_SEASON)
    later = pd.read_csv(PREDICTIONS)[["game_id", "season", "margin_model", "total_model"]]
    later.columns = COLUMNS
    lines = pd.concat([predict_first_season(tables), later], ignore_index=True)
    if lines.isna().any().any() or lines["game_id"].duplicated().any():
        raise ValueError("Some games have no line, or two.")
    lines.round(4).to_csv(SAVED, index=False)
    print(lines.groupby("season")[["home_margin", "total"]].agg(["size", "mean", "std"]).round(2))


if __name__ == "__main__":
    main()
