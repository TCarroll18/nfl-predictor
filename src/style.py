"""The look shared by every page of the dashboard, and its tables."""

from html import escape

# light-dark() follows the light or dark mode that Streamlit is showing.
CSS = """
<style>
/* Keep the page title and days smaller than the picks. */
.stMainBlockContainer { padding-top: 4.75rem; }
.stMainBlockContainer h1 { font-size: 28px; padding: 0 0 8px; }
.stMainBlockContainer h3 { font-size: 22px; padding: 8px 0 10px; }
.picks { display: grid; gap: 16px; align-items: start;
  grid-template-columns: repeat(auto-fill, minmax(min(340px, 100%), 1fr)); }
.card.wide { padding: 8px 16px 14px; }
.card { --soft: light-dark(#55595f, #b9bec6); --line: light-dark(#d5d8dc, #43474f);
  --alert: light-dark(#8a3b00, #ffc38a); --alert-bg: light-dark(#fff1e3, #40260f);
  color: light-dark(#16181c, #f4f5f7); background: light-dark(#ffffff, #1b1e25);
  border: 1px solid var(--line); border-radius: 12px; padding: 16px;
  font-size: 16px; line-height: 1.45; }
.card p { margin: 0; font-size: inherit; }
.card .top { display: flex; justify-content: space-between; gap: 8px;
  color: var(--soft); font-size: 15px; }
.card .next { color: light-dark(#16181c, #f4f5f7); font-weight: 700; }
.card .teams { font-weight: 600; margin-top: 4px; }
.card .pick { font-size: 30px; font-weight: 750; line-height: 1.15; margin: 3px 0;
  display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.card .label { display: inline-block; border: 1.5px solid currentColor;
  border-radius: 99px; padding: 1px 11px; font-size: 15px; font-weight: 650; }
.card .score { font-weight: 600; font-size: 15px; }
/* A game card. All of the closed card opens it. */
.card.game { margin: 0; padding: 0; }
.card.game > summary { display: block; list-style: none; padding: 13px 16px 11px; font-weight: 400; }
.card.game > summary::-webkit-details-marker { display: none; }
.card.game > summary:focus-visible { outline-offset: -3px; border-radius: 10px; }
.game .under { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.game .under .label { white-space: nowrap; font-size: 14px; margin-left: auto; }
.game .market { margin-top: 7px; }
.game .ours { display: flex; flex-wrap: wrap; gap: 0 14px; }
.game .ours span { white-space: nowrap; }
.game .sides { gap: 0 8px; }
.game .moves { margin: 2px 0 0; font-size: 14px; opacity: .85; }
.game .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.game .tags span { border: 1px solid var(--soft); border-radius: 6px; padding: 1px 8px;
  font-size: 14px; }
.game .tags .unsure { border-color: currentColor; }
.game .open { display: block; margin-top: 8px; font-weight: 600;
  color: light-dark(#1f5fbf, #8dbbff); }
.game .open::before { content: "▸ "; }
.game[open] .open::before { content: "▾ "; }
.breakdown { padding: 0 16px 14px; border-top: 1px solid var(--line); }
.breakdown section { padding: 2px 0 12px; border-bottom: 1px solid var(--line); }
.card .headline { font-size: 20px; font-weight: 700; line-height: 1.25; }
.card .verdict { display: inline-block; border: 1.5px solid currentColor; border-radius: 99px;
  color: var(--alert); padding: 0 10px; font-size: 15px; font-weight: 650; margin: 6px 0 2px; }
.breakdown .note { margin-top: 6px; }
.breakdown small { display: block; color: var(--soft); font-size: 14px; font-weight: 400; }
.breakdown td { vertical-align: top; }
.breakdown .gaps tr > * { padding: 4px 0 4px 6px; border: 0; text-align: right; font-weight: 500;
  border-bottom: 1px solid var(--line); font-variant-numeric: tabular-nums; }
.breakdown .gaps tr > :first-child { text-align: left; padding-left: 0; }
.breakdown .gaps th { color: var(--soft); }
.breakdown details:first-child { margin-top: 0; border-top: 0; }
@media (min-width: 800px) {
  .picks .game[open] { grid-column: 1 / -1; }
  .breakdown { columns: 2; column-gap: 36px; }
  .breakdown section { break-inside: avoid; }
  .breakdown .full { column-span: all; } }
.card .names { display: flex; justify-content: space-between; font-size: 14px;
  color: var(--soft); }
.card .bar { display: flex; gap: 3px; height: 11px; margin: 9px 0 2px; }
.card .bar span { border: 1.5px solid light-dark(#3a3d42, #d3d7dd); min-width: 6px; }
.card .bar span:first-child { border-radius: 6px 0 0 6px; }
.card .bar span:last-child { border-radius: 0 6px 6px 0; }
.card .bar .other { background-image: repeating-linear-gradient(135deg,
  transparent 0 5px, rgba(255,255,255,.6) 5px 7px); }
.card .market.no { color: var(--alert); font-weight: 650; }
.card .note { color: var(--soft); font-size: 15px; }
.card .unsure { color: var(--alert); font-weight: 600; font-size: 15px; }
.card details > p { font-size: 15px; }
.card .effect { font-weight: 600; font-size: 15px; }
.card .new { display: inline-block; border-radius: 4px; padding: 0 6px; font-size: 13px;
  font-weight: 700; color: var(--alert); background: var(--alert-bg); }
.card .result { margin: 8px 0 4px; font-weight: 700; font-size: 18px; }
.card details { margin-top: 12px; border-top: 1px solid var(--line); }
.card summary { cursor: pointer; padding: 11px 0 3px; font-weight: 600; min-height: 32px; }
.card summary:focus-visible { outline: 3px solid light-dark(#1f5fbf, #8dbbff); }
.card h4 { font-size: 16px; font-weight: 700; margin: 12px 0 4px; padding: 0; }
.card ul { margin: 0; padding-left: 20px; }
.card li { margin: 3px 0; font-size: 15px; }
.card table { width: 100%; border-collapse: collapse; font-size: 15px; }
.card td { padding: 4px 0; border: 0; border-bottom: 1px solid var(--line); }
.card td:last-child { text-align: right; font-weight: 600; }
.wide p { margin: 8px 0; }
.card .guide { margin: 0; border: 0; }
.wide .table { overflow-x: auto; }
.wide th { text-align: right; padding: 8px 6px; border: 0; vertical-align: bottom;
  border-bottom: 2px solid var(--line); color: var(--soft); font-weight: 600; }
.wide td { padding: 7px 6px; text-align: right; font-variant-numeric: tabular-nums; }
.wide td:last-child { font-weight: inherit; }
.wide th.left, .wide td.left { text-align: left; }
.wide tr:last-child td { border-bottom: 0; }
.wide .big { font-size: 40px; font-weight: 750; line-height: 1.15; }
.wide .boxes { display: grid; gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); }
@media (min-width: 640px) { .wide .boxes.four { grid-template-columns: 1fr 1fr; } }
@media (min-width: 1100px) { .wide .boxes.four { grid-template-columns: repeat(4, 1fr); } }
.wide .box { border: 1px solid var(--line); border-radius: 8px; padding: 4px 14px 8px; }
.wide .chip { display: inline-block; width: 12px; height: 12px; margin-right: 8px;
  border-radius: 3px; border: 1px solid light-dark(#3a3d42, #d3d7dd); }
.wide .meter { height: 12px; border-radius: 6px; margin-top: 3px; overflow: hidden;
  border: 1px solid var(--soft); }
.wide .meter span { display: block; height: 100%;
  background: light-dark(#1f5fbf, #8dbbff); }
.wide .row { margin: 12px 0; }
.wide .row .top { font-size: 16px; color: inherit; }
</style>
"""


def draw_table(columns, rows, left=(0,)):
    """Return an HTML table. Cells are escaped, unless they are already Html."""

    def cell(tag, place, value):
        side = ' class="left"' if place in left else ""
        text = value if isinstance(value, Html) else escape(str(value))
        return f"<{tag}{side}>{text}</{tag}>"

    head = "".join(cell("th", i, name) for i, name in enumerate(columns))
    body = "".join(
        "<tr>" + "".join(cell("td", i, value) for i, value in enumerate(row)) + "</tr>"
        for row in rows
    )
    return f'<div class="table"><table><tr>{head}</tr>{body}</table></div>'


def draw_panel(*parts):
    """Put HTML in one full-width card."""
    return f'{CSS}<section class="card wide">{"".join(parts)}</section>'


class Html(str):
    """Text that is already safe HTML."""


def one_line(text):
    """Text that shouldn't be split over two lines on a phone."""
    return Html(f'<span style="white-space:nowrap">{escape(text)}</span>')


def team_name(team):
    """A team's nickname, with a small square in its color."""
    return Html(
        f'<span style="white-space:nowrap"><span class="chip" '
        f'style="background:{team["color"]}"></span>{escape(team["nick"])}</span>'
    )
