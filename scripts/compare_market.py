"""Stage 6: compare the chosen model with the betting market.

This only reads saved predictions. Run from the project folder, in this order:
    python -m scripts.compare_market fit     (2018-2022 only: fits the blend)
    python -m scripts.compare_market final   (2023-2026: runs once, after a commit)
"""

import json
import sys

import pandas as pd

from scripts.compare_stage5 import OUTPUTS
from scripts.predict_live import git
from src.evaluate import games_to_score, home_wins, score
from src.market import (
    MARKET,
    MODEL,
    biggest_disagreements,
    blend,
    compare_by_gap,
    compare_losses,
    compare_overall,
    fit_blend,
    gap_in_points,
    previous_starters,
)

EARLIER = OUTPUTS / "stage6_2018_2022_predictions.csv"
LATER = OUTPUTS / "stage5_test_predictions.csv"
BLEND = OUTPUTS / "stage6_blend.json"
RESULTS = OUTPUTS / "stage6_results.json"
GAMES_SCORED = {"2018-2022": 1340, "2023-2026": 1046}


def load(path, period):
    """Return every saved game, and the ones that count in the comparison."""
    games = pd.read_csv(path, parse_dates=["kickoff"])
    scored = games_to_score(games)
    if len(scored) != GAMES_SCORED[period]:
        raise ValueError(f"Expected {GAMES_SCORED[period]} games, not {len(scored)}.")
    if scored[[MODEL, MARKET]].isna().any().any():
        raise ValueError("Some games are missing a prediction.")
    return games, scored


def report_period(scored):
    return {**compare_overall(scored), "by_gap": compare_by_gap(scored)}


def show(period, report):
    print(f"\n=== {period}: {report['games']} games (no ties or neutral sites) ===")
    print(pd.DataFrame([report["model"], report["market"]], ["Model", "Market"]).round(4))
    gain = report["model_gain"]
    print(f"Model's gain: {gain['gain']:+.4f} ({gain['low']:+.4f} to {gain['high']:+.4f})")
    for name, table in report["calibration"].items():
        print(f"\nCalibration, {name}:")
        print(pd.DataFrame(table).round(3).to_string(index=False))
    print("\nBy how far apart they were, in points (gain above zero: model closer):")
    print(pd.DataFrame(report["by_gap"]).round(4).to_string(index=False))


def fit():
    """Choose the blend and score 2018-2022. This never opens the later file."""
    _, scored = load(EARLIER, "2018-2022")
    share = fit_blend(scored)
    blended = blend(scored, share)
    report = {
        "fitted_on": "2018-2022",
        "model_share": share,
        "blend_2018_2022": {k: float(v) for k, v in score(blended, scored).items()},
        "blend_gain_over_market_2018_2022": compare_losses(scored, blended, scored[MARKET]),
        "comparison_2018_2022": report_period(scored),
    }
    BLEND.write_text(json.dumps(report, indent=2) + "\n")
    show("2018-2022", report["comparison_2018_2022"])
    print(f"\nBlend: {share:.0%} model, {1 - share:.0%} market. Saved {BLEND}")
    print(report["blend_2018_2022"], report["blend_gain_over_market_2018_2022"])


def list_disagreements(earlier, later):
    """The 10 biggest gaps in all seasons, with what happened."""
    games = previous_starters(pd.concat([earlier, later], ignore_index=True))
    top = biggest_disagreements(games_to_score(games)).copy()
    top["gap_points"] = gap_in_points(top)
    top["home_won"] = home_wins(top)
    model_higher = top[MODEL] > top[MARKET]
    top["closer"] = (model_higher == top["home_won"]).map({True: "Model", False: "Market"})
    columns = [
        "game_id", "season", "week", "away_team", "away_score", "home_team", "home_score",
        MODEL, MARKET, "gap_points", "home_won", "closer",
        "home_qb_name", "home_previous_qb", "away_qb_name", "away_previous_qb",
        "elo_log_odds", "qb_change", "missing_regulars", "rest_gap",
    ]  # fmt: skip
    return top[columns]


def final():
    if RESULTS.exists():
        sys.exit("The 2023-2026 report has already been run. It only runs once.")
    if git("status", "--porcelain").strip():
        sys.exit("Commit everything first, so the blend is fixed before the results.")
    frozen = json.loads(BLEND.read_text())
    earlier, _ = load(EARLIER, "2018-2022")
    later, scored = load(LATER, "2023-2026")
    blended = blend(scored, frozen["model_share"])
    report = {
        "code_commit": git("rev-parse", "HEAD").strip(),
        "periods": {
            "2018-2022": frozen["comparison_2018_2022"],
            "2023-2026": report_period(scored),
        },
        "blend": {
            "model_share": frozen["model_share"],
            "score_2023_2026": {k: float(v) for k, v in score(blended, scored).items()},
            "gain_over_market_2023_2026": compare_losses(scored, blended, scored[MARKET]),
        },
    }
    RESULTS.write_text(json.dumps(report, indent=2) + "\n")  # save before showing
    list_disagreements(earlier, later).to_csv(
        OUTPUTS / "stage6_disagreements.csv", index=False
    )
    show("2023-2026", report["periods"]["2023-2026"])
    print("\nBlend on 2023-2026:", json.dumps(report["blend"], indent=2))


def main():
    modes = {"fit": fit, "final": final}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit("Choose one: fit or final.")
    modes[sys.argv[1]]()


if __name__ == "__main__":
    main()
