"""The pages behind the More tab on phones."""

from views.layout import HOW, QUICK, TEAMS, draw_rows, show_header

show_header("More")
draw_rows([
    (QUICK, "Quick picks", "Strongest picks on one screen"),
    (TEAMS, "Team ratings", "All 32 teams, best to worst"),
    (HOW, "How it works", "How I built and tested it"),
])  # fmt: skip
