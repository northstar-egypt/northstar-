"""Ask's answers to questions about teams and matches (services/team_reader.py reads them).

Every number comes from what the Match insights screen already runs on the `match` table:

- the **team rating** (ml/pro/team_rating.py, walk-forward, xG): a club's attack (xG it
  creates per match on a neutral pitch) and defence (xG it allows), and, for two clubs, the
  chances of each result;
- the **match insights** engine (ml/pro/insights.py): each match against what was expected
  before it, goals against xG, points against expected points, and the cards that stand out.

The wording is here; no number is written by a model. Like the insights screen, these answers
are for scouts and federation staff only. A club, league or season with no matches on record is
said so, with what is on record.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.match import Match
from app.models.organization import Organization
from app.services import arabic, insights, pro_leaders, team_reader
from app.services.access import Caller
from app.services.insights import engine
from ml.pro import team_rating  # noqa: E402  (insights puts ml/ on the path)

TOP = 5
BLEND_XG_SHARE = 0.5  # ml/README.md, "Team rating": chosen on the tuning seasons
BLEND_HALF_LIFE = 15
MAX_MATCHES = 20

ASPECT_WORDS = {
    "attack": ("attack (xG created per match, neutral pitch)", "الهجوم (أهداف متوقعة يصنعها في الماتش، على ملعب محايد)"),
    "defence": ("defence (xG allowed per match, neutral pitch)", "الدفاع (أهداف متوقعة يسمح بها في الماتش، على ملعب محايد)"),
    "finishing": ("finishing (goals against xG)", "إنهاء الفرص (الأهداف مقابل الأهداف المتوقعة)"),
    "goals_against": ("goals conceded against xG allowed", "الأهداف المستقبلة مقابل المتوقعة"),
    "points": ("points against expected points", "النقاط مقابل النقاط المتوقعة"),
    "late_goals": ("goals conceded in the last 15 minutes", "الأهداف المستقبلة في آخر 15 دقيقة"),
    None: ("overall strength (attack minus defence)", "القوة العامة (الهجوم ناقص الدفاع)"),
}
SURENESS = {"clear": ("clear", "واضح"), "worth watching": ("worth watching", "يستحق المتابعة"),
            None: ("within chance", "في حدود الصدفة")}
MISSING = {
    "player_events": (
        "FootyStats does not publish passes, tackles, dribbles or any other on-ball event, for "
        "players or for teams, so no screen here has them and Ask cannot answer this.",
        "FootyStats لا تنشر التمريرات ولا الالتحامات ولا المراوغات ولا أي حدث بالكرة، لا للاعبين ولا "
        "للفرق، فمفيش شاشة هنا فيها الأرقام دي وAsk مش هيقدر يجاوب.",
    ),
    "team_events": (
        "Possession, shots and cards are in the match data, but no team screen here uses them yet, "
        "so Ask does not answer them rather than give numbers no screen shows.",
        "الاستحواذ والتسديدات والكروت موجودة في بيانات الماتشات، لكن مفيش شاشة للفرق بتستخدمها لسه، "
        "فAsk مش بيجاوب عليها عشان ما يديش أرقام مش ظاهرة في أي شاشة.",
    ),
    "competitions": (
        "Only league matches of the loaded leagues are on record: no cups, European competitions "
        "or titles, so Ask cannot answer this.",
        "المسجل ماتشات الدوري بس للدوريات المحملة: مفيش كاسات ولا بطولات أوروبية ولا ألقاب، فAsk مش "
        "هيقدر يجاوب.",
    ),
    "players": (
        "Team answers are about clubs: their chances, goals and results. Who plays for a club or in "
        "which position is not in the match data; ask about a player by name, or use Search.",
        "إجابات الفرق عن الأندية: فرصها وأهدافها ونتايجها. مين بيلعب في نادي أو في أنهي مركز مش في "
        "بيانات الماتشات؛ اسأل عن لاعب باسمه، أو استخدم البحث.",
    ),
    "off_pitch": (
        "Transfers, managers, injuries and money are not in the match data, so Ask cannot answer this.",
        "الانتقالات والمدربين والإصابات والفلوس مش في بيانات الماتشات، فAsk مش هيقدر يجاوب.",
    ),
}
CAN_DO = (
    "About teams, Ask can answer: how strong a club's attack or defence is, whether it is doing "
    "better or worse than expected (finishing, goals conceded, points, late goals), which of its "
    "matches went a certain way, which club in a league is best or worst at one of these, and "
    "the chances of each result between two clubs."
)
CAN_DO_AR = (
    "عن الفرق، Ask يقدر يجاوب: هجوم أو دفاع نادي قوي قد إيه، وهل هو أحسن ولا أسوأ من المتوقع (إنهاء "
    "الفرص، الأهداف المستقبلة، النقاط، الأهداف المتأخرة)، وأنهي ماتشات بتاعته خلصت بشكل معين، وأنهي "
    "نادي في الدوري الأحسن أو الأسوأ في حاجة منهم، وفرص كل نتيجة بين ناديين."
)


class _Unanswered(Exception):
    """The question cannot be answered as asked: the message says why, in its language."""


def _say(ar: bool, english: str, arabic_text: str) -> str:
    return arabic_text if ar else english


def _n(x: float, places: int = 1) -> str:
    return f"{x:.{places}f}"


def _signed(x: float) -> str:
    return f"{x:+.1f}"


# ------------------------------------------------------------------------- the data


@dataclass
class _League:
    competition: str
    season: str
    seasons: list[str]  # newest first
    games: list[engine.Game]
    names: dict
    expected: dict
    rows: dict  # team id -> its TeamMatch rows in `season`
    model: team_rating.TeamStrengthModel  # as it stood at the end of `season`
    rated: list  # team_rating.Match rows up to the end of `season`
    fitted_on: set


def _display(name: str, ar: bool) -> str:
    """A club's name in the answer's language: an Arabic name on record is given in English in an
    English answer when team_reader knows the club ("الزمالك" is Zamalek), else as it is."""
    if ar or not arabic.is_arabic(name):
        return name
    plain = arabic.normalise(name)
    return next((club for club, pattern in team_reader._CLUB_PATTERNS if pattern.fullmatch(plain)), name)


def _competition_label(competition: str, ar: bool) -> str:
    return arabic.LEAGUES.get(competition, competition) if ar else competition


def _on_record(db: Session) -> list[tuple[str, int]]:
    """(competition, latest kickoff as unix) for every competition with matches, latest first."""
    rows = db.execute(select(Match.competition, func.max(Match.kickoff)).group_by(Match.competition)).all()
    return sorted(((c, int(k.timestamp())) for c, k in rows), key=lambda r: -r[1])


def clubs_on_record(db: Session) -> dict[str, re.Pattern]:
    """Clubs with matches that team_reader.CLUBS does not already know, by their full name."""
    names = db.execute(select(Organization.name).where(
        Organization.id.in_(select(Match.home_organization_id).distinct()))).scalars()
    known = [pattern for _, pattern in team_reader._CLUB_PATTERNS]
    return {
        name: re.compile(rf"(?<!\w){re.escape(arabic.normalise(name))}(?!\w)", re.I)
        for name in names if name and not any(p.search(arabic.normalise(name)) for p in known)
    }


def _club_ids(db: Session, name: str) -> list[tuple]:
    """Clubs with matches whose name is the club the reader found: (id, name, latest competition)."""
    pattern = dict(team_reader._CLUB_PATTERNS).get(name)
    rows = db.execute(
        select(Organization.id, Organization.name).where(
            Organization.id.in_(select(Match.home_organization_id).distinct()))
    ).all()
    found = [(i, n) for i, n in rows
             if (pattern.search(arabic.normalise(n)) if pattern else n.lower() == name.lower())]
    # The club whose whole name is the one asked about first, then the shortest name.
    found.sort(key=lambda c: (not (pattern and pattern.fullmatch(arabic.normalise(c[1]))), len(c[1])))
    out = []
    for club_id, club_name in found:
        latest = db.execute(
            select(Match.competition).where((Match.home_organization_id == club_id)
                                            | (Match.away_organization_id == club_id))
            .order_by(Match.kickoff.desc()).limit(1)).scalar()
        out.append((club_id, club_name, latest))
    return out


def _pick_season(seasons: list[str], season: str | None, ar: bool) -> str:
    if season is None:
        return seasons[0]
    if season == "previous":
        if len(seasons) < 2:
            raise _Unanswered(_say(ar, f"Only one season is on record ({seasons[0]}), so there is no previous one.",
                                   f"فيه موسم واحد بس متسجل ({seasons[0]})، فمفيش موسم قبله."))
        return seasons[1]
    if season not in seasons:
        raise _Unanswered(_say(ar, f"No matches for {season}. Seasons on record: {', '.join(seasons)}.",
                               f"مفيش ماتشات لموسم {season}. المواسم المتسجلة: {'، '.join(seasons)}."))
    return season


def _league(db: Session, competition: str, season: str | None, ar: bool,
            club_id=None) -> _League:
    matches = list(db.execute(select(Match).where(Match.competition == competition)
                              .order_by(Match.kickoff)).scalars())
    games = insights._games(matches)
    seasons = sorted({g.season for g in games if club_id is None or club_id in (g.home, g.away)}, reverse=True)
    season = _pick_season(seasons, season, ar)
    expected = engine.expectations(games)
    # The rating at the end of `season`: the same walk the insights' expectations take.
    rated = [team_rating.Match(g.season, g.kickoff_unix, g.home, g.away, g.home_goals, g.away_goals,
                               max(g.home_xg, 0.0), max(g.away_xg, 0.0)) for g in games]
    order = team_rating.season_order(rated)
    constants = team_rating.fit_constants(rated, set(order[:-1]) or set(order), "xg")
    upto = set(order[:order.index(season) + 1])
    rated = [m for m in rated if m.season in upto]
    _, model = team_rating.walk_forward(rated, engine.HALF_LIFE, engine.PULL, constants, "xg")
    names = dict(db.execute(select(Organization.id, Organization.name).where(
        Organization.id.in_({t for g in games for t in (g.home, g.away)}))).all())
    names = {i: _display(n, ar) for i, n in names.items()}
    return _League(competition, season, seasons, games, names, expected,
                   engine.league_rows(games, expected, season), model, rated, set(order[:-1]) or set(order))


def _measures(lg: _League) -> dict[str, dict]:
    """aspect -> team -> (value, expected or None, z or None, sample). Lower is better for
    defence, goals_against and late_goals; z is None where no chance model applies."""
    out: dict[str, dict] = {k: {} for k in (*team_reader.ASPECTS, None)}
    league_late = [sum(r.late_against for r in rs if r.late_against is not None) for rs in lg.rows.values()]
    league_conceded = [sum(r.goals_against for r in rs if r.late_against is not None) for rs in lg.rows.values()]
    share = sum(league_late) / sum(league_conceded) if sum(league_conceded) else float("nan")
    for team, rs in lg.rows.items():
        if not rs:
            continue
        attack, defence = lg.model.rating(team)
        out["attack"][team] = (attack, None, None, len(rs))
        out["defence"][team] = (defence, None, None, len(rs))
        out[None][team] = (attack - defence, None, None, len(rs))
        goals, xg = sum(r.goals_for for r in rs), sum(r.xg_for for r in rs)
        conceded, xga = sum(r.goals_against for r in rs), sum(r.xg_against for r in rs)
        points, xpts = sum(r.points for r in rs), sum(r.expected_points for r in rs)
        variance = sum(r.points_variance for r in rs)
        out["finishing"][team] = (goals, xg, (goals - xg) / math.sqrt(xg) if xg > 0 else None, len(rs))
        out["goals_against"][team] = (conceded, xga, (conceded - xga) / math.sqrt(xga) if xga > 0 else None, len(rs))
        out["points"][team] = (points, xpts, (points - xpts) / math.sqrt(variance) if variance > 0 else None, len(rs))
        known = [r for r in rs if r.late_against is not None]
        n = sum(r.goals_against for r in known)
        if n >= engine.MIN_LATE_GOALS and math.isfinite(share):
            late = sum(r.late_against for r in known)
            z = (late - n * share) / math.sqrt(n * share * (1 - share)) if 0 < share < 1 else None
            out["late_goals"][team] = (late, n * share, z, n)
    return out


LOWER_IS_BETTER = {"defence", "goals_against", "late_goals"}


def _ranked(values: dict, aspect: str | None) -> list:
    """Teams best first. Count measures rank on what happened minus what was expected."""
    def key(team):
        value, expected, _, _ = values[team]
        gap = value - expected if expected is not None else value
        return gap if aspect in LOWER_IS_BETTER else -gap
    return sorted(values, key=key)


# ------------------------------------------------------------------------- answers


def _line(aspect: str | None, club: str, m: tuple, place: int, of: int, ar: bool) -> str:
    value, expected, z, n = m
    sure = SURENESS[engine._sureness(z) if z is not None else None][1 if ar else 0]
    place_en, place_ar = f"{place} of {of} in the league", f"رقم {place} من {of} في الدوري"
    if aspect in ("attack", "defence", None):
        what = {"attack": ("creates", "بيصنع"), "defence": ("allows", "بيسمح بـ"),
                None: ("has a goal difference in xG of", "فرق الأهداف المتوقعة بتاعه")}[aspect]
        number = _signed(value) if aspect is None else _n(value, 2)
        return _say(ar, f"{club} {what[0]} {number} xG per match against an average side on a neutral pitch "
                        f"({place_en}).",
                    f"{club} {what[1]} {number} أهداف متوقعة في الماتش قدام فريق متوسط على ملعب محايد ({place_ar}).")
    if aspect == "finishing":
        return _say(ar, f"{club} scored {value} goals from chances worth {_n(expected)} xG in {n} matches "
                        f"({_signed(value - expected)}, {sure}; {place_en}).",
                    f"{club} جاب {value} هدف من فرص قيمتها {_n(expected)} أهداف متوقعة في {n} ماتش "
                    f"({_signed(value - expected)}، {sure}؛ {place_ar}).")
    if aspect == "goals_against":
        return _say(ar, f"{club} conceded {value} goals from chances against worth {_n(expected)} xG in {n} "
                        f"matches ({_signed(value - expected)}, {sure}; {place_en}).",
                    f"{club} دخل فيه {value} هدف من فرص قيمتها {_n(expected)} أهداف متوقعة في {n} ماتش "
                    f"({_signed(value - expected)}، {sure}؛ {place_ar}).")
    if aspect == "points":
        return _say(ar, f"{club} have {value} points from {n} matches; the chances in them were worth "
                        f"{_n(expected)} ({_signed(value - expected)}, {sure}; {place_en}).",
                    f"{club} معاه {value} نقطة من {n} ماتش؛ والفرص فيهم كانت تساوي {_n(expected)} "
                    f"({_signed(value - expected)}، {sure}؛ {place_ar}).")
    return _say(ar, f"{value} of the {n} goals {club} conceded with known minutes came in the last 15 minutes; "
                    f"at the league's rate it would be {_n(expected)} ({sure}; {place_en}).",
                f"{value} من {n} هدف دخلوا في {club} (بدقايق معروفة) جم في آخر 15 دقيقة؛ بمعدل الدوري "
                f"كانوا هيبقوا {_n(expected)} ({sure}؛ {place_ar}).")


CARD_TITLES_AR = {
    "defence": "الدفاع", "attack": "صناعة الفرص", "finishing": "إنهاء الفرص",
    "goals_against": "الأهداف المستقبلة مقابل الفرص", "points": "النقاط مقابل الأداء",
    "late_goals": "الأهداف المستقبلة متأخرًا",
}


def _card_text(card, club: str, ar: bool) -> tuple[str, str]:
    """(headline, the sentence with the numbers) for an insight card: the insights screen's own
    English, or the same numbers in Arabic."""
    if not ar:
        return insights._text(card, club)
    verdict = "أحسن من المتوقع" if card.verdict == "better" else "أسوأ من المتوقع"
    a, e = insights._num(card.actual), insights._num(card.expected)
    window = "آخر 5 ماتشات" if card.window.startswith("last") else "الموسم ده"
    body = {
        "defence": f"{club} سمح بـ{a} أهداف متوقعة في {window}. قدام نفس المنافسين وفي نفس الملاعب كنا متوقعين {e}.",
        "attack": f"{club} صنع {a} أهداف متوقعة في {window}. قدام نفس المنافسين وفي نفس الملاعب كنا متوقعين {e}.",
        "finishing": f"{club} جاب {a} هدف الموسم ده من فرص قيمتها {e} أهداف متوقعة.",
        "goals_against": f"{club} دخل فيه {a} هدف الموسم ده من فرص قيمتها {e} أهداف متوقعة.",
        "points": f"{club} معاه {a} نقطة من {card.sample} ماتش. الفرص فيهم كانت تساوي {e} نقطة في المتوسط.",
        "late_goals": f"{a} من {card.sample} هدف دخلوا في {club} (بدقايق معروفة) جم في آخر 15 دقيقة. "
                      f"بمعدل الدوري كانوا هيبقوا {e}.",
    }[card.key]
    if card.rank is not None and card.of:
        place = card.rank if card.verdict == "better" else card.of - card.rank + 1
        side = "الأحسن" if card.verdict == "better" else "الأسوأ"
        body += f" رقم {place} في {side} من {card.of} في الدوري ({window})."
    return f"{CARD_TITLES_AR[card.key]}: {verdict}", body


def _where(lg: _League, ar: bool) -> str:
    return f"{_competition_label(lg.competition, ar)} {lg.season}"


def _one_club(db: Session, name: str, season: str | None, ar: bool):
    clubs = _club_ids(db, name)
    if not clubs:
        loaded = ", ".join(_competition_label(c, ar) for c, _ in _on_record(db)) or _say(ar, "none", "ولا حاجة")
        raise _Unanswered(_say(ar, f"No matches are on record for {name}. Match data is loaded for: {loaded}.",
                               f"مفيش ماتشات متسجلة لـ{name}. بيانات الماتشات موجودة لـ: {loaded}."))
    club_id, club_name, competition = clubs[0]
    return club_id, _display(club_name, ar), _league(db, competition, season, ar, club_id)


def _team(db: Session, reading, ar: bool) -> dict:
    club_id, club, lg = _one_club(db, reading.teams[0], reading.season, ar)
    rows = lg.rows.get(club_id) or []
    if not rows:
        raise _Unanswered(_say(ar, f"No matches for {club} in {_where(lg, ar)}.", f"مفيش ماتشات لـ{club} في {_where(lg, ar)}."))
    measures = _measures(lg)
    asked = [reading.aspect] if reading.aspect else ["attack", "defence", "finishing", "goals_against", "points"]
    lines = []
    for aspect in asked:
        values = measures[aspect]
        if club_id not in values:
            lines.append(_say(ar, f"Too few goals conceded with known minutes to judge {ASPECT_WORDS[aspect][0]}.",
                              f"الأهداف المستقبلة بدقايق معروفة قليلة جدًا للحكم على {ASPECT_WORDS[aspect][1]}."))
            continue
        ranked = _ranked(values, aspect)
        lines.append(_line(aspect, club, values[club_id], ranked.index(club_id) + 1, len(ranked), ar))
    cards = engine.team_insights(lg.games, club_id, lg.season, expected=lg.expected).cards
    if reading.aspect:
        cards = [c for c in cards if c.key == reading.aspect]
    headline = _say(ar, f"{club}, {_where(lg, ar)}, after {len(rows)} matches.",
                    f"{club}، {_where(lg, ar)}، بعد {len(rows)} ماتش.")
    return {
        "answer": " ".join([headline, *lines]),
        "columns": [_say(ar, "Stands out", "لافت للنظر"), _say(ar, "How sure", "درجة التأكد"), _say(ar, "Numbers", "الأرقام")],
        "rows": [{"player_id": None, "cells": [*_card_text(c, club, ar)[:1], SURENESS[c.sureness][1 if ar else 0],
                                               _card_text(c, club, ar)[1]]} for c in cards],
        "note": _say(ar, "Attack and defence from the team rating (xG, match by match); the rest from Match "
                         "insights. 'Within chance' means the gap is smaller than chance alone usually gives.",
                     "الهجوم والدفاع من تقييم الفرق (الأهداف المتوقعة، ماتش بماتش)؛ والباقي من Match insights. "
                     "«في حدود الصدفة» يعني الفرق أصغر من اللي الصدفة لوحدها بتعمله عادة."),
        "link": {"label": _say(ar, "Match insights", "Match insights"), "href": "/insights"},
    }


def _matches(db: Session, reading, ar: bool) -> dict:
    club_id, club, lg = _one_club(db, reading.teams[0], reading.season, ar)
    rows = list(reversed(lg.rows.get(club_id) or []))
    kind = {"win": lambda r: r.goals_for > r.goals_against, "draw": lambda r: r.goals_for == r.goals_against,
            "loss": lambda r: r.goals_for < r.goals_against}
    opponent = None
    if len(reading.teams) > 1:
        found = _club_ids(db, reading.teams[1])
        if not found:
            raise _Unanswered(_say(ar, f"No matches are on record for {reading.teams[1]}.",
                                   f"مفيش ماتشات متسجلة لـ{reading.teams[1]}."))
        opponent = found[0][0]
        rows = [r for r in rows if r.opponent == opponent]
        club = _say(ar, f"{club} against {_display(found[0][1], ar)}", f"{club} قدام {found[0][1]}")
    if reading.result:
        rows = [r for r in rows if kind[reading.result](r)]
    against = reading.against_xg and reading.result in ("win", "loss")
    if against:
        rows = [r for r in rows if (r.xg_for < r.xg_against if reading.result == "win" else r.xg_for > r.xg_against)]
    which_en = {"win": "wins", "draw": "draws", "loss": "defeats", None: "matches"}[reading.result]
    which_ar = {"win": "مكسب", "draw": "تعادل", "loss": "خسارة", None: "ماتش"}[reading.result]
    if against:
        which_en += " with less xG than the opponent" if reading.result == "win" else " with more xG than the opponent"
        which_ar += " بأهداف متوقعة أقل من المنافس" if reading.result == "win" else " بأهداف متوقعة أكتر من المنافس"
    filtered = bool(reading.result or against or opponent)
    shown = rows[:MAX_MATCHES] if filtered else rows[:insights.RECENT]
    headline = _say(ar, f"{club}, {_where(lg, ar)}: {len(rows)} {which_en}" + ("" if filtered else " played")
                        + (f", latest {len(shown)} shown." if len(shown) < len(rows) else "."),
                    f"{club}، {_where(lg, ar)}: {len(rows)} {which_ar}"
                    + (f"، آخر {len(shown)} معروضين." if len(shown) < len(rows) else "."))
    if not rows:
        headline = _say(ar, f"{club}, {_where(lg, ar)}: no {which_en}.", f"{club}، {_where(lg, ar)}: مفيش {which_ar}.")
    note = _say(ar, "Expected is what the team rating expected before kickoff, from earlier matches only.",
                "المتوقع هو اللي تقييم الفرق كان متوقعه قبل الماتش، من الماتشات اللي قبله بس.")
    if reading.against_xg and reading.result == "draw":
        note += _say(ar, " A draw has no side that went against the chances, so every draw is listed.",
                     " التعادل مفيهوش طرف عكس الفرص، فكل التعادلات معروضة.")
    return {
        "answer": headline,
        "columns": [_say(ar, "Date", "التاريخ"), _say(ar, "Opponent", "المنافس"), _say(ar, "Venue", "الملعب"),
                    _say(ar, "Score", "النتيجة"), "xG", _say(ar, "Expected xG", "المتوقع قبل الماتش")],
        "rows": [{"player_id": None, "cells": [
            insights._day(r.game.kickoff_unix), lg.names.get(r.opponent, _say(ar, "Unknown club", "نادي غير معروف")),
            _say(ar, "home", "أرضه") if r.at_home else _say(ar, "away", "بره"),
            f"{r.goals_for}-{r.goals_against}", f"{_n(r.xg_for, 2)}-{_n(r.xg_against, 2)}",
            f"{_n(r.expected_for, 2)}-{_n(r.expected_against, 2)}"]} for r in shown],
        "note": note,
        "link": {"label": "Match insights", "href": "/insights"},
    }


def _table(db: Session, reading, ar: bool) -> dict:
    on_record = _on_record(db)
    if not on_record:
        raise _Unanswered(_say(ar, "No matches are on record.", "مفيش ماتشات متسجلة."))
    if reading.league:
        named = [c for c, _ in on_record if pro_leaders.league_of(c) == reading.league]
        if not named:
            label = pro_leaders.LEAGUES[reading.league][0]
            loaded = ", ".join(_competition_label(c, ar) for c, _ in on_record)
            raise _Unanswered(_say(ar, f"No {label} matches are loaded. Loaded: {loaded}.",
                                   f"مفيش ماتشات {_competition_label(label, True)} متسجلة. الموجود: {loaded}."))
        competition = named[0]
    else:
        competition = on_record[0][0]
    lg = _league(db, competition, reading.season, ar)
    values = _measures(lg)[reading.aspect]
    if not values:
        raise _Unanswered(_say(ar, f"Too few goals with known minutes in {_where(lg, ar)} to rank this.",
                               f"الأهداف بدقايق معروفة قليلة جدًا في {_where(lg, ar)} عشان نرتب ده."))
    ranked = _ranked(values, reading.aspect)
    order = ranked if reading.order != "worst" else list(reversed(ranked))
    top = order[:TOP]
    first = top[0]
    words = ASPECT_WORDS[reading.aspect][1 if ar else 0]
    best = reading.order != "worst"
    headline = _say(ar, f"{'Best' if best else 'Worst'} {words}, {_where(lg, ar)}: "
                        f"{lg.names.get(first, 'Unknown club')}.",
                    f"{'الأحسن' if best else 'الأسوأ'} في {words}، {_where(lg, ar)}: {lg.names.get(first, 'نادي غير معروف')}.")
    count = reading.aspect in ("finishing", "goals_against", "points", "late_goals")
    columns = [_say(ar, "Club", "النادي")]
    columns += ([_say(ar, "Actual", "الفعلي"), _say(ar, "Expected", "المتوقع"), _say(ar, "Difference", "الفرق"),
                 _say(ar, "How sure", "درجة التأكد")] if count else [_say(ar, "xG per match", "أهداف متوقعة في الماتش")])
    columns.append(_say(ar, "Matches" if reading.aspect != "late_goals" else "Goals conceded",
                        "الماتشات" if reading.aspect != "late_goals" else "الأهداف المستقبلة"))

    def cells(team):
        value, expected, z, n = values[team]
        row = [lg.names.get(team, _say(ar, "Unknown club", "نادي غير معروف"))]
        if count:
            row += [str(value), _n(expected), _signed(value - expected),
                    SURENESS[engine._sureness(z) if z is not None else None][1 if ar else 0]]
        else:
            row.append(_signed(value) if reading.aspect is None else _n(value, 2))
        return [*row, str(n)]

    return {
        "answer": headline,
        "columns": columns,
        "rows": [{"player_id": None, "cells": cells(t)} for t in top],
        "note": _say(ar, f"{len(ranked)} clubs ranked. Attack and defence are the team rating at the end of "
                         "the season, on a neutral pitch; the rest compare what happened with the chances.",
                     f"{len(ranked)} نادي في الترتيب. الهجوم والدفاع من تقييم الفرق في آخر الموسم على ملعب محايد؛ "
                     "والباقي بيقارن اللي حصل بالفرص."),
        "link": {"label": "Match insights", "href": "/insights"},
    }


def _matchup(db: Session, reading, ar: bool) -> dict:
    home_id, home, lg = _one_club(db, reading.teams[0], reading.season, ar)
    away = _club_ids(db, reading.teams[1])
    if not away:
        raise _Unanswered(_say(ar, f"No matches are on record for {reading.teams[1]}.",
                               f"مفيش ماتشات متسجلة لـ{reading.teams[1]}."))
    away_id, away_name, _ = away[0]
    away_name = _display(away_name, ar)
    if not (lg.rows.get(home_id) and lg.rows.get(away_id)):
        raise _Unanswered(_say(ar, f"{home} and {away_name} did not both play in {_where(lg, ar)}, so the "
                                   "team rating cannot set them against each other.",
                               f"{home} و{away_name} ما لعبوش الاتنين في {_where(lg, ar)}، فتقييم الفرق مش "
                               "هيقدر يحطهم قدام بعض."))
    # The chances come from the blended rating (half xG, half goals, half-life 15 matches, no pull),
    # the one ml/run_team_rating_eval.py graded best; attack and defence elsewhere stay on xG alone.
    blended = team_rating.blend(lg.rated, BLEND_XG_SHARE)
    _, model = team_rating.walk_forward(blended, BLEND_HALF_LIFE, 0.0,
                                        team_rating.fit_constants(blended, lg.fitted_on, "xg"), "xg")
    rows = []
    for h, a, hn, an in ((home_id, away_id, home, away_name), (away_id, home_id, away_name, home)):
        lh, la = model.expected_goals(h, a)
        pw, pd, pa = team_rating.outcome_probabilities(lh, la)
        rows.append({"player_id": None, "cells": [f"{hn} – {an}", f"{pw:.0%}", f"{pd:.0%}", f"{pa:.0%}",
                                                  f"{_n(lh, 2)}-{_n(la, 2)}"]})
    first = rows[0]["cells"]
    headline = _say(ar, f"If {home} hosted {away_name} now ({_where(lg, ar)} ratings): {home} win {first[1]}, "
                        f"draw {first[2]}, {away_name} win {first[3]}.",
                    f"لو {home} لعب على أرضه مع {away_name} دلوقتي (تقييمات {_where(lg, ar)}): {home} يكسب {first[1]}، "
                    f"تعادل {first[2]}، {away_name} يكسب {first[3]}.")
    return {
        "answer": headline,
        "columns": [_say(ar, "Home – away", "صاحب الأرض – الضيف"), _say(ar, "Home win", "فوز صاحب الأرض"),
                    _say(ar, "Draw", "تعادل"), _say(ar, "Away win", "فوز الضيف"), _say(ar, "Expected goals", "الأهداف المتوقعة")],
        "rows": rows,
        "note": _say(ar, "From the team rating (half xG, half goals) at the end of that season. On 760 real "
                         "Premier League matches it scored a log loss of 0.956, against 1.067 for base rates and "
                         "0.951 for the bookmakers (ml/README.md, 'Team rating'). It knows nothing of line-ups "
                         "or injuries.",
                     "من تقييم الفرق (نص أهداف متوقعة ونص أهداف) في آخر الموسم ده. على 760 ماتش حقيقي في "
                     "الدوري الإنجليزي جاب log loss قيمته 0.956، مقابل 1.067 للنسب العامة و0.951 للمراهنات "
                     "(ml/README.md، «Team rating»). ما يعرفش التشكيل ولا الإصابات."),
        "link": {"label": "Match insights", "href": "/insights"},
    }


_HANDLERS = {"team": _team, "team_matches": _matches, "team_table": _table, "team_matchup": _matchup}


def answer(db: Session, caller: Caller, reading, ar: bool) -> dict:
    """The answer's parts for `assistant._result`: answer, columns, rows, note, link."""
    if reading.intent == "unsupported":
        english, arabic_text = MISSING[reading.missing]
        return {"answer": _say(ar, english, arabic_text), "note": _say(ar, CAN_DO, CAN_DO_AR)}
    if not (caller.is_scout or caller.is_federation):
        return {"answer": _say(ar, "Team and match answers are for scouts and federation staff, like the "
                                   "Match insights screen.",
                               "إجابات الفرق والماتشات للكشافين وموظفي الاتحاد بس، زي شاشة Match insights.")}
    try:
        return _HANDLERS[reading.intent](db, reading, ar)
    except _Unanswered as why:
        return {"answer": str(why)}
