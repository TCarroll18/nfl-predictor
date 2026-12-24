"""Work out what a game's breakdown says: where we differ most from the market, and why.

It only uses saved numbers and fixed sentences. It predicts nothing, and nothing here is
advice. Our spread comes from our win chance, so those two are one opinion, not two.
"""

from dataclasses import dataclass, field

import pandas as pd

from src.lines import GAP_LABELS, find_gap
from src.signals import BREAK_EVEN, NEW_QB, RUN, SPECIAL, UNDER, WIND, WINDY_KNOTS

MPH_PER_KNOT = 1.151
# To compare different kinds of gap, 4 points of spread or total count as much as 10
# percentage points of win chance. Those are the site's "big gap" sizes.
POINTS_PER_PERCENT = 4 / 10
CLEAR_POINTS = 2  # below this on both, and below CLEAR_PERCENT, there is no clear lean
CLEAR_PERCENT = 5

SIGNAL_NAMES = {
    WIND: "Strong wind",
    SPECIAL: "Better special teams",
    NEW_QB: "New starting quarterback",
    RUN: "Better run matchup",
}


@dataclass
class Extra:
    """Saved facts about one game that aren't part of its pick."""

    wind_knots: float = None  # from the last saved forecast, or None if there isn't one
    signals: list = field(default_factory=list)  # the tracked signals that are on
    backtest: dict = field(default_factory=dict)  # how gaps of each size did
    signal_tests: dict = field(default_factory=dict)

    @property
    def windy_mph(self):
        """The wind in mph if it is strong, or None."""
        if self.wind_knots is None or self.wind_knots < WINDY_KNOTS:
            return None
        return round(self.wind_knots * MPH_PER_KNOT)


@dataclass
class Gap:
    """One of our numbers beside the market's."""

    what: str  # "Win chance", "Spread" or "Total"
    ours: str
    market: str
    size: float  # points, or percentage points for the win chance
    lean: str  # which way we differ, in words
    group: str = ""  # such as "More than 4 points". The win chance has none.

    @property
    def weight(self):
        return self.size * POINTS_PER_PERCENT if self.what == "Win chance" else self.size

    @property
    def is_clear(self):
        # Rounded like the groups, so 2 isn't stored as 1.9999999999.
        limit = CLEAR_PERCENT if self.what == "Win chance" else CLEAR_POINTS
        return round(self.size, 6) >= limit

    @property
    def label(self):
        return GAP_LABELS.get(self.group, "")


# --- Our numbers and the market's -------------------------------------------


def show_spread(margin):
    """A team's spread, from how much it should win by. A favorite's is negative."""
    spread = round(-margin, 1)
    return "even" if spread == 0 else f"{spread:+.1f}".replace("-", "−")


def find_gaps(pick):
    """Return a Gap for each of our numbers that has a market number beside it."""
    gaps = []
    is_home = pick.pick is pick.home
    nick = pick.pick.nick
    if pick.market_prob is not None:
        ours, market = [p if is_home else 1 - p for p in (pick.home_prob, pick.market_prob)]
        size = 100 * abs(ours - market)
        higher = pick.pick if ours > market else pick.other
        gaps.append(
            Gap("Win chance", f"{ours:.1%}", f"{market:.1%}", size,
                f"we give the {higher.nick} {size:.1f} percentage points more than the market does")
        )  # fmt: skip
    lines = pick.forecast
    if lines is None:
        return gaps
    if lines.market_margin is not None:
        sign = 1 if is_home else -1
        size = abs(lines.margin - lines.market_margin)
        better = pick.home if lines.margin > lines.market_margin else pick.away
        gaps.append(
            Gap("Spread", f"{nick} {show_spread(sign * lines.margin)}",
                f"{nick} {show_spread(sign * lines.market_margin)}", size,
                f"we rate the {better.nick} {size:.1f} points better than the market does",
                find_gap(lines.margin, lines.market_margin))
        )  # fmt: skip
    # A total borrowed from the market isn't our number, so it has no gap.
    if lines.exact_market_total is not None and lines.total_used == "model":
        size = abs(lines.exact_total - lines.exact_market_total)
        way = "higher" if lines.exact_total > lines.exact_market_total else "lower"
        gaps.append(
            Gap("Total", f"{lines.exact_total:.1f}", f"{lines.exact_market_total:.1f}", size,
                f"ours is {size:.1f} points {way} than the market’s",
                find_gap(lines.exact_total, lines.exact_market_total))
        )  # fmt: skip
    return gaps


def strongest_lean(gaps):
    """Return the widest gap, or None if none of them is clear."""
    clear = [gap for gap in gaps if gap.is_clear]
    return max(clear, key=lambda gap: gap.weight) if clear else None


# --- The track record -------------------------------------------------------


def find_record(gap, backtest):
    """Return how gaps of this kind and size did in the backtest, or None."""
    return backtest.get(gap.what.lower(), {}).get("by_gap", {}).get(gap.group)


def beats_break_even(record):
    """Only if the whole 95% range is above the break-even rate."""
    return bool(record) and record["low"] is not None and record["low"] > BREAK_EVEN


# --- Saved wind and signals -------------------------------------------------


def last_before_kickoff(rows, keys, time_column):
    """Return the last saved row for each key, leaving out any from after kickoff."""
    saved = pd.to_datetime(rows[time_column], utc=True)
    rows = rows[saved < pd.to_datetime(rows["kickoff_utc"], utc=True)]
    return rows.groupby(keys, sort=False).tail(1).to_dict("records")


def collect_extras(games, forecasts=None, signals=None, backtest=None, signal_tests=None):
    """Return {game: Extra}. Anything that isn't saved yet is left empty."""
    extras = {game: Extra(backtest=backtest or {}, signal_tests=signal_tests or {}) for game in games}
    if forecasts is not None:
        for row in last_before_kickoff(forecasts, ["game_id"], "saved_at_utc"):
            if row["game_id"] in extras and pd.notna(row["wind_knots"]):
                extras[row["game_id"]].wind_knots = row["wind_knots"]
    if signals is not None:
        for row in last_before_kickoff(signals, ["game_id", "signal"], "logged_at_utc"):
            if row["game_id"] in extras and row["is_on"]:
                extras[row["game_id"]].signals.append(row)
    return extras


def describe_signal(row, pick):
    """Say which side a tracked signal points to, and its line."""
    has_line = pd.notna(row["line"])
    if row["side"] == UNDER:
        return f"points to under {row['line']:g}" if has_line else "points to the under"
    side = pick.home if row["side"] == pick.home.code else pick.away
    if not has_line:
        return f"points to the {side.nick} against the spread"
    margin = row["line"] if side is pick.home else -row["line"]
    return f"points to the {side.nick} at {show_spread(margin).removesuffix('.0')}"
