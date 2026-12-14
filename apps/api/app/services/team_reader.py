"""Questions about teams and matches, read by fixed rules. No database, no model.

Ask (services/assistant.py) sends every question here first. A question is about teams when
it names a club, or asks "which team / club / side", or asks about an attack or a defence
("who has the leakiest defence"). Then this module fills in the whole reading and the model's
reading is not used, the same way league seasons are read by rule (`assistant.pro_in`): the
model's prompt is unchanged, so its readings of the academy and league-season questions
cannot move.

What it reads (intent, then the fields that intent uses):

- ``team``: one club. `aspect` narrows the answer to one measure, `season`.
- ``team_matches``: one club's matches. `result` (win, draw, loss) and `against_xg` (the
  result went the other way from the chances: a win with less xG, a loss with more).
- ``team_table``: the clubs of a league ranked on `aspect`, `order` best or worst.
- ``team_matchup``: two clubs, the chances of each result.
- ``unsupported`` with `missing`: what the data cannot answer and why (``player_events``:
  passes, tackles and the like, which FootyStats does not publish; ``team_events``:
  possession, corners, shots and cards, which are in the match data but no team service uses;
  ``off_pitch``: transfers, managers, injuries, money).

`aspect` is one of ASPECTS or None (everything). `season` is "2023/24", "previous" for last
season, or None for the latest. The word lists were written from the dev questions only
(eval/assistant_questions.json, "team_dev"); "team_test" is held out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app import ages
from app.services import arabic

ASPECTS = ("attack", "defence", "finishing", "goals_against", "points", "late_goals")

# Clubs: the name the answer looks up, then the ways people write it. FootyStats' own names
# ("Wolverhampton Wanderers", "Brighton & Hove Albion") are matched at answer time by the
# same patterns, and any club with matches in the database is also found by its full name
# (`read(clubs=...)`). Club names only: no person is named here.
CLUBS: tuple[tuple[str, str], ...] = (
    ("Manchester City", r"manchester city|man\.? city|مانشستر سيتي|مان سيتي|السيتي"),
    ("Manchester United", r"manchester united|man\.? (?:united|utd)|(?:the )?red devils|الشياطين الحمر|مانشستر يونايتد|مان يونايتد|اليونايتد"),
    ("Liverpool", r"liverpool|ليفربول|الريدز"),
    ("Arsenal", r"arsenal|(?:the )?gunners|ارسنال|المدفعجي[هة]"),
    ("Chelsea", r"chelsea|تشيلسي|تشلسي|البلوز"),
    ("Tottenham", r"tottenham|spurs|توتنهام|السبيرز"),
    ("Newcastle", r"newcastle|(?:the )?magpies|نيوكاسل"),
    ("West Ham", r"west ham|(?:the )?hammers|وست هام"),
    ("Aston Villa", r"aston villa|villa|استون فيلا|فيلا"),
    ("Everton", r"everton|(?:the )?toffees|ايفرتون"),
    ("Wolves", r"wolves|wolverhampton|ولفرهامبتون|وولفز"),
    ("Brighton", r"brighton|(?:the )?seagulls|برايتون"),
    ("Crystal Palace", r"crystal palace|palace|كريستال بالاس"),
    ("Fulham", r"fulham|فولهام"),
    ("Brentford", r"brentford|(?:the )?bees|برينتفورد"),
    ("Leicester", r"leicester|(?:the )?foxes|ليستر"),
    ("Nottingham Forest", r"nottingham forest|nott'?m forest|نوتنجهام|نوتينجهام"),
    ("Southampton", r"southampton|(?:the )?saints|ساوثهامبتون"),
    ("Bournemouth", r"bournemouth|(?:the )?cherries|بورنموث"),
    ("Burnley", r"burnley|(?:the )?clarets|بيرنلي"),
    ("Leeds", r"leeds|ليدز"),
    ("Watford", r"watford|(?:the )?hornets|واتفورد"),
    ("Norwich", r"norwich|(?:the )?canaries|نورويتش"),
    ("Sheffield United", r"sheffield united|sheffield utd|شيفيلد"),
    ("West Brom", r"west brom(?:wich)?|وست بروم"),
    ("Luton", r"luton|لوتون"),
    ("Ipswich", r"ipswich|ايبسويتش"),
    ("Cardiff", r"cardiff|كارديف"),
    ("Huddersfield", r"huddersfield|هدرسفيلد"),
    # Egyptian clubs. Not in the downloaded seasons yet, so the answer says there are no matches.
    # Not المصري: it is also a common family name.
    ("Al Ahly", r"(?<!bank )\b(?:al[\s-]?)?ahly\b|(?<!البنك )الاهلي"),
    ("Zamalek", r"zamalek|الزمالك"),
    ("Pyramids", r"pyramids|بيراميدز"),
    ("Ismaily", r"ismaily|الاسماعيلي"),
)
_CLUB_PATTERNS = [(name, re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I)) for name, p in CLUBS]


def _words(*patterns: str) -> re.Pattern:
    return re.compile("|".join(patterns), re.I)


# Asked of a team with no club named.
# "national team" and منتخب are about a player's call-up, not a club.
_NATIONAL = _words(r"\bnational team\b", r"منتخب")
_TEAM_WORDS = _words(r"\b(?:teams?|clubs?|sides?)\b", r"فريق", r"نادي", r"اندي[هة]")
# A measure only teams have, asked as "who / which / worst": "who conceded more than their xG".
_TABLE_ASPECT = _words(r"\bxg\b", r"\bexpected goals\b", r"\bfinishing\b", r"\bchances\b", r"اهداف متوقع")
_WHICH = _words(r"\bwho\b", r"\bwhich\b", r"\bworst\b", r"\bbest\b", r"\brank", r"مين|انهي|احسن|اسوا|اضعف")
_SIDE_OF_PLAY = _words(r"\b(?:defen[cs]e|attack)\b", r"(?<!\w)(?:ال)?(?:دفاع|هجوم)\w*")
# A question about players, with no club named, stays with the player readers.
_PLAYERS = _words(r"\b(?:players?|forwards?|strikers?|wingers?|midfielders?|defenders?|goalkeepers?|keepers?|scorers?)\b",
                  r"(?<!\w)(?:ال)?(?:لاعب|مهاجم|مدافع|حارس|حراس|هداف)")
# Academy questions stay with the academy reader.
_YOUTH = _words(r"\bacadem", r"\byouth\b", r"\bu\d\d\b", r"اكاديمي", r"ناشئ")

# What the data cannot answer.
_PLAYER_EVENTS = _words(
    r"\bpass(?:es|ing)?\b", r"\btackles?\b", r"\bdribbl", r"\bintercept", r"\bkey passes\b",
    r"\bcrosses\b", r"\bheat ?maps?\b", r"\btouches\b", r"\bduels?\b",
    r"باص[هة]?|باصات|تمرير[هة]?|تمريرات|تاكل|مراوغ|عرضيات|التحامات",
)
_TEAM_EVENTS = _words(
    r"\bpossession\b", r"\bcorners?\b", r"\bshots?\b", r"\bcards?\b", r"\bfouls?\b", r"\boffsides?\b",
    r"استحواذ|بيستحوذ|يستحوذ|كورنر|ركني[هة]|تسديد|شوت|كارت|انذار|فاول|تسلل",
)
_OFF_PITCH = _words(
    r"\btransfers?\b", r"\bsign(?:s|ed|ing)?\b", r"\bmanager\b", r"\bcoach\b", r"\bspen[dt]\b", r"\binjur", r"\bsalar", r"\bmarket value\b",
    r"\bwages?\b", r"\bcontracts?\b", r"\bbudget\b", r"\bowners?\b", r"\bnews\b",
    r"\bstadium\b", r"\btickets?\b", r"\bfans?\b",
    # Arabic words start a word (after ال, ب, و or ل), so مالك is not read inside الزمالك.
    r"(?<!\w)(?:[وبل]?(?:ال)?)(?:مدرب|صفق|انتقال|اصاب|مصاب|مرتب|راتب|عقد|ميزاني|مالك|تذاكر|جمهور|استاد)",
)

_MATCH_LIST = _words(
    r"\b(?:matches|games|fixtures|results|wins|draws|defeats|losses)\b", r"ماتشات|مباريات|نتايج|نتائج",
)
_WIN = _words(r"\bw[io]n\b|\bwins\b|\bbeat\b", r"كسب|فاز|غلب")
_DRAW = _words(r"\bdr[ae]w\b|\bdraws\b|\btied?\b", r"تعادل|اتعادل")
_LOSS = _words(r"\blos[et]\b|\blosses\b|\bdefeat", r"خسر|اتغلب|اتهزم")
_AGAINST_XG = _words(
    r"against (?:their|its|the)?\s*(?:xg|expected goals)",
    r"\beven though\b", r"\bdespite\b", r"\balthough\b", r"\bout-?(?:created|shot|played)\b",
    r"\bundeserved\b", r"\bdid ?n[o']?t deserve",
    r"رغم|بالرغم|مع ان|مش مستاهل|ما يستاهلش",
)

_ASPECT_WORDS: tuple[tuple[str, re.Pattern], ...] = (
    ("late_goals", _words(r"\blate goals?\b", r"\blast (?:15|fifteen|10|ten) min", r"\bfinal minutes\b", r"\blate on\b",
                          r"اخر الماتش",
                          r"اخر (?:ربع ساع|15|١٥)|الدقايق الاخير|الدقائق الاخير")),
    ("goals_against", _words(r"conced\w*\s+(?:fewer|more|less)\b", r"\bchances against\b", r"\bxg against\b",
                             r"goals against\b.*\b(?:xg|expected)", r"\bkeeper",
                             r"(?:دخل|اتعمل|اتسجل)\w*\s+(?:فيه|عليه)\w*\s+اهداف\s+(?:اقل|اكتر|اكثر)")),
    ("points", _words(r"\bpoints?\b", r"\b(?:un)?luck(?:y|ier|iest)?\b", r"نقط|نقاط|محظوظ|الحظ")),
    ("finishing", _words(r"\bfinish", r"\bclinical\b", r"\bmore chances than\b", r"\bin front of goal\b",
                         r"\bwast\w*\b.*\bchances\b", r"\bscor\w*\s+(?:more|fewer|less)\b",
                         r"\bthan (?:its|their) chances\b",
                         r"(?:جاب|سجل)\w*\s+اهداف\s+(?:اقل|اكتر|اكثر)", r"ضيع\w*\s+فرص", r"اللمس[هة] الاخير")),
    ("defence", _words(r"\bdefen[cs]\w*", r"\bleak", r"\bat the back\b", r"(?<!\w)(?:ال)?دفاع\w*")),
    ("attack", _words(r"\battack\w*", r"\bchance creation\b", r"(?<!\w)(?:ال)?هجوم\w*")),
)

_WORST = _words(r"\bworst\b", r"\bweak", r"\bleak", r"\bpoor", r"\bbad\b", r"اسوا|اضعف|اوحش|اقل|اسوء")
# Direction words for measures where "more" can be good or bad.
_BELOW = _words(r"\bfewer\b", r"\bless\b", r"\bbelow\b", r"\bunder", r"\bwast", r"\bmore chances than\b",
                r"\bunluck", r"\bdrop", r"اقل|ضيع|بيضيع|خسر")

# "the prem": the English league, here only (league_in is shared with league seasons).
_PREM = _words(r"\bprem\b")
_PREVIOUS = _words(r"\blast season\b", r"\bprevious season\b", r"\blast year\b",
                   r"الموسم اللي فات|الموسم الماضي|السن[هة] اللي فاتت|الموسم السابق")


@dataclass
class TeamReading:
    intent: str
    teams: list[str]
    aspect: str | None = None
    season: str | None = None
    league: str | None = None
    result: str | None = None
    against_xg: bool = False
    order: str | None = None
    missing: str | None = None


def _one_edit(a: str, b: str) -> bool:
    """True when a and b differ by one letter added, dropped or changed."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = next((k for k in range(len(a)) if a[k] != b[k]), len(a))
    return a[i:] == b[i + 1:] or (len(a) == len(b) and a[i + 1:] == b[i + 1:])


