"""Measure what happens when one sportsbook is out of step, by outputs/book_gaps_rules.md.

It uses none of our projections and changes nothing. It prints totals only, never a line, a price
or a player. It needs a copy of the private lines:
    python -m scripts.measure_book_gaps props-data/prop_lines.csv
"""

import sys

import nflreadpy as nfl
import numpy as np
import pandas as pd

from src.evaluate import moneyline_to_probability, win_rate_range
from src.lines import find_finished
from src.live import standard_team_codes
from src.prop_models import bootstrap_games
from src.prop_record import find_results

PROP = ["game_id", "player_id", "market"]
CUTOFFS = {"rushing_yards": 3, "receiving_yards": 3, "receptions": 1, "passing_yards": 3}
PASSING_CUTOFF = 7  # for games from MAIN_FROM on. Week 16 keeps 3
FEWEST_OTHERS = 3
FEWEST_GAMES, FEWEST_DECIDED = 30, 100
MAIN_FROM = pd.Timestamp("2026-12-31", tz="America/New_York")
WON, LOST, PUSH, ABSENT, WAITING = "won", "lost", "push", "didn't play", "no stats yet"


def pick_lines(lines):
    """Return one line for each book, prop and save: the one whose prices are closest."""
    lines = lines.assign(
        saved=pd.to_datetime(lines["saved_at_utc"], utc=True),
        kickoff=pd.to_datetime(lines["kickoff_utc"], utc=True),
    )
    lines = lines[lines["matched"] & (lines["saved"] < lines["kickoff"]) & lines["market"].isin(CUTOFFS)]
    lines = lines.dropna(subset=["over_price", "under_price"])
    # Compare the prices as chances, because American odds jump from -100 to +100.
    over, under = (moneyline_to_probability(lines[side]) for side in ["over_price", "under_price"])
    lines = lines.assign(balance=np.abs(over - under).round(6), over_rate=over, under_rate=under)
    lines = lines.sort_values(["balance", "line"], kind="stable")
    return lines.drop_duplicates([*PROP, "book", "saved"]).reset_index(drop=True)


def find_cutoffs(lines):
    """How far each line must be from the others' to count."""
    cutoffs = lines["market"].map(CUTOFFS).astype(float)
    is_new = (lines["market"] == "passing_yards") & (lines["kickoff"] >= MAIN_FROM)
    return cutoffs.mask(is_new, PASSING_CUTOFF)


def add_others(lines):
    """Add the median of the other books in the same save, where there are enough of them."""
    others = pd.Series(np.nan, index=lines.index)
    for _, group in lines.groupby([*PROP, "saved"]):
        if len(group) > FEWEST_OTHERS:
            for index in group.index:
                others[index] = group["line"].drop(index).median()
    lines = lines.assign(others=others)
    gap = lines["line"] - lines["others"]
    return lines.assign(gap=gap, out=gap.abs() >= find_cutoffs(lines))


def find_way(change, toward):
    """Which way a line moved. `toward` is the direction of the other line."""
    return "none" if change == 0 else "toward" if change * toward > 0 else "away"


def add_moves(lines):
    """Add how each book's line, and the others' line, had moved by that book's last save."""
    last = lines.sort_values("saved").drop_duplicates([*PROP, "book"], keep="last")
    last = last[[*PROP, "book", "saved", "line", "others"]]
    lines = lines.merge(last, on=[*PROP, "book"], suffixes=("", "_last"))
    later = lines["saved_last"] > lines["saved"]
    lines["book_way"] = [
        find_way(row.line_last - row.line, -row.gap) if is_later else ""
        for row, is_later in zip(lines.itertuples(), later)
    ]
    lines["others_way"] = [
        find_way(row.others_last - row.others, row.gap) if is_later and pd.notna(row.others_last) else ""
        for row, is_later in zip(lines.itertuples(), later)
    ]
    return lines


def add_results(cases, results):
    """Add whether the side the others favor won at the out-of-step book's line, and its break-even."""
    found = []
    for row in cases.itertuples():
        players = results.get(row.game_id, {})
        if row.player_id not in players:
            found.append(WAITING)
        elif players[row.player_id] is None:
            found.append(ABSENT)
        else:
            actual = players[row.player_id][row.market]
            is_over = row.gap < 0
            found.append(PUSH if actual == row.line else WON if (actual > row.line) == is_over else LOST)
    break_even = np.where(cases["gap"] < 0, cases["over_rate"], cases["under_rate"])
    return cases.assign(result=found, break_even=break_even)


def find_range(yes, games):
    """A 95% range for a share, drawing whole games and never narrower than the usual one."""
    usual = win_rate_range(yes)
    drawn = bootstrap_games(yes, games)
    return min(usual[0], drawn[0]), max(usual[1], drawn[1])


