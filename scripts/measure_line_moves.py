"""Measure whether prop lines move toward our projections, by outputs/line_moves_rules.md.

It only reads what is already saved, and changes no projection or pick. It prints totals only.
Each prop's result, with the hours between its two saves, goes in a private file, because
lines can't be in this repo. It needs a copy of the private lines:
    python -m scripts.measure_line_moves props-data/prop_lines.csv props-data/line_moves.csv
"""

import sys

import numpy as np
import pandas as pd

from src.live_props import ACTIVE, EXPANDED, PROPS_LOG
from src.prop_lines import EASTERN, TWO_SAVES_FROM, has_late_save, last_saves
from src.prop_new import MEASURED
from src.prop_new_live import NEW_LOG

PROP = ["game_id", "player_id", "market"]
APART = 2  # hours, at least, between the early and late lines
SAME_RUN = pd.Timedelta(minutes=5)
MAIN_FROM = pd.Timestamp("2027-01-01", tz=EASTERN)
DRAWS = 10_000
FEWEST_GAMES, FEWEST_MOVED = 30, 100
TOWARD, AWAY, NONE = "toward", "away", "none"


def in_utc(times):
    return pd.to_datetime(times, utc=True)


def pair_lines(lines):
    """Return (each prop's early and late line, averaged over its books, and the games missing a late one)."""
    lines = lines.assign(saved=in_utc(lines["saved_at_utc"]), kickoff=in_utc(lines["kickoff_utc"]))
    lines = lines[lines["matched"] & (lines["saved"] < lines["kickoff"])]
    saves, kickoffs = last_saves(lines), lines.groupby("game_id")["kickoff"].last()
    missing = [game for game, kickoff in kickoffs.items()
               if kickoff >= TWO_SAVES_FROM and not has_late_save(kickoff, saves[game])]  # fmt: skip
    lines = lines[~lines["game_id"].isin(missing)]
    # If a book has several lines for a prop, use the one with the closest prices.
    balance = (lines["over_price"].fillna(9999) - lines["under_price"].fillna(-9999)).abs()
    lines = lines.assign(balance=balance).sort_values(["balance", "line"], kind="stable")
    lines = lines.drop_duplicates([*PROP, "book", "saved"]).sort_values("saved", kind="stable")
    books = lines.groupby([*PROP, "book"]).agg(
        week=("week", "first"), kickoff=("kickoff", "last"), first=("saved", "first"),
        last=("saved", "last"), early=("line", "first"), late=("line", "last"),
    ).reset_index()  # fmt: skip
    books["hours"] = (books["last"] - books["first"]).dt.total_seconds() / 3600
    books["move"] = books["late"] - books["early"]
    props = books[books["hours"] >= APART].groupby(PROP).agg(
        week=("week", "first"), kickoff=("kickoff", "last"), first=("first", "min"),
        hours=("hours", "median"), early=("early", "mean"), move=("move", "mean"),
    )  # fmt: skip
    # An average such as 4.5 can come out as 4.4999999, which would give a number on the line a side.
    return props.round({"early": 6, "move": 6}).reset_index(), missing


def find_way(number, early, move):
    """Which way the line moved, seen from a number. Blank if the number is on the early line."""
    if pd.isna(number) or round(number, 6) == early:
        return ""
    if move == 0:
        return NONE
    return TOWARD if (move > 0) == (number > early) else AWAY


def add_numbers(props, log):
    """Add our number and the last-8 average, from the last projection logged by the early save."""
    log = log.assign(logged=in_utc(log["logged_at_utc"])).sort_values("logged", kind="stable")
    log["stat"], log["market"] = log["market"], log["market"].replace(MEASURED)
    by_prop = dict(list(log.groupby(PROP)))
    rows = []
    for prop in props.to_dict("records"):
        found = by_prop.get(tuple(prop[name] for name in PROP))
        if found is None:
            continue
        found = found[found["logged"] <= prop["first"] + SAME_RUN]
        if found.empty or found.iloc[-1]["status"] != ACTIVE:
            continue
        row = found.iloc[-1]
        ours, last8 = float(row["projection"]), float(row["last8_average"])
        rows.append(prop | {
            "stat": row["stat"], "version": row["version"], "group": row["group"], "ours": ours,
            "last8": last8, "over": ours > prop["early"],
            "way": find_way(ours, prop["early"], prop["move"]),
            "last8_way": find_way(last8, prop["early"], prop["move"]),
        })  # fmt: skip
    return pd.DataFrame(rows)


def draw_games(toward, moved, games):
    """Return the 95% range for a share, or for a difference if `toward` can be negative."""
    table = pd.DataFrame({"game": list(games), "toward": list(toward), "moved": list(moved)})
    table = table.groupby("game").sum().to_numpy(float)
    picks = np.random.default_rng(0).integers(0, len(table), (DRAWS, len(table)))
    totals = table[picks].sum(axis=1)
    totals = totals[totals[:, 1] > 0]
    return tuple(np.percentile(totals[:, 0] / totals[:, 1], [2.5, 97.5]))


