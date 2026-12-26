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
from src.live_totals import describe_moves
from src.status import EASTERN, clock

# How long a player who is newly out is marked "New", and how far back changes go.
NEW_FOR = pd.Timedelta(hours=24)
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
    # How far its missing regulars move its own spread, or None if it wasn't saved.
    missing_points: float = None
    change: str = ""  # how its chance, spread and QB changed over about a day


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
    # The same numbers before rounding. Margins are the home team's. None if no line.
    margin: float
    market_margin: float
    exact_total: float
    exact_market_total: float
    total_used: str  # "model", or "market" if the total was borrowed
    counts_injuries: bool = False  # whether the total does
    total_moves: str = ""  # such as "Rain and wind: −4 points"
    weather: str = ""  # what our total knows about the weather, or "" for the older total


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
    injury_times: str = ""  # when the injury reports and rosters were updated
    home_prob: float = 0.5  # before rounding
    market_prob: float = None  # the market's chance for the home team, or None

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


def size_effects(parts, home_is_pick):
    """Return (percentage points, name, value) for each part of a pick, most helpful first.

    A part's size is how much lower the pick's chance would be without it. The sizes
    overlap, so they don't add up to the total. A positive value favors the home team.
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
        effects.append((round(points), name, value))
    return sorted(effects, key=lambda effect: -effect[0])


def explain_pick(parts, home, away, home_is_pick):
    """Return the main reasons for the pick, and the biggest one against it."""
    effects = []
    for points, name, value in size_effects(parts, home_is_pick):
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
        effects.append((points, text))
    reasons = [effect for effect in effects if effect[0] >= 1][:3]
    worst = effects[-1]
    return reasons, worst if worst[0] <= -1 else None


def describe_hand(player):
    """Such as " (Set by hand: inactive, ankle)", or "" if the data gave his status."""
    return f" (Set by hand: {player['set_by_hand']})" if "set_by_hand" in player else ""


def describe_counted(player):
    """Say whether the main model counts him as missing."""
    if player["status"] == "Active":
        return "Not counted: he is playing"
    # Entries saved before the injury report only listed players who counted.
    default = 0.3 if player["status"] == "Questionable" else 1.0
    counted = player.get("counted", default)
    if counted == 0:
        return "Not counted: he plays under half the snaps"
    return "Counted" if counted == 1 else f"Counted at {counted:.0%}"


def describe_times(saved):
    """Say when the injury reports and rosters behind a prediction were updated."""
    if not saved or "injury_updated_at_utc" not in saved:
        return ""
    injuries, rosters = [
        pd.Timestamp(saved[f"{name}_updated_at_utc"]).tz_convert(EASTERN)
        for name in ["injury", "roster"]
    ]
    return (
        f"Injury reports updated {injuries:%a, %b} {injuries.day} at {clock(injuries)}. "
        f"Rosters updated {rosters:%a, %b} {rosters.day} at {clock(rosters)}."
    )


def write_margin(margin):
    """A team's own spread, such as "−2.3" if we favor it by 2.3 points."""
    spread = round(-margin, 1)
    return "even" if spread == 0 else f"{spread:+.1f}".replace("-", "−")


def describe_change(row, before, side, scores):
    """Say how a team's chance, spread and QB changed since an earlier prediction.

    This covers everything that changed, not only injuries. `before` comes from
    `earlier_predictions`, or is None for a game's first prediction. `scores` maps (game,
    time of the win prediction) to the home margin logged for it.
    """
    if before is None:
        return ""
    old, new = [100 * p["chosen_home_prob"] for p in (before, row)]
    if side == "away":
        old, new = 100 - old, 100 - new
    since = pd.Timestamp(before["logged_at_utc"]).tz_convert(EASTERN)
    since = f"Since {since:%a} {clock(since)}: "
    old_qb, new_qb = before[f"{side}_qb"], row[f"{side}_qb"]
    qb = "" if old_qb == new_qb else f" The assumed QB changed from {old_qb} to {new_qb}."
    if abs(new - old) < 0.05:
        return f"{since}no change in win chance or spread.{qb}"
    text = f"{since}win chance {old:.1f}% → {new:.1f}%"
    margins = [scores.get((p["game_id"], p["logged_at_utc"])) for p in (before, row)]
    if None not in margins:
        sign = 1 if side == "home" else -1
        text += ", spread " + " → ".join(write_margin(sign * margin) for margin in margins)
    return f"{text}.{qb}"


def describe_missing(players, season, now):
    """Put each missing player into words, with anyone newly out first."""
    lines = []
    for player in players:
        position = POSITIONS.get(player["position"], player["position"])
        this_season = player["last_season"] == season
        first_out = player.get("first_out_at_utc")
        when = f"week {player['last_week']}" if this_season else "last season"
        lines.append(
            {
                "name": player["name"],
                "note": f"{position}, {player['status'].lower()}{describe_hand(player)}, last played {when}",
                "counted": describe_counted(player),
                "counts": not describe_counted(player).startswith("Not"),
                "is_new": bool(first_out) and now - pd.Timestamp(first_out) < NEW_FOR,
            }
        )
    return sorted(lines, key=lambda line: not line["is_new"])