def summarize(cases):
    decided = cases[cases["result"].isin([WON, LOST])]
    moved = cases[cases["book_way"] != ""]
    found = {
        "cases": len(cases), "props": len(cases.drop_duplicates(PROP)), "games": cases["game_id"].nunique(),
        "decided": len(decided), "decided_games": decided["game_id"].nunique(),
        "results": cases["result"].value_counts().to_dict(),
        "book": moved["book_way"].value_counts().to_dict(), "no_later": len(cases) - len(moved),
        "others": cases.loc[cases["others_way"] != "", "others_way"].value_counts().to_dict(),
        "too_early": len(decided) < FEWEST_DECIDED or decided["game_id"].nunique() < FEWEST_GAMES,
    }  # fmt: skip
    if len(decided):
        won = (decided["result"] == WON).to_numpy()
        gain = won - decided["break_even"].to_numpy()
        found |= {"rate": won.mean(), "range": find_range(won, decided["game_id"]),
                  "break_even": decided["break_even"].mean(), "gain": gain.mean(),
                  "gain_range": bootstrap_games(gain, decided["game_id"])}  # fmt: skip
    if len(moved):
        toward = (moved["book_way"] == "toward").to_numpy()
        found |= {"toward": toward.mean(), "toward_range": find_range(toward, moved["game_id"])}
    return found


def show(name, cases):
    """Print one group. Totals only."""
    if cases.empty:
        print(f"{name}: no cases")
        return
    found = summarize(cases)
    print(f"{name}: {found['cases']} cases, {found['props']} props, {found['games']} games. {found['results']}")
    if "rate" in found:
        low, high = found["range"]
        print(f"    won {found['rate']:.1%} ({low:.0%} to {high:.0%}) of {found['decided']} in {found['decided_games']} games; "
              f"break-even {found['break_even']:.1%}; difference {found['gain']:+.1%} "
              f"({found['gain_range'][0]:+.1%} to {found['gain_range'][1]:+.1%})")  # fmt: skip
    if "toward" in found:
        low, high = found["toward_range"]
        print(f"    that book moved toward the others {found['toward']:.1%} ({low:.0%} to {high:.0%}): {found['book']}, "
              f"{found['no_later']} with no later line; the others: {found['others']}")  # fmt: skip
    if found["too_early"]:
        print("    Too early to judge")


def measure(lines, results):
    """Return (every line checked, the out-of-step ones with results)."""
    lines = add_moves(add_others(pick_lines(lines)))
    checked = lines[lines["others"].notna()]
    return checked, add_results(checked[checked["out"]], results)


def keep_first(cases):
    """Count each book and prop once, at the first save where it was out of step."""
    return cases.sort_values("saved", kind="stable").drop_duplicates([*PROP, "book"])


def load_results(lines):
    """Return {game: {player: his stats, or None if he didn't play}} for everyone with a line."""
    seasons = sorted(int(season) for season in lines["season"].unique())
    players = nfl.load_players().to_pandas()
    rows = lines.loc[lines["matched"], ["game_id", "player_id"]].drop_duplicates()
    rows["position"] = rows["player_id"].map(players.drop_duplicates("gsis_id").set_index("gsis_id")["position"])
    final = set(find_finished(nfl.load_schedules(seasons).to_pandas())) & set(rows["game_id"])
    return find_results(
        rows, final,
        standard_team_codes(nfl.load_player_stats(seasons).to_pandas()),
        standard_team_codes(nfl.load_snap_counts(seasons).to_pandas()),
        players,
    )  # fmt: skip


def show_group(name, checked, cases):
    print(f"\n== {name}: {len(checked)} lines checked, {checked['game_id'].nunique()} games")
    if checked.empty:
        return
    once = keep_first(cases)
    show("Each case once", once)
    for title, how in [("First save", "min"), ("Last save", "max")]:
        wanted = checked.groupby("game_id")["saved"].agg(how)
        some = cases[cases["saved"] == cases["game_id"].map(wanted)]
        if how == "max":  # a game saved only once counts as a first save
            twice = checked.groupby("game_id")["saved"].nunique()
            some = some[some["game_id"].map(twice) > 1]
        show(title, some)
    for column in ["market", "book"]:
        totals = checked.drop_duplicates([*PROP, "book"])[column].value_counts()
        for value, total in totals.items():
            print(f"-- {value}: {total} book-and-prop pairs checked")
            show(f"  {value}", once[once[column] == value])


def main():
    if len(sys.argv) != 2:
        sys.exit("Give the private lines file")
    lines = pd.read_csv(sys.argv[1])
    checked, cases = measure(lines, load_results(lines))
    for name, keep in {
        "Week 16, an early look": lambda t: t["week"] == 16,
        "Main result": lambda t: t["kickoff"] >= MAIN_FROM,
        "Main result without Week 18": lambda t: (t["kickoff"] >= MAIN_FROM) & (t["week"] != 18),
    }.items():
        show_group(name, checked[keep(checked)], cases[keep(cases)])


if __name__ == "__main__":
    main()
