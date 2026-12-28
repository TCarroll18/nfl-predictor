"""Draw the player prop results on the Track record page. Every number comes from elsewhere."""

from html import escape

import pandas as pd

from src.live_props import EXPANDED
from src.prop_cards import MARKET_NAMES, MATCHUP_NAMES
from src.prop_record import DID_NOT_PLAY, GAP_CUTOFFS, GAP_SIZES, LARGE, MEDIUM, WAITING
from src.prop_reasons import CATCHES, decimals
from src.record_cards import RESULTS, count_games, draw_box, join_lines, write_record
from src.style import draw_panel, draw_table

NEXT_DAY = "Props are usually graded the next day."

REVIEW_AFTER = 50  # player games before an adjustment is reviewed


def unit(market):
    return "catches" if market in CATCHES else "yards"


def show_miss(value, market):
    return f"{value:.{decimals(market)}f}"


def count_results(sides):
    results = "1 result" if sides["results"] == 1 else f"{sides['results']:,} results"
    return f"{results} in {count_games(sides['games'])}"


def describe_sides(sides):
    """The lines that go with every percentage: range, count, break-even and warnings."""
    if sides["rate"] is None:
        return ["None yet"]
    price = sides["break_even"]
    return [
        f"{sides['rate']:.1%} (95% range {sides['low']:.0%} to {sides['high']:.0%})",
        count_results(sides),
        "No prices saved" if price is None else f"Break-even {price:.1%}",
        "Too early to judge" if sides["too_early"] else "",
    ]


def describe_gap(size, market):
    """Such as "5 to 10 yards"."""
    low, high = GAP_CUTOFFS[market]
    text = {MEDIUM: f"{low} to {high}", LARGE: f"Over {high}"}.get(size, f"Under {low}")
    return f"{text} {unit(market)}"


def draw_props_box(summary, problem="", joined=None):
    """The box beside winner, spread and total: every stat added up.

    `joined` is the first day of the three newer stats, or None before then.

    `problem` says why there is no record, such as lines that can't be loaded.
    """
    if problem:
        return draw_box("Player props", "–", "Win-loss-push", [problem], [NEXT_DAY])
    expanded = f"Expanded role, counted separately: {write_record(summary['expanded'])}"
    return draw_box(
        "Player props", write_record(summary["main"]), f"Win-loss-push, all {'seven' if joined else 'four'} stats",
        describe_sides(summary["main"]), [expanded, *describe_joined(joined), NEXT_DAY],
    )  # fmt: skip


def describe_joined(joined):
    if joined is None:
        return []
    return [f"RB receptions, RB receiving yards and QB rushing yards joined {joined:%B} {joined.day}."]


def draw_misses(miss, market):
    if not miss["results"]:
        return "<p>No finished projections had a line yet.</p>"
    names = {"ours": "Our projection", "last8": "Last-8 average", "line": "Prop line"}
    rows = [(name, f"{show_miss(miss[key], market)} {unit(market)}") for key, name in names.items()]
    early = " Too early to judge." if miss["results"] < 100 else ""
    return (
        draw_table(["Who", "Average miss"], rows)
        + f'<p class="note">Lower is better. All three on the same {count_results(miss)}.{early}</p>'
    )


def draw_sides(groups):
    rows = [
        (name, write_record(sides), join_lines(*describe_sides(sides))) for name, sides in groups
    ]
    return draw_table(["Group", "Win-loss-push", "How often on our side"], rows, (0, 1, 2))


def draw_summary(summary, market):
    """One stat: average miss, then our side of the line, by gap and by matchup."""
    gaps = [
        (join_lines(size, describe_gap(size, market)), summary["by_gap"][size])
        for size in GAP_SIZES
    ]
    matchups = [(MATCHUP_NAMES[label], sides) for label, sides in summary["by_matchup"].items()]
    if summary["no_label"]["results"] or summary["no_label"]["pushes"]:
        matchups.append(("No label saved", summary["no_label"]))
    left_out = [
        f"{summary['no_line']} with no line",
        f"{summary['did_not_play']} who didn’t play",
        f"{summary['sides']['on_the_line']} with our number exactly on the line",
        f"{summary['sides']['pushes']} pushes",
    ]
    return draw_panel(
        "<h4>Average miss</h4>",
        draw_misses(summary["miss"], market),
        "<h4>Our side of the line</h4>",
        draw_sides(
            [
                ("Main group", summary["sides"]),
                ("Expanded role, counted separately", summary["expanded"]["sides"]),
            ]
        ),
        "<h4>By size of gap</h4>",
        draw_sides(gaps),
        "<h4>By matchup</h4>",
        draw_sides(matchups),
        f'<p class="note">Left out of the percentages: {", ".join(left_out)}.</p>',
        '<p class="note">A win means the result landed on our side of the line. The gap is how '
        "far our projection was from the line. Break-even is the rate that covers the prices "
        "saved with the lines, averaged over the sportsbooks. Ranges treat the players in one "
        "game as linked. With several groups, one can look good or bad by luck.</p>",
    )