def color_distance(first, second):
    """A rough measure of how different two colors look, from 0 to about 765."""
    a, b = [[int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in (first, second)]
    mean_red = (a[0] + b[0]) / 2
    red, green, blue = [(x - y) ** 2 for x, y in zip(a, b)]
    return math.sqrt(
        (2 + mean_red / 256) * red + 4 * green + (2 + (255 - mean_red) / 256) * blue
    )


def brightness(color):
    """How bright a color looks, from 0 for black to 1 for white (the WCAG formula)."""
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def stand_out(color, background):
    """Darken or lighten a color until it has 3 to 1 contrast with the background."""
    target = 0 if brightness(background) > 0.5 else 255
    for step in range(0, 101, 4):
        parts = [int(color[i : i + 2], 16) for i in (1, 3, 5)]
        mixed = "#" + "".join(f"{round(p + (target - p) * step / 100):02x}" for p in parts)
        light, dark = sorted([brightness(mixed), brightness(background)], reverse=True)
        if (light + 0.05) / (dark + 0.05) >= 3:
            return mixed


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
    total, details = saved["total"], saved.get("total_details")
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
        margin=saved["home_margin"],
        market_margin=None if pd.isna(line) else line,
        exact_total=total,
        exact_market_total=None if pd.isna(market_total) else market_total,
        total_used=saved.get("total_used", "model"),
        total_moves=describe_moves(details) if details else "",
        counts_injuries=bool(details) and pd.notna(details.get("offense_points")),
        weather=details["weather"] if details else "",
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


def make_pick(row, teams, details, scores, now, forecasts, before=None, margins=None):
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
            note, uncertain, describe_missing(missing, row["season"], now), colors[side],
            (saved or {}).get("missing_points", {}).get(code),
            describe_change(row, before, side, margins or {}),
        )  # fmt: skip
    home, away = sides["home"], sides["away"]
    pick, other = (home, away) if home_is_pick else (away, home)

    has_line = not (pd.isna(row["home_moneyline"]) or pd.isna(row["away_moneyline"]))
    favorite, favorite_chance, gap, market = None, 50, 0, None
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
        injury_times=describe_times(saved),
        home_prob=home_prob, market_prob=market,
    )  # fmt: skip


def list_weeks(log):
    """Every logged (season, week), newest first."""
    weeks = log[["season", "week"]].drop_duplicates()
    return sorted(weeks.itertuples(index=False, name=None), reverse=True)


def earlier_predictions(log):
    """Return {game: the prediction to compare with the one that counts}.

    That is the last one logged at least 24 hours before it, or else the game's
    first one. A game with only one prediction is left out.
    """
    log = log.assign(logged=pd.to_datetime(log["logged_at_utc"], utc=True))
    log = log[log["logged"] < pd.to_datetime(log["kickoff_utc"], utc=True)]
    result = {}
    for game, rows in log.groupby("game_id", sort=False):
        if len(rows) > 1:
            old_enough = rows[rows["logged"] <= rows["logged"].iloc[-1] - NEW_FOR]
            chosen = old_enough.iloc[-1] if len(old_enough) else rows.iloc[0]
            result[game] = chosen.to_dict()
    return result


def picks_for_week(log, season, week, teams, details, scores, now, forecasts=None, score_log=None):
    """Return one Pick per game, in kickoff order.

    Only the last prediction logged before kickoff counts. `forecasts` maps each
    game to its row in the score log. `score_log` is all of it, to show what changed.
    """
    before = earlier_predictions(log)
    margins = {}
    if score_log is not None:
        keys = zip(score_log["game_id"], score_log["win_logged_at_utc"])
        margins = dict(zip(keys, score_log["home_margin"]))
    log = predictions_that_count(log)
    log = log[(log["season"] == season) & (log["week"] == week)]
    log = log.sort_values(["kickoff_utc", "game_id"])
    # Empty notes are read as missing values, so make them empty text.
    log = log.fillna({"home_qb_flags": "", "away_qb_flags": ""})
    return [
        make_pick(
            row, teams, details, scores, now, forecasts or {}, before.get(row["game_id"]), margins
        )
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
    """Return (heading, picks) pairs: games to play first, then started, then finished."""
    order = ["upcoming", "started", "final"]
    names = {"upcoming": "", "started": "Started: ", "final": "Finished: "}
    groups = {}
    for pick in sorted(picks, key=lambda pick: order.index(pick.status)):
        heading = f"{names[pick.status]}{pick.kickoff:%A, %B} {pick.kickoff.day}"
        groups.setdefault(heading, []).append(pick)
    return list(groups.items())
