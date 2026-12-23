"""Draw the results on the Track record page. Every number comes from elsewhere."""

from html import escape

from src.lines import GAPS, find_share
from src.signals import BREAK_EVEN
from src.style import Html, draw_panel, draw_table

RESULTS = {"win": "✓ Win", "loss": "✗ Loss", "push": "Push"}
PICK_RESULTS = {"right": "✓ Right", "wrong": "✗ Wrong", "tie": "Tie"}
FINAL_LINE_NOTE = (
    "The final line is the one the data shows after the game. The data doesn’t say when "
    "it was recorded. Final scores include overtime."
)


def join_lines(*lines):
    """Stack lines of text in one table cell, leaving out empty ones."""
    return Html("<br>".join(escape(line) for line in lines if line))


def count_games(count):
    return f"{count:,} game" if count == 1 else f"{count:,} games"


def describe_share(share, break_even=False):
    """Return the lines that go with every percentage: range, games and warnings."""
    if share["rate"] is None:
        return ["None yet"]
    games = count_games(share["games"])
    return [
        f"{share['rate']:.1%} (95% range {share['low']:.0%} to {share['high']:.0%})",
        f"{games}, break-even {BREAK_EVEN:.1%}" if break_even else games,
        "Too early to judge" if share["too_early"] else "",
    ]


def write_record(record):
    return f"{record['wins']}-{record['losses']}-{record['pushes']}"


# --- The three summaries -------------------------------------------------------


def draw_summaries(right, wrong, spread, total):
    """Three boxes of the same size: winner, spread and total."""
    boxes = [
        ("Winner", f"{right}-{wrong}", "Right-wrong", find_share(right, wrong), False),
        ("Spread", write_record(spread["record"]), "Win-loss-push", spread["record"], True),
        ("Total", write_record(total["record"]), "Win-loss-push", total["record"], True),
    ]
    html = "".join(
        f'<div class="box"><h4>{name}</h4><p class="big">{record}</p>'
        f'<p class="note">{meaning}</p>'
        f"<p>{join_lines(*describe_share(share, break_even))}</p></div>"
        for name, record, meaning, share, break_even in boxes
    )
    return draw_panel(f'<div class="boxes">{html}</div>')


# --- One section each ----------------------------------------------------------


def draw_winner(live):
    """How often our pick won, beside the betting favorite in the same games."""
    wrong = live["games"] - live["right"]
    rows = [
        ("Our picks, all games", f"{live['right']}-{wrong}",
         join_lines(*describe_share(find_share(live["right"], wrong))))
    ]  # fmt: skip
    for name, right in [
        ("Our picks, games with a favorite", live["model_right_same_games"]),
        ("Betting favorite, same games", live["market_right"]),
    ]:
        wrong = live["market_games"] - right
        rows.append((name, f"{right}-{wrong}",
                     join_lines(*describe_share(find_share(right, wrong)))))  # fmt: skip
    parts = [draw_table(["Who", "Right-wrong", "How often right"], rows, (0, 1, 2))]
    if live["ties"]:
        parts.append(f"<p>Ties, which count for neither: {live['ties']}</p>")
    return draw_panel(*parts)


def draw_against_market(summary, is_live=True):
    """Accuracy, record against the line, gap sizes and, for live games, line movement."""
    miss, move = summary["miss"], summary["movement"]
    line = "saved with our prediction" if is_live else "in the data"
    if miss["games"]:
        accuracy = (
            f"<p>On average we missed by <strong>{miss['ours']:.1f} points</strong>, and the "
            f"market by <strong>{miss['market']:.1f}</strong>, over the same "
            f"{count_games(miss['games'])}. Lower is better.</p>"
        )
    else:
        accuracy = "<p>No finished games had a line when we logged them.</p>"
    groups = {"All games": summary["record"]} | {gap: summary["by_gap"][gap] for gap in GAPS}
    rows = [
        (name, write_record(record), join_lines(*describe_share(record, break_even=True)))
        for name, record in groups.items()
    ]
    parts = [
        "<h4>Accuracy</h4>",
        accuracy,
        "<h4>Against the line, by how far we were from it</h4>",
        draw_table(["Gap", "Win-loss-push", "How often we won"], rows, (0, 1, 2)),
        f'<p class="note">A win means the result landed on our side of the line {line}. '
        f"Pushes are left out of the percentage. {BREAK_EVEN:.1%} is the break-even rate at "
        "standard −110 odds. With several groups, one can look good or bad by luck.</p>",
    ]
    if not is_live:
        return draw_panel(*parts)
    movement = [
        (f"{move['toward']} toward us, {move['away']} away, {move['unchanged']} unchanged",
         join_lines(*describe_share(move)))
    ]  # fmt: skip
    return draw_panel(
        *parts,
        "<h4>Line movement after we logged it</h4>",
        draw_table(["Final line", "Toward us, when it moved"], movement, (0, 1)),
        f'<p class="note">{FINAL_LINE_NOTE}</p>',
    )


def draw_past_winners(total, seasons):
    """The share of winners picked each season, by us and by two simple rules."""
    rows = []
    for row in [*seasons, total | {"season": "All"}]:
        cells = [row["season"], f"{row['games']:,}"]
        for who in ["model", "market", "home"]:
            right = round(row[who] * row["games"])
            share = find_share(right, row["games"] - right)
            cells.append(join_lines(f"{share['rate']:.1%}",
                                    f"{share['low']:.0%} to {share['high']:.0%}"))  # fmt: skip
        rows.append(cells)
    return draw_table(["Season", "Games", "Model", "Betting favorite", "Home team"], rows)


# --- Every finished game -------------------------------------------------------


def write_margin(margin, home, away):
    """Such as "Texans −5.1", for a home margin of −5.1."""
    if round(margin, 1) == 0:
        return "Even"
    return f"{home if margin > 0 else away} −{abs(margin):.1f}"


def describe_line(row, home, away):
    """Our number, the market's, our side and the result, for one table cell."""
    if row is None:
        return "Not logged"
    is_spread = row["what"] == "spread"

    def write(number):
        return write_margin(number, home, away) if is_spread else f"{number:.1f}"

    ours = f"Ours: {write(row['ours'])}"
    if row["gap"] == "":
        return join_lines(ours, "No line when logged")
    is_over = row["ours"] > row["line"]
    side = (home if is_over else away) if is_spread else ("Over" if is_over else "Under")
    return join_lines(
        ours,
        f"Market: {write(row['line'])}",
        f"Our side: {side}" if row["result"] else "On the line, so no side",
        RESULTS.get(row["result"], ""),
    )


def draw_finished(picks, games):
    """One row per finished game, with its winner, spread and total results."""
    found = {(row["game_id"], row["what"]): row for row in games.to_dict("records")}
    rows = []
    for pick in picks:
        home, away = pick.home.nick, pick.away.nick
        rows.append(
            (
                f"{pick.kickoff:%b} {pick.kickoff.day}",
                join_lines(f"{away} {pick.score[0]}", f"{home} {pick.score[1]}"),
                join_lines(f"{pick.pick.nick} {pick.pick.chance}%", PICK_RESULTS[pick.result]),
                describe_line(found.get((pick.game_id, "spread")), home, away),
                describe_line(found.get((pick.game_id, "total")), home, away),
            )
        )
    columns = ["Date", "Final score", "Winner", "Spread", "Total"]
    return draw_panel(draw_table(columns, rows, range(5)))