def draw_expanded(summary, market):
    """Players with an expanded role, who never count in the numbers above."""
    sides = summary["expanded"]["sides"]
    return draw_panel(
        "<h4>Expanded role</h4>",
        "<p>Players expected to start because someone ahead of them is out. They are never "
        "counted with the other players.</p>",
        draw_misses(summary["expanded"]["miss"], market),
        draw_sides([("All", sides)]),
    )


# --- Every finished game ------------------------------------------------------------


def describe_outcome(row):
    """The last cell of a player's row."""
    if row.status == DID_NOT_PLAY:
        return "Didn’t play"
    if row.status == WAITING:
        return "Not known yet"
    if pd.isna(row.line):
        return "No line"
    if row.result == "":
        return "On the line, so no side"
    return join_lines(RESULTS[row.result], "Over" if row.ours > row.line else "Under")


def draw_games(rows, market, teams, has_lines=True, saved=None):
    """Each finished game, newest first, which opens to list its players.

    `saved` is {game: when its lines were saved, in words}.
    """
    rows = rows[rows["market"] == market]
    rows = rows.sort_values(["kickoff_utc", "game_id", "ours"], ascending=[False, True, False])
    parts = []
    for game_id, players in rows.groupby("game_id", sort=False):
        away, home = (teams[code]["nick"] for code in game_id.split("_")[2:])
        kickoff = pd.Timestamp(players["kickoff_utc"].iloc[0]).tz_convert("America/New_York")
        table = [
            (
                join_lines(row.player, f"{row.team}, expanded role" if row.group == EXPANDED else row.team),
                f"{row.ours:.1f}",
                f"{row.line:g}" if pd.notna(row.line) else "None" if has_lines else "–",
                "–" if pd.isna(row.actual) else f"{row.actual:g}",
                "Lines not loaded" if row.status == "played" and not has_lines
                else describe_outcome(row),
            )
            for row in players.itertuples()
        ]  # fmt: skip
        parts.append(
            f"<details><summary>{kickoff:%b} {kickoff.day}: {escape(away)} at {escape(home)}, "
            f"{len(players)} player{'' if len(players) == 1 else 's'}</summary>"
            + (f'<p class="note">{escape(saved[game_id])}</p>' if (saved or {}).get(game_id) else "")
            + draw_table(["Player", "Ours", "Line", "Result", "Our side"], table, (0, 4))
            + "</details>"
        )
    if not parts:
        return draw_panel("<p>No finished games for this one yet.</p>")
    return draw_panel(f"<h4>Every finished game: {MARKET_NAMES[market]}</h4>", *parts)


ADJUSTMENTS = {
    "corners": ("Receivers facing two or more missing cornerbacks", "Their numbers get a small boost."),
    "top_out": ("Teams whose top receiver has just gone out", "His teammates’ receiving numbers go up, and "
                "the quarterback’s passing yards go down."),
}  # fmt: skip


def draw_adjustment(name, player_games, stats):
    """The numbers with and without an adjustment, and what its review says."""
    title, what = ADJUSTMENTS[name]
    rows, worse = [], []
    for market, found in stats.items():
        numbers = (show_miss(found[key], market) for key in ["with", "without"])
        rows.append((MARKET_NAMES[market], str(found["props"]), *numbers))
        if found["without"] < found["with"]:
            worse.append(MARKET_NAMES[market])
    result = draw_table(["Average miss", "Props", "With it", "Without"], rows) if rows else (
        "<p>No finished games with it yet.</p>")  # fmt: skip
    if player_games < REVIEW_AFTER:
        verdict = f"Too early to judge: {player_games} of {REVIEW_AFTER} player games."
    elif worse:
        verdict = f"The number without it missed by less for {' and '.join(worse)}, so we recommend switching back."
    else:
        verdict = "The number without it didn’t miss by less for any stat."
    return draw_panel(
        f"<h4>{title}</h4>",
        result,
        f"<p>{verdict}</p>",
        f'<p class="note">{what} This was the owner’s decision, and it hasn’t passed our usual test. Only '
        "adjusted players who played are compared here, with or without a line.</p>",
    )
