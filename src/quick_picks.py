"""Choose, save and grade the quick picks. The rules are in outputs/quick_picks_rules.md.

Everything here ranks numbers that are already logged. It predicts nothing, and no model uses
it. The log is public, so it never holds a prop's line, price, gap, score or rank.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.corners import VERSION as BOOSTED
from src.lines import GAPS, find_gap, find_result, name_side
from src.live import format_utc
from src.live_props import ACTIVE, EXPANDED, last_rows
from src.live_totals import INDOORS, injury_points, name_injuries
from src.picks import picks_for_week, size_effects, to_half
from src.prop_cards import most_common_lines
from src.prop_reasons import reasons_for
from src.prop_record import (
    DID_NOT_PLAY,
    PLAYED,
    SMALL,
    count_sides,
    find_break_evens,
    find_gap_size,
)
from src.top_receiver import VERSION as ADJUSTED

SETTINGS = Path("outputs/quick_picks_settings.json")
QUICK_LOG = Path("predictions/quick_picks_log.csv")
EASTERN = "America/New_York"
MARGIN = pd.Timedelta(minutes=5)  # a game this close to kickoff isn't listed, as in the other logs

TODAY, WEEK = "today", "week"
WINNER, SPREAD, TOTAL = "winner", "spread", "total"
PROPS = {
    "rushing_yards": "rushing yards",
    "receiving_yards": "receiving yards",
    "receptions": "catches",
    "passing_yards": "passing yards",
}
SUMMARY = "summary"  # one row per list, so an empty list is saved too

COLUMNS = [
    "logged_at_utc", "scope", "kind", "kickoff_utc", "season", "week", "game_id", "player",
    "player_id", "side", "ours", "market", "line_saved_at_utc", "reason",
    "games", "unconfirmed_qbs", "no_forecast", "out_of_date", "version", "code_commit",
]  # fmt: skip


@dataclass(frozen=True)
class Row:
    """One line of a list. Margins are the home team's, as in the other logs."""

    kind: str
    game_id: str
    kickoff: pd.Timestamp
    side: str  # a team code, "over" or "under"
    ours: float
    market: float  # the line, or the market's chance for a winner
    reason: str
    player: str = ""
    player_id: str = ""
    line_saved_at: str = ""

    @property
    def is_prop(self):
        return self.kind in PROPS


# --- Is it fresh? ---------------------------------------------------------------


def is_fresh(when, now, hours):
    """Whether something was saved in the last `hours`. Not knowing when counts as no."""
    if when is None or pd.isna(when) or when == "":
        return False
    return pd.Timedelta(0) <= now - pd.Timestamp(when) <= pd.Timedelta(hours=hours)


def fresh_games(log, column, now, hours):
    """The games whose newest saved row isn't blank and is under `hours` old."""
    if log is None or log.empty:
        return set()
    last = log.groupby("game_id").tail(1)
    return {
        row["game_id"]
        for row in last.to_dict("records")
        if pd.notna(row[column]) and is_fresh(row["saved_at_utc"], now, hours)
    }


# --- Reasons, from saved data only --------------------------------------------------


def about(size, unit="point"):
    """Such as "about 1 point"."""
    count = round(abs(size))
    return f"about {count} {unit}{'' if count == 1 else 's'}"


TEAM_REASONS = {
    "results": "better results",
    "home": "home field",
    "qb": "a quarterback edge",
    "missing": "a healthier lineup",
    "rest": "more rest",
    "plays": "better play-by-play numbers",
}


def team_reason(details, pick, side):
    """The two biggest saved factors that favor this team."""
    parts = details.get("log_odds_parts") if details else None
    if parts and pd.Timestamp(details["logged_at_utc"]) == pick.logged_at:
        found = [TEAM_REASONS[name] for size, name, _ in size_effects(parts, side is pick.home)
                 if size >= 1][:2]  # fmt: skip
        if found:
            text = " and ".join(found)
            return text[0].upper() + text[1:]
    return "Our numbers rate them higher overall" if side is pick.pick else "We expect a closer game than the market does"


