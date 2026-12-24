"""Turn the logged predictions into what the picks page shows.

Nothing here predicts anything. It reads the log, the saved reasons and the
final scores, and puts them into plain words.
"""

import math
from dataclasses import dataclass, field

import pandas as pd

from src.evaluate import betting_baseline
from src.lines import GAP_LABELS, find_gap
from src.live import NO_FINAL_STATUS, predictions_that_count

BIG_GAP = 10  # points between the model and the betting market
BIG_LINE_GAP = 4  # points of spread or total, as in the widest group on the Track record page

POSITIONS = {
    "OL": "offensive line", "T": "offensive line", "G": "offensive line",
    "C": "offensive line", "WR": "receiver", "TE": "tight end",
    "RB": "running back", "FB": "running back", "DL": "defensive line",
    "DE": "defensive line", "DT": "defensive line", "NT": "defensive line",
    "LB": "linebacker", "DB": "defensive back", "CB": "defensive back",
    "S": "defensive back", "FS": "defensive back", "SS": "defensive back",
}  # fmt: skip


@dataclass
class Side:
    """One team in a game."""

    code: str
    name: str
    nick: str
    chance: int  # whole percent, and the two sides add up to 100
    qb: str
    qb_note: str  # why the QB is uncertain or new, or ""
    qb_uncertain: bool
    missing: list = field(default_factory=list)
    color: str = "#666666"


@dataclass
class Forecast:
    """The predicted score, and our margin and total beside the market's."""

    score: str
    spread: str
    market_spread: str
    total: str
    market_total: str
    margin_range: str
    total_range: str
    spread_gap: float  # points between our number and the market's, or None if no line
    total_gap: float
    spread_label: str  # such as "Strong", from the gap to the market, or "" if no line
    total_label: str


@dataclass
class Pick:
    game_id: str
    kickoff: pd.Timestamp  # Eastern time
    away: Side
    home: Side
    pick: Side
    other: Side
    confidence: str
    favorite: Side  # the betting favorite, or None if even or no line
    favorite_chance: int
    has_line: bool
    gap: int  # points between the model and the market
    models: list  # (name, team nickname, chance)
    reasons: list
    against: str
    logged_at: pd.Timestamp
    final_injuries: bool
    status: str  # "upcoming", "started" or "final"
    score: tuple  # (away, home), or None
    result: str  # "right", "wrong", "tie" or ""
    forecast: Forecast = None  # None if no score was logged for this prediction

    @property
    def disagrees(self):
        return self.favorite is not None and self.favorite is not self.pick


def confidence_label(chance):
    """Label the pick's chance, using the same whole number the page shows."""
    if chance < 55:
        return "Toss-up"
    if chance < 65:
        return "Lean"
    if chance <= 75:
        return "Confident"
    return "Strong"


def explain_qb(flags, reason, corrected=False):
    """Turn the log's notes about a QB into plain words.

    Returns the note, and whether it is uncertain that he will start. A new
    starter alone is worth a note, but isn't uncertain. `corrected` means a person
    chose him, which settles every doubt except that he can't play.
    """
    notes, uncertain = [], False
    for flag in [part.strip() for part in str(flags or "").split(";") if part.strip()]:
        if flag.startswith("last game: "):
            notes.append(f"{flag.removeprefix('last game: ')} started the last game")
            continue
        if corrected and not flag.startswith("he is "):
            continue
        uncertain = True
        if flag.startswith("schedule says "):
            notes.append(f"another source lists {flag.removeprefix('schedule says ')}")
        elif flag == "Questionable":
            notes.append("listed as questionable")
        elif flag == "not on the active roster":
            notes.append("not on the active roster when this was logged")
        elif flag == NO_FINAL_STATUS:
            notes.append("on the injury report without a final status")
        else:
            notes.append(flag)
    if corrected:
        notes.append(str(reason))
    elif "(" in str(reason):  # such as "depth chart #2 (Joe Smith is Out)"
        notes.append(str(reason).split("(", 1)[1].rstrip(")"))
    return "; ".join(notes), uncertain


def chance_from(log_odds):
    return 1 / (1 + math.exp(-log_odds))


def explain_pick(parts, home, away, home_is_pick):
    """Return the main reasons for the pick, and the biggest one against it.

    Each reason's size is how much lower the pick's chance would be without it.
    The sizes overlap, so they don't add up to the total.
    """
    groups = {
        "results": parts["elo_log_odds"],
        "home": parts["home_field"],
        "qb": parts["qb_change"],
        "missing": parts["missing_regulars"],
        "rest": parts["rest_gap"],
        # Shown together: they overlap, and alone the defense number is misleading.
        "plays": parts["off_epa_gap"] + parts["def_epa_gap"] + parts["run_matchup"],
    }
    total = sum(groups.values())
    sign = 1 if home_is_pick else -1
    effects = []
    for name, value in groups.items():
        points = 100 * (chance_from(sign * total) - chance_from(sign * (total - value)))
        helped, hurt = (home, away) if value > 0 else (away, home)
        text = {
            "results": f"The {helped} have the better results, with recent games counting most",
            "home": f"The {helped} are playing at home",
            "qb": f"The quarterback matchup favors the {helped}, "
            "compared with who each team has been playing",
            "missing": f"The {hurt} are missing more of their usual lineup than normal, "
            f"compared with the {helped}",
            "rest": f"The {helped} have had more rest",
            "plays": f"Play-by-play numbers for both teams lean toward the {helped}",
        }[name]
        effects.append((round(points), text))
    effects.sort(key=lambda effect: -effect[0])
    reasons = [effect for effect in effects if effect[0] >= 1][:3]
    worst = effects[-1]
    return reasons, worst if worst[0] <= -1 else None


