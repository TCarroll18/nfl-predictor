"""Stage 11: test player-value injuries against the chosen model, on 2018-2022.

The rule is in CLAUDE.md, and was written before any results. Each season is
predicted from earlier seasons only, with settings chosen from earlier seasons too.
Nothing after 2022 is loaded, and the chosen model isn't changed.

Run from the project folder: python -m scripts.compare_stage11
"""

import json

import numpy as np
import pandas as pd

from scripts.compare_stage5 import LAST_SEASON, OUTPUTS, SEASONS_NEEDED, TEST_YEARS
from scripts.save_stage6_predictions import CHOSEN, SAVED
from src.data import load_games
from src.evaluate import accuracy, bootstrap_range, games_to_score, home_wins, log_loss_per_game
from src.injury_model import INJURY_INPUTS, NEW_INPUT, fit_injury_model, fit_weights
from src.inputs import ALL_INPUTS, build_inputs
from src.player_values import SETTINGS, load_player_values
from src.players import FIRST_PLAYER_SEASON, load_statuses
from src.scores import fit_margin, predict_margin

RESULTS = OUTPUTS / "stage11_results.json"
REPORT = OUTPUTS / "stage11_report.md"
FIRST_CHECKED = 2017  # the first season with an earlier one to learn from
ORIGINAL, INJURY = "chosen model", "player-value injuries"
SINGLE = [setting for setting in SETTINGS if setting.clustered == 0]


def build_table():
    """Return every game from 2016 to 2022, and the new input for each setting."""
    games = build_inputs(LAST_SEASON)
    everything = load_all_games()
    statuses = load_statuses(range(FIRST_PLAYER_SEASON, LAST_SEASON + 1), everything)
    values = load_player_values(everything, statuses, LAST_SEASON)
    values.index = everything.loc[values.index, "game_id"]
    return games.reset_index(drop=True), values


def load_all_games():
    """Every game since 2015, because 2015 is needed as history."""
    return load_games(list(range(2015, LAST_SEASON + 1)))


def with_setting(games, values, setting):
    return games.assign(**{NEW_INPUT: games["game_id"].map(values[setting])})


def predict_season(games, season, inputs):
    """Return one season's win chances and margins, learned from earlier seasons."""
    training, test = games[games["season"] < season], games[games["season"] == season]
    model = fit_injury_model(training, inputs)
    margins = training["home_score"] - training["away_score"]
    points = fit_margin(model(training), margins)
    chance = pd.Series(model(test), index=test.index)
    return chance, predict_margin(chance, points)


def check_settings(games, values):
    """Return {setting: {season: the log loss of each scored game}}."""
    losses = {}
    for setting in SETTINGS:
        table = with_setting(games, values, setting)
        losses[setting] = {}
        for season in range(FIRST_CHECKED, LAST_SEASON + 1):
            chance, _ = predict_season(table, season, INJURY_INPUTS)
            scored = games_to_score(table[table["season"] == season])
            losses[setting][season] = log_loss_per_game(chance[scored.index], home_wins(scored))
    return losses


def choose_setting(losses, seasons, options=SETTINGS):
    """Return the setting with the lowest average log loss in `seasons`."""
    averages = [np.concatenate([losses[s][year] for year in seasons]).mean() for s in options]
    return options[int(np.argmin(averages))]  # the first one wins a tie


def predict_all(games, values, losses, options=SETTINGS):
    """Predict 2018-2022, choosing each season's setting from the ones before it."""
    seasons, chosen = [], {}
    for season in TEST_YEARS:
        setting = choose_setting(losses, range(FIRST_CHECKED, season), options)
        chosen[str(season)] = vars(setting)
        chance, margin = predict_season(
            with_setting(games, values, setting), season, INJURY_INPUTS
        )
        seasons.append(pd.DataFrame({"chance": chance, "margin": margin}))
    return pd.concat(seasons), chosen


def compare(gain, seasons):
    """Summarize a gain per game. Above zero means the new model is better."""
    low, high = bootstrap_range(gain)
    by_season = gain.groupby(seasons).mean()
    return {
        "gain": float(gain.mean()), "low": low, "high": high,
        "seasons_won": int((by_season > 0).sum()),
        "by_season": {str(season): float(value) for season, value in by_season.items()},
    }  # fmt: skip


def judge(log_loss, spread):
    """Apply the rule in CLAUDE.md, which was fixed before any results."""
    checks = {
        "lower_average_log_loss": log_loss["gain"] > 0,
        "wins_at_least_4_seasons": log_loss["seasons_won"] >= SEASONS_NEEDED,
        "spread_miss_no_worse": spread["gain"] >= 0,
    }
    return {
        **checks,
        "passed": all(checks.values()),
        # For information. Replacing the chosen model would need this as well.
        "range_excludes_zero": log_loss["low"] > 0,
    }


def check_original(games, original):
    """Stop unless the copy gives exactly the chosen model's saved numbers."""
    saved = pd.read_csv(SAVED).set_index("game_id")[CHOSEN]
    mine = original["chance"].set_axis(games.loc[original.index, "game_id"])
    if set(saved.index) != set(mine.index) or not (mine - saved).abs().max() < 1e-6:
        raise ValueError("The copy doesn't match the chosen model's saved win chances.")
    expected = json.loads((OUTPUTS / "stage8_results.json").read_text())
    expected = expected["margin"]["average_miss"]["model"]
    actual = games.loc[original.index, "home_score"] - games.loc[original.index, "away_score"]
    missed = (original["margin"] - actual).abs().mean()
    if not abs(missed - expected) < 1e-6:
        raise ValueError(f"The copy's spread miss is {missed}, not {expected}.")
    print(f"The copy matches the chosen model: average spread miss {missed:.3f}.")