def total_reason(saved, is_over, gap):
    """What moved our total toward this side, if it explains a third of the gap or more."""
    weather = saved["wind_points"] + saved["rain_points"]
    if weather < 0:
        names = [name for name in ["rain", "wind"] if saved[f"{name}_points"] < 0]
        verb = "takes" if len(names) == 1 else "take"
        text = f"{' and '.join(names).capitalize()} {verb} {about(weather)} off"
    else:
        text = f"Calm, dry weather adds {about(weather)}"
    passers = saved["qb_points"]
    moves = [
        (weather, text),
        (passers, f"This week’s quarterbacks {'add' if passers > 0 else 'take'} {about(passers)}"
                  f"{'' if passers > 0 else ' off'}"),
    ]  # fmt: skip
    for name, points in name_injuries(*injury_points(saved)):
        text = f"{name[0].upper()}{name[1:]} {'add' if points > 0 else 'take'} {about(points)}"
        moves.append((points, text if points > 0 else f"{text} off"))
    return biggest(moves, is_over, max(0.5, gap / 3)) or "From both teams’ scoring and efficiency"


def prop_reason(found, market, opponent_nick, is_over):
    """What moved this projection toward our side, if it is a tenth of his recent workload and
    efficiency or more.

    This is public, so it depends on our numbers and never on how far away the line is.
    """
    if not found:
        return "What drives it wasn’t saved"
    least = max(0.05 if market == "receptions" else 0.5, abs(found["role"]) / 10)

    def size(name):
        value = abs(found[name])
        unit = "catches" if market == "receptions" else "yard" if round(value) == 1 else "yards"
        return f"about {value:.1f} {unit}" if market == "receptions" else f"about {value:.0f} {unit}"

    def word(name, up, down):
        return f"{up if found[name] > 0 else down} {size(name)}{'' if found[name] > 0 else ' off'}"

    moves = [
        (found["injuries"], word("injuries", "Injuries to teammates add", "Injuries take")),
        (found["script"], word("script", "The expected game script adds", "The expected game script takes")),
        (found["opponent"], word("opponent", f"The {opponent_nick} defense adds",
                                 f"The {opponent_nick} defense takes")),
        (found["wind"], word("wind", "The wind forecast adds", "The wind forecast takes")),
    ]  # fmt: skip
    return biggest(moves, is_over, least) or f"Mostly recent workload and efficiency: {size('role')}"


def biggest(moves, is_up, least):
    """The text of the largest move in this direction, or "" if none is worth a line."""
    toward = [(size if is_up else -size, text) for size, text in moves]
    size, text = max(toward, key=lambda move: move[0])
    return text if size >= least else ""


# --- Choosing -------------------------------------------------------------------


def is_big(row):
    """Whether the gap is more than the site calls Toss-up or Small. A gap on the cutoff is."""
    if row.is_prop:
        return find_gap_size(row.ours, row.market, row.kind) != SMALL
    return find_gap(row.ours, row.market) != GAPS[0]


def score_row(row, usual_miss):
    """How far we are from the market, in average misses. Winners don't have one."""
    return abs(row.ours - row.market) / usual_miss[row.kind]


def rank(rows, usual_miss):
    """Largest score first. Equal ones go by game and player, so the order never changes."""
    return sorted(rows, key=lambda r: (-score_row(r, usual_miss), r.game_id, r.player, r.kind))


def choose_differences(rows, settings):
    """The top of the ranking, with a limit for each game and one for each player."""
    chosen, per_game, players = [], {}, set()
    for row in rank(rows, settings["usual_miss"]):
        if per_game.get(row.game_id, 0) >= settings["most_per_game"]:
            continue
        if row.is_prop and row.player_id in players:
            continue
        chosen.append(row)
        per_game[row.game_id] = per_game.get(row.game_id, 0) + 1
        if row.is_prop:
            players.add(row.player_id)
        if len(chosen) == settings["most_differences"]:
            break
    return chosen


