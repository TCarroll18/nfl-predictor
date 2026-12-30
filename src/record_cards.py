"""Draw the results on the Track record page. Every number comes from elsewhere."""

from html import escape

from src.lines import GAP_LABELS, GAPS, compare_shares, find_share, name_side
from src.live_totals import GAMES_TO_JUDGE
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


def draw_difference(strong, toss_up):
    """Say whether Strong picks did better than Toss-ups."""
    difference = compare_shares(strong, toss_up)
    if difference is None:
        return "<p>Strong and Toss-up can be compared once both have results.</p>"
    if difference["too_early"]:
        verdict = "Too early to judge"
    elif difference["low"] > 0:
        verdict = "Strong did better, by more than luck alone would usually give"
    elif difference["high"] < 0:
        verdict = "Strong did worse, by more than luck alone would usually give"
    else:
        verdict = "No clear difference"
    gap, low, high = (100 * difference[name] for name in ["gap", "low", "high"])
    return (
        f"<p><strong>Strong compared with Toss-up: {gap:+.1f} percentage points</strong> "
        f"(95% range {low:+.0f} to {high:+.0f}). {verdict}.</p>"
    )


def write_record(record):
    return f"{record['wins']}-{record['losses']}-{record['pushes']}"


# --- The summaries at the top ---------------------------------------------------

TOO_EARLY = "Too early to judge"


def draw_box(name, record, meaning, lines, notes=()):
    """One box: the record in large type, any warning under it, then the details."""
    warning = f'<p><span class="new">{TOO_EARLY}</span></p>' if TOO_EARLY in lines else ""
    details = join_lines(*[line for line in lines if line != TOO_EARLY])
    return (
        f'<div class="box"><h4>{name}</h4><p class="big">{record}</p>'
        f'<p class="note">{meaning}</p>{warning}<p>{details}</p>'
        + "".join(f'<p class="note">{escape(note)}</p>' for note in notes)
        + "</div>"
    )


def draw_summaries(right, wrong, spread, total, props=""):
    """Boxes for winner, spread and total, then the player props box if there is one."""
    boxes = [
        ("Winner", f"{right}-{wrong}", "Right-wrong", find_share(right, wrong), False),
        ("Spread", write_record(spread["record"]), "Win-loss-push", spread["record"], True),
        ("Total", write_record(total["record"]), "Win-loss-push", total["record"], True),
    ]
    html = "".join(
        draw_box(name, record, meaning, describe_share(share, break_even))
        for name, record, meaning, share, break_even in boxes
    )
    layout = "boxes four" if props else "boxes"
    return draw_panel(f'<div class="{layout}">{html}{props}</div>')


# --- One section each ----------------------------------------------------------


def draw_winner(live, labels):
    """How often our pick won, beside the betting favorite, and by confidence."""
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
    rows = []
    for label, share in labels.items():
        right = round((share["rate"] or 0) * share["games"])
        rows.append((label, f"{right}-{share['games'] - right}",
                     join_lines(*describe_share(share))))  # fmt: skip
    parts += [
        "<h4>By confidence</h4>",
        draw_table(["Label", "Right-wrong", "How often right"], rows, (0, 1, 2)),
        draw_difference(labels["Strong"], labels["Toss-up"]),
    ]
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
    groups = [("All games", summary["record"])]
    groups += [(join_lines(GAP_LABELS[gap], gap), summary["by_gap"][gap]) for gap in GAPS]
    rows = [
        (name, write_record(record), join_lines(*describe_share(record, break_even=True)))
        for name, record in groups
    ]
    parts = [
        "<h4>Accuracy</h4>",
        accuracy,
        "<h4>Against the line, by confidence</h4>",
        draw_table(["Label and gap", "Win-loss-push", "How often we won"], rows, (0, 1, 2)),
        draw_difference(summary["by_gap"][GAPS[2]], summary["by_gap"][GAPS[0]]),
        '<p class="note">The label is how far our number was from the market’s. '
        f"A win means the result landed on our side of the line {line}. "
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


def draw_total_comparison(found):
    """The injury-adjusted total beside the one it replaced, and when we would switch back."""
    if found["games"]:
        result = (
            f"<p>Over {count_games(found['games'])}, the injury-adjusted total missed by "
            f"<strong>{found['injury']:.1f} points</strong> on average, and the previous one by "
            f"<strong>{found['previous']:.1f}</strong>. Lower is better.</p>"
        )
    else:
        result = "<p>No finished games have both totals yet.</p>"
    if found["switch_back"]:
        verdict = "The injury version missed by more, so we are switching back to the previous total."
    elif found["games"] == GAMES_TO_JUDGE:
        verdict = "The injury version didn’t miss by more, so it stays."
    else:
        verdict = f"Too early to judge: {found['games']} of {GAMES_TO_JUDGE} games."
    return draw_panel(
        "<h4>With injuries, and without</h4>",
        result,
        f"<p>{verdict}</p>",
        '<p class="note">Counting injuries failed our own test on 2018 to 2022, and the owner chose '
        "to use it anyway. The rule for undoing that was set before any game: if it has the higher "
        f"average miss over its first {GAMES_TO_JUDGE} games, we switch back.</p>",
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
    side = name_side(row["what"], row["ours"], row["line"], home, away)
    return join_lines(
        ours,
        f"Market: {write(row['line'])}",
        f"Our side: {side} ({GAP_LABELS[row['gap']]})" if side else "On the line, so no side",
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
                join_lines(f"{pick.pick.nick} {pick.pick.chance}%", pick.confidence,
                           PICK_RESULTS[pick.result]),
                describe_line(found.get((pick.game_id, "spread")), home, away),
                describe_line(found.get((pick.game_id, "total")), home, away),
            )
        )
    columns = ["Date", "Final score", "Winner", "Spread", "Total"]
    return draw_panel(draw_table(columns, rows, range(5), stack=True))