# One-word club names a typo is checked against: long enough that one letter off is not
# another word.
_TYPO_NAMES = {name.lower(): name for name, _ in CLUBS if " " not in name and len(name) >= 6}


def _typos_fixed(text: str) -> str:
    """The text with a word one letter away from a one-word club name ("liverpol") spelled right."""
    def fix(m: re.Match) -> str:
        word = m.group(0).lower()
        hits = [name for low, name in _TYPO_NAMES.items() if _one_edit(word, low)]
        return hits[0] if len(hits) == 1 else m.group(0)
    return re.sub(r"[A-Za-z]{5,}", fix, text)


def clubs_in(question: str, extra: dict[str, re.Pattern] | None = None) -> list[str]:
    """The clubs a question names, in the order it names them, each once."""
    text = _typos_fixed(arabic.normalise(question))
    found: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    patterns = [*_CLUB_PATTERNS, *(extra or {}).items()]
    for name, pattern in patterns:
        for m in pattern.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append(m.span())
            if name not in (n for _, n in found):
                found.append((m.start(), name))
            break
    return [name for _, name in sorted(found)]


def _aspect(text: str) -> str | None:
    for key, pattern in _ASPECT_WORDS:
        if pattern.search(text):
            return key
    return None


def _season(text: str) -> str | None:
    from app.services.assistant import season_in  # the same rule as league seasons

    if (season := season_in(text)) is not None:
        return season
    return "previous" if _PREVIOUS.search(text) else None