def choose_winners(rows, settings):
    return sorted(rows, key=lambda r: (-r.ours, r.game_id))[: settings["most_winners"]]


def find_candidates(saved, teams, now, settings):
    """Return (winners, differences, counts) for every game that hasn't kicked off.

    `saved` holds the logs as tables: log, forecasts, details, winds, rain, props,
    prop_details, props_run and lines. Any of the last six can be missing.
    """
    hours = settings["fresh_hours"]
    log = saved["log"]
    season, week = max(log[["season", "week"]].itertuples(index=False, name=None))
    picks = picks_for_week(log, season, week, teams, {}, {}, now, saved["forecasts"])
    lines_updated = log.groupby("game_id")["line_file_updated_at_utc"].last()
    windy, rainy = (fresh_games(saved[name], column, now, hours)
                    for name, column in [("winds", "wind_knots"), ("rain", "chance")])  # fmt: skip
    winners, differences, good, counts = [], [], {}, []
    for pick in picks:
        if pick.kickoff <= now + MARGIN:
            continue
        game = pick.game_id
        count = {"kickoff": pick.kickoff, "unconfirmed": False, "no_forecast": False, "old": False}
        counts.append(count)
        if pick.away.qb_uncertain or pick.home.qb_uncertain:
            count["unconfirmed"] = True
            continue
        if not (is_fresh(pick.logged_at, now, hours) and is_fresh(lines_updated[game], now, hours)):
            count["old"] = True
            continue
        details = saved["details"].get(game)
        kickoff = pick.kickoff.tz_convert("UTC")
        if pick.market_prob is not None:
            home = pick.pick is pick.home
            ours, market = [p if home else 1 - p for p in (pick.home_prob, pick.market_prob)]
            winners.append(Row(WINNER, game, kickoff, pick.pick.code, ours, market,
                               team_reason(details, pick, pick.pick)))  # fmt: skip
        total = (saved["forecasts"].get(game) or {}).get("total_details") or {}
        has_weather = total.get("weather") == INDOORS or game in windy & rainy
        count["no_forecast"] = not has_weather
        if has_weather:
            good[game] = pick
        lines = pick.forecast
        if lines is None:
            continue
        if lines.market_margin is not None and lines.margin != lines.market_margin:
            side = pick.home if lines.margin > lines.market_margin else pick.away
            differences.append(Row(SPREAD, game, kickoff, side.code, lines.margin,
                                   lines.market_margin, team_reason(details, pick, side)))  # fmt: skip
        if (
            has_weather
            and lines.total_used == "model"
            and is_fresh(total.get("logged_at_utc"), now, hours)
            and lines.exact_market_total is not None
            and lines.exact_total != lines.exact_market_total
        ):
            is_over = lines.exact_total > lines.exact_market_total
            differences.append(Row(TOTAL, game, kickoff, "over" if is_over else "under",
                                   lines.exact_total, lines.exact_market_total,
                                   total_reason(total, is_over,
                                                abs(lines.exact_total - lines.exact_market_total))))  # fmt: skip
    differences += find_props(saved, good, teams, now, hours)
    return winners, [row for row in differences if is_big(row)], counts


def clears_without(row, line, reasons, unboosted, unadjusted):
    """Whether his numbers without our adjustments clear the smallest gap too, on the same side.

    So missing cornerbacks, or a top receiver who is out, can't create a pick by themselves. If a
    number that should be there is missing, it doesn't clear.
    """
    key, version = (row["game_id"], row["player_id"], row["market"]), row.get("version")
    numbers = []
    if version == BOOSTED or (version == ADJUSTED and (key in unboosted or (reasons or {}).get("corners_share"))):
        numbers.append(unboosted.get(key))
    if version == ADJUSTED:
        numbers.append(unadjusted.get(key))
    return all(
        number is not None
        and number != line
        and (number > line) == (row["projection"] > line)
        and find_gap_size(number, line, row["market"]) != SMALL
        for number in numbers
    )