def score(predictions, played):
    """Return each game's log loss, spread miss, and whether the pick was right."""
    scored = games_to_score(played)
    chance = predictions.loc[scored.index, "chance"]
    actual = played["home_score"] - played["away_score"]
    return {
        "log_loss": pd.Series(log_loss_per_game(chance, home_wins(scored)), index=scored.index),
        "spread_miss": (predictions["margin"] - actual).abs(),
        "accuracy": float(accuracy(chance, home_wins(scored))),
    }


def write_report(report):
    rule, main, spread = report["rule"], report["log_loss"], report["spread_miss"]
    cluster = report["clustered_injuries"]
    signs = lambda x: f"{x:+.4f}".replace("-", "−")  # noqa: E731
    marks = {True: "yes", False: "no"}
    rows = "\n".join(
        f"| {year} | {main[ORIGINAL][year]:.4f} | {main[INJURY][year]:.4f} | "
        f"{spread[ORIGINAL][year]:.2f} | {spread[INJURY][year]:.2f} |"
        for year in [*map(str, TEST_YEARS), "all"]
    )
    gain, points = main["comparison"], spread["comparison"]
    REPORT.write_text(
        f"""# Stage 11: player-value injuries

**Result: {"passed" if rule["passed"] else "failed"}.** Scored on 2018 to 2022 only.
Each season is predicted from earlier seasons, with settings chosen from earlier seasons.

| Season | Log loss: chosen | Log loss: stage 11 | Spread miss: chosen | Spread miss: stage 11 |
|---|---|---|---|---|
{rows}

| Rule, fixed beforehand | Met? |
|---|---|
| Lower average log loss | {marks[rule["lower_average_log_loss"]]} |
| Wins at least 4 of 5 seasons | {marks[rule["wins_at_least_4_seasons"]]} ({gain["seasons_won"]}) |
| Average spread miss no worse | {marks[rule["spread_miss_no_worse"]]} |

- **Log loss gain:** {signs(gain["gain"])} (95% range {signs(gain["low"])} to {signs(gain["high"])}).
- **Spread gain:** {signs(points["gain"])} points (95% range {signs(points["low"])} to {signs(points["high"])}).
- **Several injuries in one group:** allowing them to count extra changed log loss by
  {signs(cluster["gain"])} (95% range {signs(cluster["low"])} to {signs(cluster["high"])}).

{"" if rule["passed"] else "**Stage 11 is closed.** No more settings will be tried, and it isn't logged or shown."}

A gain above zero is better. Passing only means it may be shown as a challenger that is
"not proven". It doesn't replace the chosen model.
"""
    )


def main():
    games, values = build_table()
    if games["season"].max() > LAST_SEASON:
        raise ValueError(f"This may not use seasons after {LAST_SEASON}.")
    if values.loc[games["game_id"]].isna().any().any():
        raise ValueError("Some games are missing the new input.")

    original = pd.concat(
        [
            pd.DataFrame(dict(zip(["chance", "margin"], predict_season(games, year, ALL_INPUTS))))
            for year in TEST_YEARS
        ]
    )
    check_original(games, original)
    losses = check_settings(games, values)
    predicted, chosen = predict_all(games, values, losses)
    single, _ = predict_all(games, values, losses, SINGLE)

    played = games.loc[original.index]
    scores = {name: score(p, played) for name, p in [(ORIGINAL, original), (INJURY, predicted)]}
    plain = score(single, played)["log_loss"]
    report = {}
    for metric in ["log_loss", "spread_miss"]:
        old, new = scores[ORIGINAL][metric], scores[INJURY][metric]
        seasons = played.loc[old.index, "season"]
        report[metric] = {
            name: {str(y): float(x) for y, x in values_.groupby(seasons).mean().items()}
            | {"all": float(values_.mean())}
            for name, values_ in [(ORIGINAL, old), (INJURY, new)]
        } | {"comparison": compare(old - new, seasons)}
    seasons = played.loc[plain.index, "season"]
    final = choose_setting(losses, TEST_YEARS)
    weights, spread = fit_weights(with_setting(games, values, final), INJURY_INPUTS)
    report |= {
        "accuracy": {name: s["accuracy"] for name, s in scores.items()},
        "rule": judge(report["log_loss"]["comparison"], report["spread_miss"]["comparison"]),
        "clustered_injuries": compare(plain - scores[INJURY]["log_loss"], seasons),
        "settings_by_season": chosen,
        "average_log_loss_by_setting_2018_2022": [
            vars(s) | {"log_loss": float(np.concatenate([losses[s][y] for y in TEST_YEARS]).mean())}
            for s in SETTINGS
        ],
        "best_setting_2018_2022": vars(final),
        "weights_2016_2022": {
            name: {"weight": float(w), "typical_change": float(size)}
            for name, w, size in zip(INJURY_INPUTS, weights, spread)
        },
    }
    RESULTS.write_text(json.dumps(report, indent=2) + "\n")
    write_report(report)
    print(REPORT.read_text())
    print(json.dumps({k: report[k] for k in list(report)[2:]}, indent=1))


if __name__ == "__main__":
    main()