def _order(aspect: str | None, text: str) -> str:
    if aspect == "goals_against":
        return "best" if _words(r"\bfewer\b|\bless\b|اقل").search(text) else "worst"
    if aspect == "late_goals":
        return "worst" if _words(r"\bmost\b|\bmore\b|اكتر|اكثر|كتير").search(text) else "best"
    if aspect in ("finishing", "points"):
        return "worst" if _BELOW.search(text) or _WORST.search(text) else "best"
    return "worst" if _WORST.search(text) else "best"


def read(question: str, clubs: dict[str, re.Pattern] | None = None) -> TeamReading | None:
    """The reading of a question about teams or matches, or None when it is not one.

    `clubs` adds clubs the database knows by name (answer time only), so a club outside
    CLUBS is still found when it is written in full."""
    from app.services.assistant import league_in

    text = arabic.normalise(question)
    teams = clubs_in(question, clubs)
    if not teams:
        if (_YOUTH.search(text) or (_PLAYERS.search(text) and not _TEAM_WORDS.search(text))
                or ages.find(question) is not None):
            return None
        if _NATIONAL.search(text) or not (_TEAM_WORDS.search(text) or _SIDE_OF_PLAY.search(text)
                                          or (_TABLE_ASPECT.search(text) and _WHICH.search(text))):
            return None
    season = _season(text)
    league = league_in(question) or ("england_premier_league" if _PREM.search(text) else None)

    for missing, pattern in (("player_events", _PLAYER_EVENTS), ("team_events", _TEAM_EVENTS),
                             ("off_pitch", _OFF_PITCH)):
        if pattern.search(text):
            return TeamReading("unsupported", teams, season=season, league=league, missing=missing)

    aspect = _aspect(text)
    # Two clubs are a matchup, unless the question asks for a list of matches.
    if len(teams) >= 2 and not _MATCH_LIST.search(text):
        return TeamReading("team_matchup", teams[:2], season=season, league=league)
    if teams and _MATCH_LIST.search(text):
        result = ("win" if _WIN.search(text) else "draw" if _DRAW.search(text)
                  else "loss" if _LOSS.search(text) else None)
        return TeamReading("team_matches", teams[:1], season=season, league=league, result=result,
                           against_xg=bool(_AGAINST_XG.search(text)))
    if teams:
        return TeamReading("team", teams[:1], aspect=aspect, season=season, league=league)
    return TeamReading("team_table", [], aspect=aspect, season=season, league=league,
                       order=_order(aspect, text))