def read_background(log):
    """Return {(game, player, market): the last number before kickoff}, for those still active."""
    if log is None:
        return {}
    keys = ["game_id", "player_id", "market"]
    last = last_rows(log, keys)
    return last[last["status"] == ACTIVE].set_index(keys)["projection"].to_dict()


def find_props(saved, picks, teams, now, hours):
    """The player props that qualify, in games that already do."""
    run = saved.get("props_run") or {}
    if saved.get("lines") is None or saved.get("props") is None:
        return []
    if not is_fresh(run.get("finished_at_utc"), now, hours):
        return []
    lines = saved["lines"]
    lines = lines[pd.to_datetime(lines["saved_at_utc"], utc=True) <= now]
    if lines.empty:
        return []
    common = most_common_lines(lines)
    last_save = lines[lines["matched"]].groupby("game_id")["saved_at_utc"].max()
    keys = ["game_id", "player_id", "market"]
    last = last_rows(saved["props"], keys)
    unboosted, unadjusted = (read_background(saved.get(name)) for name in ["unboosted", "unadjusted"])
    rows = []
    for row in last.to_dict("records"):
        market, game = row["market"], row["game_id"]
        line = common.get((game, row["player_id"], market), (None,))[0]
        if game not in picks or market not in PROPS or line is None:
            continue
        if row["status"] != ACTIVE or row["group"] == EXPANDED or row["projection"] == line:
            continue
        found = reasons_for(saved.get("prop_details") or {}, row)
        if not is_fresh(last_save[game], now, hours) or not clears_without(row, line, found, unboosted, unadjusted):
            continue
        is_over = row["projection"] > line
        rows.append(Row(market, game, picks[game].kickoff.tz_convert("UTC"), "over" if is_over else "under",
                        row["projection"], line,
                        prop_reason(found, market, teams[row["opponent"]]["nick"], is_over),
                        row["player"], row["player_id"], last_save[game]))  # fmt: skip
    return rows


# --- Saving ----------------------------------------------------------------------


def make_lists(saved, teams, settings, now):
    """Return {scope: (winners, differences, counts)}. Today's is left out if it has no games."""
    winners, differences, counts = find_candidates(saved, teams, now, settings)
    today = now.tz_convert(EASTERN).date()
    lists = {}
    for scope in [TODAY, WEEK]:
        def keep(kickoff):
            return scope == WEEK or kickoff.tz_convert(EASTERN).date() == today

        chosen = [count for count in counts if keep(count["kickoff"])]
        if chosen:
            lists[scope] = (
                choose_winners([row for row in winners if keep(row.kickoff)], settings),
                choose_differences([row for row in differences if keep(row.kickoff)], settings),
                chosen,
            )
    return lists


def make_log_rows(lists, season, week, version, code_commit, now):
    """Return the public rows. A prop keeps its side and our number, and nothing about the line.

    They are sorted by game and then player name, so the order says nothing about the ranking.
    """
    rows = []
    same = {"logged_at_utc": format_utc(now), "season": season, "week": week,
            "version": version, "code_commit": code_commit}  # fmt: skip
    for scope, (winners, differences, counts) in lists.items():
        rows.append(same | {
            "scope": scope, "kind": SUMMARY, "games": len(counts),
            "unconfirmed_qbs": sum(count["unconfirmed"] for count in counts),
            "no_forecast": sum(count["no_forecast"] for count in counts),
            "out_of_date": sum(count["old"] for count in counts),
        })  # fmt: skip
        for row in sorted(winners + differences, key=lambda r: (r.game_id, r.player, r.kind)):
            rows.append(same | {
                "scope": scope, "kind": row.kind, "kickoff_utc": format_utc(row.kickoff),
                "game_id": row.game_id, "player": row.player, "player_id": row.player_id,
                "side": row.side, "ours": round(row.ours, 6),
                "market": None if row.is_prop else round(row.market, 6),
                "line_saved_at_utc": row.line_saved_at, "reason": row.reason,
            })  # fmt: skip
    return pd.DataFrame(rows, columns=COLUMNS)