def describe_missing(players, season):
    """Put each missing player into words."""
    lines = []
    for player in players:
        position = POSITIONS.get(player["position"], player["position"])
        this_season = player["last_season"] == season
        when = f"week {player['last_week']}" if this_season else "last season"
        lines.append(
            {
                "name": player["name"],
                "note": f"{position}, {player['status'].lower()}, last played {when}",
            }
        )
    return lines


def color_distance(first, second):
    """A rough measure of how different two colors look, from 0 to about 765."""
    a, b = [[int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in (first, second)]
    mean_red = (a[0] + b[0]) / 2
    red, green, blue = [(x - y) ** 2 for x, y in zip(a, b)]
    return math.sqrt(
        (2 + mean_red / 256) * red + 4 * green + (2 + (255 - mean_red) / 256) * blue
    )


def choose_colors(away, home):
    """Use both main colors, unless they are too alike to tell apart."""
    if color_distance(away["color"], home["color"]) >= 200:
        return away["color"], home["color"]
    options = [(away["color2"], home["color"]), (away["color"], home["color2"])]
    return max(options, key=lambda pair: color_distance(*pair))


def to_half(number):
    """Round to the nearest half point, and write whole numbers without a decimal."""
    rounded = math.floor(2 * number + 0.5) / 2
    return f"{rounded:g}"


def write_spread(favorite, margin):
    """Such as "Texans −5.5". A favorite is always ahead by at least half a point."""
    return f"{favorite.nick} −{to_half(max(margin, 0.5))}"


def make_forecast(row, saved, home, away, home_is_pick):
    """Put a logged score into words, or return None if it isn't for this pick."""
    if saved is None or abs(saved["chosen_home_prob"] - row["chosen_home_prob"]) > 1e-9:
        return None  # it belongs to an earlier prediction
    if (saved["home_points"] > saved["away_points"]) != home_is_pick:
        return None  # never show a score that contradicts the pick
    sides = [(away, saved["away_points"]), (home, saved["home_points"])]
    sides.sort(key=lambda side: -side[1])
    pick, other = sides[0][0], sides[1][0]

    margin, reach = abs(saved["home_margin"]), saved["margin_range"]
    low = margin - reach
    worst = f"{pick.nick} by {low:.0f}" if low >= 0 else f"{other.nick} by {-low:.0f}"
    line, market_total = saved["market_spread_line"], saved["market_total_line"]
    if pd.isna(line):
        market_spread = "None yet"
    elif line == 0:
        market_spread = "Even"
    else:
        market_spread = write_spread(home if line > 0 else away, abs(line))
    total = saved["total"]
    return Forecast(
        score=", ".join(f"{side.nick} {points}" for side, points in sides),
        spread=write_spread(pick, margin),
        market_spread=market_spread,
        total=to_half(total),
        market_total="None yet" if pd.isna(market_total) else to_half(market_total),
        margin_range=f"{pick.nick} by {margin + reach:.0f} to {worst}",
        total_range=f"{max(0, total - saved['total_range']):.0f} to "
        f"{total + saved['total_range']:.0f} points",
        spread_gap=None if pd.isna(line) else round(abs(saved["home_margin"] - line), 6),
        total_gap=None if pd.isna(market_total) else round(abs(total - market_total), 6),
        spread_label=GAP_LABELS.get(find_gap(saved["home_margin"], line), ""),
        total_label=GAP_LABELS.get(find_gap(total, market_total), ""),
    )


def grade(row, scores, now, home_is_pick):
    """Return a game's status, its final score and whether the pick was right."""
    score = scores.get(row["game_id"])
    if score is not None:
        away, home = score
        if away == home:
            return "final", score, "tie"
        return "final", score, "right" if (home > away) == home_is_pick else "wrong"
    started = pd.Timestamp(row["kickoff_utc"]) <= now
    return ("started" if started else "upcoming"), None, ""


def make_pick(row, teams, details, scores, now, forecasts):
    """Build everything one card shows."""
    home_prob = row["chosen_home_prob"]
    home_is_pick = home_prob >= 0.5
    home_chance = round(100 * home_prob)
    away_chance = 100 - home_chance

    saved = details.get(row["game_id"])
    if saved is not None and saved["logged_at_utc"] != row["logged_at_utc"]:
        saved = None  # the reasons belong to an earlier prediction
    info = {side: teams[row[f"{side}_team"]] for side in ["away", "home"]}
    colors = dict(zip(["away", "home"], choose_colors(info["away"], info["home"])))
    sides = {}
    for side, chance in [("away", away_chance), ("home", home_chance)]:
        code = row[f"{side}_team"]
        note, uncertain = explain_qb(
            row[f"{side}_qb_flags"],
            row[f"{side}_qb_reason"],
            row[f"{side}_qb_changed_by_user"],
        )
        missing = saved["missing"].get(code, []) if saved else []
        sides[side] = Side(
            code, info[side]["name"], info[side]["nick"], chance, row[f"{side}_qb"],
            note, uncertain, describe_missing(missing, row["season"]), colors[side],
        )  # fmt: skip
    home, away = sides["home"], sides["away"]
    pick, other = (home, away) if home_is_pick else (away, home)

    has_line = not (pd.isna(row["home_moneyline"]) or pd.isna(row["away_moneyline"]))
    favorite, favorite_chance, gap = None, 50, 0
    if has_line:
        market = float(betting_baseline(row))
        gap = round(100 * abs(market - home_prob))
        favorite_chance = round(100 * max(market, 1 - market))
        if market != 0.5:
            favorite = home if market > 0.5 else away

    models = []
    for label, column in [
        ("Main model (used for the pick)", "chosen_home_prob"),
        ("Simpler model", "default_home_prob"),
        ("Injury-focused model", "challenger_home_prob"),
    ]:
        prob = row[column]
        side = home if prob >= 0.5 else away
        models.append((label, side.nick, round(100 * max(prob, 1 - prob))))

    reasons, against = [], None
    if saved:
        reasons, against = explain_pick(
            saved["log_odds_parts"], home.nick, away.nick, home_is_pick
        )
    status, score, result = grade(row, scores, now, home_is_pick)
    return Pick(
        game_id=row["game_id"],
        kickoff=pd.Timestamp(row["kickoff_utc"]).tz_convert("America/New_York"),
        away=away, home=home, pick=pick, other=other,
        confidence=confidence_label(pick.chance),
        favorite=favorite, favorite_chance=favorite_chance, has_line=has_line, gap=gap,
        models=models, reasons=reasons, against=against,
        logged_at=pd.Timestamp(row["logged_at_utc"]).tz_convert("America/New_York"),
        final_injuries=bool(
            row["home_final_injury_statuses"] and row["away_final_injury_statuses"]
        ),
        status=status, score=score, result=result,
        forecast=make_forecast(
            row, forecasts.get(row["game_id"]), home, away, home_is_pick
        ),
    )  # fmt: skip


def list_weeks(log):
    """Every logged (season, week), newest first."""
    weeks = log[["season", "week"]].drop_duplicates()
    return sorted(weeks.itertuples(index=False, name=None), reverse=True)


def picks_for_week(log, season, week, teams, details, scores, now, forecasts=None):
    """Return one Pick per game, in kickoff order.

    Only the last prediction logged before kickoff counts. `forecasts` maps each
    game to its row in the score log.
    """
    log = predictions_that_count(log)
    log = log[(log["season"] == season) & (log["week"] == week)]
    log = log.sort_values(["kickoff_utc", "game_id"])
    # Empty notes are read as missing values, so make them empty text.
    log = log.fillna({"home_qb_flags": "", "away_qb_flags": ""})
    return [
        make_pick(row, teams, details, scores, now, forecasts or {})
        for row in log.to_dict("records")
    ]


def biggest_disagreements(picks):
    """Different winners first, then the widest gaps of 10 points or more."""
    chosen = [pick for pick in picks if pick.disagrees or pick.gap >= BIG_GAP]
    return sorted(chosen, key=lambda pick: (not pick.disagrees, -pick.gap))


def biggest_line_gaps(picks, what):
    """Spreads or totals more than 4 points from the market's, widest first.

    `what` is "spread" or "total". The gaps are measured before rounding.
    """
    gaps = [(getattr(pick.forecast, f"{what}_gap", None) or 0, pick) for pick in picks]
    chosen = [(gap, pick) for gap, pick in gaps if gap > BIG_LINE_GAP]
    return [pick for gap, pick in sorted(chosen, key=lambda pair: -pair[0])]


def most_confident(picks):
    chosen = [pick for pick in picks if pick.confidence in ("Confident", "Strong")]
    return sorted(chosen, key=lambda pick: -pick.pick.chance)


def group_by_day(picks):
    """Return (heading, picks) pairs: days still to play first, then finished."""
    groups = {}
    for pick in sorted(picks, key=lambda pick: pick.status == "final"):
        day = f"{pick.kickoff:%A, %B} {pick.kickoff.day}"
        heading = f"Finished: {day}" if pick.status == "final" else day
        groups.setdefault(heading, []).append(pick)
    return list(groups.items())
