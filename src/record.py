"""Count how often picks were right, for the Track record page.

It counts the picks already made. Nothing is predicted or chosen here.
"""

import pandas as pd

from src.evaluate import games_to_score, home_wins, win_rate_range
from src.lines import find_share
from src.market import MARKET, MODEL
from src.picks import confidence_label, picks_for_week

HOME = "Always home"
LABELS = ["Toss-up", "Lean", "Confident", "Strong"]


def finished_live_picks(log, teams, scores, now):
    """Every logged pick whose game has a final score, newest first."""
    picks = []
    for season, week in log[["season", "week"]].drop_duplicates().itertuples(index=False):
        picks += picks_for_week(log, season, week, teams, {}, scores, now)
    finished = [pick for pick in picks if pick.status == "final"]
    return sorted(finished, key=lambda pick: pick.kickoff, reverse=True)


def count_live(picks):
    """Right and wrong picks. Ties count for neither side.

    The betting favorite is only counted in games that had one, so the model's
    record in those same games is given too.
    """
    decided = [pick for pick in picks if pick.result != "tie"]
    with_favorite = [pick for pick in decided if pick.favorite is not None]
    right = {id(pick) for pick in decided if pick.result == "right"}
    return {
        "games": len(decided),
        "right": len(right),
        "ties": len(picks) - len(decided),
        "market_games": len(with_favorite),
        # The favorite won if the model agreed and was right, or neither.
        "market_right": sum((id(p) in right) != p.disagrees for p in with_favorite),
        "model_right_same_games": sum(id(p) in right for p in with_favorite),
    }


def count_live_labels(picks):
    """Right and wrong live picks for each confidence label. Ties count for neither."""
    results = [(pick.confidence, pick.result) for pick in picks]
    return {
        label: find_share(results.count((label, "right")), results.count((label, "wrong")))
        for label in LABELS
    }


def count_past(predictions):
    """Accuracy by season on past games, for the model and two simple rules."""
    games = games_to_score(predictions)
    home_won = home_wins(games)
    table = pd.DataFrame(
        {
            "season": games["season"],
            "model": (games[MODEL] >= 0.5) == home_won,
            "market": (games[MARKET] >= 0.5) == home_won,
            "home": home_won,
        }
    )
    seasons = table.groupby("season").agg(
        games=("model", "size"), model=("model", "mean"),
        market=("market", "mean"), home=("home", "mean"),
    )  # fmt: skip
    total = {"games": len(table), "right": int(table["model"].sum())}
    total |= {name: float(table[name].mean()) for name in ["model", "market", "home"]}
    return total, seasons.reset_index().to_dict("records")


def count_by_label(predictions):
    """How often each confidence label was right on past games."""
    games = games_to_score(predictions)
    home_won = home_wins(games)
    # The same whole percent the picks page shows.
    chance = (100 * games[MODEL]).round()
    chance = chance.where(games[MODEL] >= 0.5, 100 - chance)
    right = (games[MODEL] >= 0.5) == home_won
    labels = chance.map(confidence_label)
    rows = []
    for label in LABELS:
        group = right[labels == label]
        if group.empty:
            continue
        low, high = win_rate_range(group)
        rows.append(
            {
                "label": label, "games": len(group), "right": float(group.mean()),
                "expected": float(chance[labels == label].mean() / 100),
                "low": low, "high": high,
            }
        )  # fmt: skip
    return rows