# --- Reading the log back ------------------------------------------------------------


def lines_used(rows, lines):
    """Keep only the prop lines each list was made from. Each game must have one list."""
    used = set(zip(rows["game_id"], rows["line_saved_at_utc"]))
    keys = zip(lines["game_id"], lines["saved_at_utc"])
    return lines[[key in used for key in keys]]


def read_rows(rows, lines):
    """Turn log rows back into a list, finding each prop's line. Returns (rows, props without one)."""
    props = rows[rows["kind"].isin(PROPS)]
    common = {} if lines is None or props.empty else most_common_lines(lines_used(props, lines))
    result, missing = [], 0
    for row in rows[rows["kind"] != SUMMARY].to_dict("records"):
        market = row["market"]
        if row["kind"] in PROPS:
            market = common.get((row["game_id"], row["player_id"], row["kind"]), (None,))[0]
            if market is None:
                missing += 1
                continue
        text = {name: "" if pd.isna(row[name]) else row[name]
                for name in ["reason", "player", "player_id", "line_saved_at_utc"]}  # fmt: skip
        result.append(Row(row["kind"], row["game_id"], pd.Timestamp(row["kickoff_utc"]), row["side"],
                          row["ours"], market, text["reason"], text["player"], text["player_id"],
                          text["line_saved_at_utc"]))  # fmt: skip
    return result, missing


def last_list(log, scope):
    """Return (its summary, its rows) for the newest list, or (None, None)."""
    if log is None:
        return None, None
    log = log[log["scope"] == scope]
    if log.empty:
        return None, None
    newest = log[log["logged_at_utc"] == log["logged_at_utc"].max()]
    return newest[newest["kind"] == SUMMARY].iloc[0].to_dict(), newest[newest["kind"] != SUMMARY]


def rows_that_count(log):
    """Today's rows from the last list saved before each game.

    If a game's last list left it out, none of its earlier rows count.
    """
    if log is None:
        return None
    log = log[log["scope"] == TODAY]
    logged = pd.to_datetime(log["logged_at_utc"], utc=True)
    days = logged.dt.tz_convert(EASTERN).dt.date
    lists = sorted(zip(logged[log["kind"] == SUMMARY], days[log["kind"] == SUMMARY]))
    keep = []
    for index, row in log.iterrows():
        if row["kind"] == SUMMARY:
            keep.append(False)
            continue
        kickoff = pd.Timestamp(row["kickoff_utc"])
        before = [when for when, day in lists if day == days[index] and when + MARGIN < kickoff]
        keep.append(bool(before) and before[-1] == logged[index])
    rows = log[pd.Series(keep, index=log.index, dtype=bool)]
    # A game that was moved to another day only counts once, on its last list.
    return rows[rows["logged_at_utc"] == rows.groupby("game_id")["logged_at_utc"].transform("max")]


# --- Grading ---------------------------------------------------------------------


def grade_row(row, scores, results):
    """Return (what happened, the result), or ("", "") if it isn't known yet."""
    if row.is_prop:
        players = results.get(row.game_id, {})
        if row.player_id not in players:
            return "", ""
        if players[row.player_id] is None:
            return DID_NOT_PLAY, ""
        return PLAYED, find_result(row.ours, row.market, players[row.player_id][row.kind])
    if row.game_id not in scores:
        return "", ""
    away, home = scores[row.game_id]
    if row.kind == WINNER:
        won = row.game_id.split("_")[3] if home > away else row.game_id.split("_")[2]
        return PLAYED, "tie" if home == away else "win" if won == row.side else "loss"
    actual = away + home if row.kind == TOTAL else home - away
    return PLAYED, find_result(row.ours, row.market, actual)