def count_moves(rows):
    """Count a group of props: which way they moved, the share toward us and its range."""
    rows = rows[rows["way"] != ""]
    moved = rows[rows["way"] != NONE]
    found = {way: int((rows["way"] == way).sum()) for way in [TOWARD, AWAY, NONE]}
    found |= {"games": rows["game_id"].nunique(), "moved_games": moved["game_id"].nunique(),
              "hours": rows["hours"].median()}  # fmt: skip
    if len(moved):
        toward = moved["way"] == TOWARD
        found |= {"share": toward.mean(), "range": draw_games(toward, toward | True, moved["game_id"])}
        leans = np.sign(toward.map({True: 1, False: -1}).groupby(moved["game_id"]).sum())
        found["by_game"] = tuple(int((leans == way).sum()) for way in [1, -1, 0])
    return found


def compare_with_last8(rows):
    """On props that moved and where both numbers have a side: us, the last-8 average, the difference."""
    rows = rows[rows["way"].isin([TOWARD, AWAY]) & rows["last8_way"].isin([TOWARD, AWAY])]
    if rows.empty:
        return None
    ours, last8 = rows["way"] == TOWARD, rows["last8_way"] == TOWARD
    gain = ours.astype(int) - last8.astype(int)
    split = rows[rows["way"] != rows["last8_way"]]
    return {
        "props": len(rows), "games": rows["game_id"].nunique(), "ours": ours.mean(), "last8": last8.mean(), "gain": gain.mean(),
        "range": draw_games(gain, ours | True, rows["game_id"]),
        "split": len(split), "split_ours": int((split["way"] == TOWARD).sum()),
    }  # fmt: skip


def show(name, rows):
    """Print one group. Totals only, never a line."""
    if rows.empty or (rows["way"] == "").all():
        print(f"{name}: none yet")
        return
    found = count_moves(rows)
    text = f"{name}: {found[TOWARD]} toward, {found[AWAY]} away, {found[NONE]} no change, {found['games']} games"
    text += f", {found['hours']:.1f} hours apart"
    if "share" in found:
        low, high = found["range"]
        spread = f"{low:.0%} to {high:.0%}" if found["moved_games"] > 1 else "one game, so no range"
        text += f"; {found['share']:.1%} toward ({spread}); games {found['by_game']}"
    print(text)


def show_comparison(name, rows):
    found = compare_with_last8(rows)
    if not found:
        return
    low, high = found["range"]
    spread = f"{low:+.1%} to {high:+.1%}" if found["games"] > 1 else "one game, so no range"
    print(f"{name}, same {found['props']} props: ours {found['ours']:.1%}, last-8 average {found['last8']:.1%}, "
          f"difference {found['gain']:+.1%} ({spread}). On opposite sides: "
          f"{found['split']}, toward us {found['split_ours']}.")  # fmt: skip


def split_groups(rows):
    """Return {name: its props}. A Thursday game never joins the main result."""
    kickoff = rows["kickoff"].dt.tz_convert(EASTERN)
    thursday = kickoff.dt.day_of_week == 3
    main = (kickoff >= MAIN_FROM) & ~thursday
    return {
        "Main result": rows[main],
        "Main result without Week 18": rows[main & (rows["week"] != 18)],
        "Week 18": rows[main & (rows["week"] == 18)],
        "Week 16": rows[rows["week"] == 16],
        "Thursday games": rows[thursday],
    }


def main():
    if len(sys.argv) != 3:
        sys.exit("Give the private lines file and where to save each prop's result")
    lines = pd.read_csv(sys.argv[1])
    log = pd.concat([pd.read_csv(PROPS_LOG), pd.read_csv(NEW_LOG)], ignore_index=True)
    props, missing = pair_lines(lines)
    rows = add_numbers(props, log)
    rows.to_csv(sys.argv[2], index=False)
    print(f"Games missing their late line: {', '.join(missing) or 'none'}")
    for name, group in split_groups(rows).items():
        everyone, expanded = group[group["group"] != EXPANDED], group[group["group"] == EXPANDED]
        print()
        show(name, everyone)
        if everyone.empty:
            continue
        show("  Our overs", everyone[everyone["over"]])
        show("  Our unders", everyone[~everyone["over"]])
        for column in ["stat", "version"]:
            for value, some in everyone.groupby(column):
                show(f"  {value}", some)
        show_comparison("  Beside the last-8 average", everyone)
        show("  Expanded role", expanded)
    judged = count_moves(split_groups(rows)["Main result"].query("group != @EXPANDED"))
    if judged["games"] < FEWEST_GAMES or judged[TOWARD] + judged[AWAY] < FEWEST_MOVED:
        print("\nThe main result is too early to judge.")


if __name__ == "__main__":
    main()