def grade_lists(log, scores, results, lines, break_even):
    """Return a table of every graded row: the ones whose result is known."""
    rows = rows_that_count(log)
    columns = ["kind", "game_id", "kickoff", "player", "side", "ours", "line", "status", "result",
               "break_even"]  # fmt: skip
    if rows is None or rows.empty:
        return pd.DataFrame(columns=columns)
    props = rows[rows["kind"].isin(PROPS)]
    rates = {}
    if lines is not None and len(props):
        used = lines_used(props, lines)
        if len(used):
            rates = find_break_evens(used, most_common_lines(used))
    graded = []
    for row in read_rows(rows, lines)[0]:
        status, result = grade_row(row, scores, results)
        if not status:
            continue
        rate = break_even
        if row.is_prop:
            over, under = rates.get((row.game_id, row.player_id, row.kind), (None, None))
            rate = over if row.side == "over" else under
        graded.append((row.kind, row.game_id, row.kickoff, row.player, row.side, row.ours,
                       row.market, status, result, None if row.kind == WINNER else rate))  # fmt: skip
    table = pd.DataFrame(graded, columns=columns)
    return table.astype({"ours": float, "line": float, "break_even": float})


def summarize(table):
    """How often the winners were right, beside the favorite, and the differences by kind."""
    winners = table[(table["kind"] == WINNER) & (table["result"] != "tie")]
    # Beside the betting favorite, only in games that had one.
    paired = winners[winners["line"] != 0.5]
    agreed = paired["line"] > 0.5
    favorite = paired.assign(result=["win" if (r == "win") == a else "loss"
                                     for r, a in zip(paired["result"], agreed)])  # fmt: skip
    rest = table[table["kind"] != WINNER]
    return {
        "winners": count_sides(winners),
        "winners_same_games": count_sides(paired),
        "favorite": count_sides(favorite),
        "all": count_sides(rest),
        "spread": count_sides(rest[rest["kind"] == SPREAD]),
        "total": count_sides(rest[rest["kind"] == TOTAL]),
        "props": count_sides(rest[rest["kind"].isin(PROPS)]),
        "did_not_play": int((rest["status"] == DID_NOT_PLAY).sum()),
    }


# --- Words -----------------------------------------------------------------------


def write_team_spread(margin):
    """A team's own spread from how much it wins by, to the half point the cards show."""
    if margin == 0:
        return "even"
    return f"{'−' if margin > 0 else '+'}{to_half(max(abs(margin), 0.5))}"


def describe_row(row, pick):
    """Return (what our side is, our number, the market's), as short text."""
    home, away = pick.home, pick.away
    if row.kind == WINNER:
        side = home if row.side == home.code else away
        ours, market = [
            round(100 * chance) if side is home else 100 - round(100 * (1 - chance))
            for chance in (row.ours, row.market)
        ]  # rounded as on the game cards, where the two teams add up to 100
        return side.nick, f"{ours}%", f"{market}%"
    if row.kind == SPREAD:
        sign = 1 if row.side == home.code else -1
        return (name_side(SPREAD, row.ours, row.market, home.nick, away.nick),
                write_team_spread(sign * row.ours), write_team_spread(sign * row.market))  # fmt: skip
    if row.kind == TOTAL:
        return (name_side(TOTAL, row.ours, row.market, home.nick, away.nick),
                to_half(row.ours), f"{row.market:g}")  # fmt: skip
    ours = f"{row.ours:.1f}" if row.kind == "receptions" else f"{row.ours:.0f}"
    return f"{row.player} {row.side} {row.market:g} {PROPS[row.kind]}", ours, f"{row.market:g}"


def load_settings(path=SETTINGS):
    return json.loads(Path(path).read_text())
