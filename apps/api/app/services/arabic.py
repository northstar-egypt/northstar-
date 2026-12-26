"""Arabic for the assistant: a question asked in Arabic is answered in Arabic.

Ask has read Egyptian Arabic questions since it was built; this file is what lets it answer in
the language it was asked in. It holds words and fixed sentence patterns only, never a number:
every number in an Arabic answer is the same value, from the same service, as in the English
one. Nothing here is machine translation.

Two kinds of text reach an answer:

- **Text the assistant writes** (headlines, column names, notes, follow-up questions): written
  in both languages in `app/services/assistant.py`, with the words from here.
- **Text another service wrote** (a population such as "forwards, boys aged 15: 30 with enough
  on record", an overlooked-talent or breakout reason): matched against the fixed pattern that wrote
  it and rewritten with the same numbers (`population`, `reason`). A sentence that matches no
  known pattern is left as it was written, in English, rather than guessed at.

Also here, because they are read from the words of a question in either language: the
governorate a question names (`region_in`), and what a question asks for that the records
cannot answer (`not_used`), so the answer says so instead of dropping it.
"""

from __future__ import annotations

import re

from app.regions import GOVERNORATES

_ARABIC_LETTER = re.compile(r"[؀-ۿ]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")


def is_arabic(text: str, names: list[str] = ()) -> bool:
    """Asked in Arabic: more Arabic letters than Latin ones. A Latin name in an Arabic question
    ("مين زي Omar Hassan") does not turn it into English. The player names the question was
    read to hold are left out of the count when anything else is left, so "مستوى Erling Haaland"
    is Arabic and "how is محمد صلاح doing" English."""
    rest = text
    for name in names:
        rest = rest.replace(name, " ")
    if _ARABIC_LETTER.search(rest) or _LATIN_LETTER.search(rest):
        text = rest
    return len(_ARABIC_LETTER.findall(text)) > len(_LATIN_LETTER.findall(text))


def normalise(text: str) -> str:
    """Arabic spelled the ways people type it: hamza forms, taa marbuta, alif maqsura, and no
    diacritics or tatweel, so "أسيوط" and "اسيوط" are the same word."""
    text = re.sub(r"[ً-ْـ]", "", text)
    return text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"}))


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------

STATISTICS = {
    "goals": "الأهداف", "shots": "التسديدات", "key_passes": "التمريرات المفتاحية",
    "assists": "التمريرات الحاسمة", "passes_attempted": "التمريرات", "pass_completion": "دقة التمرير",
    "tackles": "الافتكاك", "distance_km": "المسافة المقطوعة",
    "point_share": "النقاط المكسوبة", "set_share": "الأشواط المكسوبة",
    "service_winners": "نقاط الإرسال المباشرة", "unforced_errors": "الأخطاء غير المجبرة",
    # A professional's league season (services/pro_radar.py).
    "npxg": "الأهداف المتوقعة بدون ركلات الجزاء", "xa": "التمريرات الحاسمة المتوقعة", "crosses": "العرضيات",
    "dribbles_won": "المراوغات الناجحة", "interceptions": "قطع الكرات", "clearances": "تشتيت الكرات",
    "duels_won": "الالتحامات المكسوبة", "aerials_won": "الالتحامات الهوائية المكسوبة",
}
# The English labels (radar.AXES) to the same words, for lists that carry only the label.
_LABELS = {
    "Goals": "goals", "Shots": "shots", "Key passes": "key_passes", "Assists": "assists",
    "Passes": "passes_attempted", "Pass completion": "pass_completion", "Tackles": "tackles",
    "Distance": "distance_km", "Points won": "point_share", "Sets won": "set_share",
    "Service winners": "service_winners", "Unforced errors": "unforced_errors",
    "npxG": "npxg", "xA": "xa", "Crosses": "crosses", "Dribbles won": "dribbles_won",
    "Interceptions": "interceptions", "Clearances": "clearances", "Duels won": "duels_won",
    "Aerial duels won": "aerials_won",
}
_LOWER_LABELS = {label.lower(): key for label, key in _LABELS.items()}
UNITS = {"per 90": "لكل 90 دقيقة", "km per 90": "كم لكل 90 دقيقة", "per set": "لكل شوط", "%": "%"}
ONE_OF_GROUP = {"goalkeeper": "حارس مرمى", "defender": "مدافع", "midfielder": "لاعب وسط", "forward": "مهاجم"}
GROUPS = {"goalkeeper": "حراس المرمى", "defender": "المدافعين", "midfielder": "لاعبي الوسط",
          "forward": "المهاجمين"}
_GROUP_WORDS = {"goalkeepers": "goalkeeper", "defenders": "defender", "midfielders": "midfielder",
                "forwards": "forward"}
SPORTS = {"football": "كرة القدم", "table_tennis": "تنس الطاولة"}
GENDERS = {"male": "الذكور", "female": "الإناث"}
_WHO = {
    "men and boys": "الذكور", "women and girls": "الإناث", "boys": "الأولاد", "girls": "البنات",
    "men": "الرجال", "women": "السيدات", "players": "اللاعبين", "adults": "البالغين",
}
TAGS = {
    "overlooked talent": "موهبة لم يلتفت إليها أحد", "breakout": "طفرة", "confirmed": "مؤكَّد",
    "possible fraud": "احتمال تلاعب", "possible duplicate": "احتمال تكرار", "anomaly": "قيمة شاذة",
    "consent": "الموافقة",
}
RECOMMENDATIONS = {"Shortlist": "القائمة المختصرة", "Monitor": "متابعة", "Not now": "ليس الآن"}
CONFIDENCE = {"high": "عالية", "medium": "متوسطة", "low": "منخفضة"}
ROLE_LABELS = {"Position": "المركز", "Playing style": "أسلوب اللعب"}
TIERS = {"pro": "المحترفين", "youth": "الناشئين", "diaspora": "المغتربين"}
LEAGUES = {
    "Egyptian Premier League": "الدوري المصري الممتاز", "Liga MX": "الدوري المكسيكي",
    "Premier League (England)": "الدوري الإنجليزي الممتاز",
    "England Premier League": "الدوري الإنجليزي الممتاز",
}
# app/services/pro_leaders.py: PUBLISHED labels, NOT_PUBLISHED names, and why a player is left out.
PRO_STATISTICS = {
    "Goals": "الأهداف", "Assists": "التمريرات الحاسمة", "Goals per 90": "الأهداف لكل 90 دقيقة",
    "Assists per 90": "التمريرات الحاسمة لكل 90 دقيقة", "Minutes": "الدقائق", "Appearances": "المباريات",
}
PRO_NOT_PUBLISHED = {
    "expected goals (xG)": "الأهداف المتوقعة (xG)", "shots": "التسديدات", "chances created": "الفرص المصنوعة",
    "passes": "التمريرات", "passing accuracy": "دقة التمرير", "tackles": "الافتكاك",
    "distance covered": "المسافة المقطوعة",
}
_LEFT_OUT = re.compile(r"^(no date of birth on record|statistic not on record|under (\d+) minutes)$")
# Fixed sentences other services return when there is nothing to compare.
_FIXED = {
    "Not compared: the season data has no goalkeeping statistics.":
        "لا مقارنة: بيانات الموسم لا تحتوي إحصائيات حراسة المرمى.",
    "No professional you can open has a similar style in the season data.":
        "لا يوجد في بيانات الموسم محترف متاح لك بأسلوب مشابه.",
    "Analytics consent is not in effect for this player, so they are not compared.":
        "موافقة التحليلات غير سارية لهذا اللاعب، فلا يُقارن.",
    "Not enough on record to compare yet: the radar needs 450 minutes of football or 20 sets of "
    "table tennis.":
        "لا توجد بيانات كافية للمقارنة بعد: تلزم 450 دقيقة من كرة القدم أو 20 شوطًا من تنس الطاولة.",
    "Not enough on record to compare yet: similarity needs 450 minutes of football or 20 sets of "
    "table tennis.":
        "لا توجد بيانات كافية للمقارنة بعد: يلزم 450 دقيقة من كرة القدم أو 20 شوطًا من تنس الطاولة.",
}


# app/services/pro_radar.py `_reason`: a professional's season that cannot be compared.
_SHORT_SEASON = re.compile(
    r"^Not enough on record to compare yet: (\d+) minutes in the (.+) (\S+), and (\d+) are needed\.$")
_FEW_PEERS = re.compile(r"^Too few players in the same position in the (.+) (\S+) to compare with\.$")


def fixed(text: str | None) -> str | None:
    """One of the fixed sentences other services return, in Arabic; any other text as it was."""
    text = text and " ".join(text.split())
    if m := _SHORT_SEASON.match(text or ""):
        played, competition, season, needed = m.groups()
        return (f"لا توجد بيانات كافية للمقارنة بعد: {played} دقيقة في {LEAGUES.get(competition, competition)} "
                f"{season}، والمطلوب {needed}.")
    if m := _FEW_PEERS.match(text or ""):
        competition, season = m.groups()
        return f"عدد لاعبي نفس المركز في {LEAGUES.get(competition, competition)} {season} أقل من أن تتم المقارنة."
    return _FIXED.get(text, text)


def left_out(reason: str) -> str:
    m = _LEFT_OUT.match(reason)
    if not m:
        return reason
    if m.group(2):
        return f"أقل من {m.group(2)} دقيقة"
    return "لا يوجد تاريخ ميلاد مسجل" if reason.startswith("no date") else "الإحصائية غير مسجلة"


def stat(key: str) -> str:
    return STATISTICS.get(key, key)


def stat_label(label: str) -> str:
    """An English statistic label ("Key passes", or "key passes per 90" inside a sentence) in
    Arabic, or as it was."""
    if label in _LABELS:
        return STATISTICS[_LABELS[label]]
    for suffix, english in ((" per 90", "per 90"), (" per set", "per set"), ("", "")):
        key = _LOWER_LABELS.get(label.lower().removesuffix(suffix))
        if key and label.endswith(suffix):
            return f"{STATISTICS[key]} {UNITS.get(english, '')}".strip()
    return label


def unit(english: str) -> str:
    return UNITS.get(english, english)


def value(number, english_unit: str) -> str:
    return f"{number}%" if english_unit == "%" else f"{number} {unit(english_unit)}"


def percentile(p: int) -> str:
    """"the 90th percentile": أعلى من 90% من المجموعة would claim more than it is, so the term."""
    return f"المئين {p}"


def ages(age_from: int | None, age_to: int | None) -> str:
    if age_from is None and age_to is None:
        return "من كل الأعمار"
    if age_from is None:
        return f"بعمر {age_to} سنة فأقل"
    if age_to is None:
        return f"بعمر {age_from} سنة فأكثر"
    if age_from == age_to:
        return f"بعمر {age_from} سنة"
    return f"بأعمار من {age_from} إلى {age_to} سنة"


def age_label(label: str) -> str:
    """"14y 9m" (cohort.age_label) as "14 سنة و9 شهور"; anything else as it was."""
    m = re.fullmatch(r"(\d+)y (\d+)m", label or "")
    if not m:
        return label
    years, months = m.groups()
    return f"{years} سنة" if months == "0" else f"{years} سنة و{months} شهور"


def players(n: int) -> str:
    """A count of players with the noun Arabic gives that count."""
    if n == 1:
        return "لاعب واحد"
    if n == 2:
        return "لاعبان"
    return f"{n} لاعبين" if 3 <= n % 100 <= 10 else f"{n} لاعب"


# ---------------------------------------------------------------------------
# Sentences another service wrote, rewritten by their fixed pattern
# ---------------------------------------------------------------------------

_POPULATION = re.compile(
    r"^(?:(goalkeepers|defenders|midfielders|forwards), )?"
    r"(men and boys|women and girls|boys|girls|men|women|players|adults) "
    r"(aged (\d+) to (\d+)|aged (\d+) and over|aged (\d+) and under|aged (\d+)|"
    r"under 18, all ages|of every age): (\d+) with enough on record$"
)


def population(text: str | None) -> str | None:
    """A population as radar.py and explore.py word it, in Arabic; unknown wording unchanged."""
    if not text:
        return text
    m = _POPULATION.match(text)
    if not m:
        return text
    group, who, _, a, b, over, under, exact, count = m.groups()
    if a is not None:
        span = ages(int(a), int(b))
    elif over is not None:
        span = ages(int(over), None)
    elif under is not None:
        span = ages(None, int(under))
    elif exact is not None:
        span = ages(int(exact), int(exact))
    elif "under 18" in m.group(3):
        span = "تحت 18 سنة، كل الأعمار"
    else:
        span = "من كل الأعمار"
    people = f"{GROUPS[_GROUP_WORDS[group]]} {_WHO[who]}" if group else _WHO[who]
    return f"{people} {span}: {players(int(count))} لهم بيانات كافية"


_OVERLOOKED = re.compile(
    r"^Stands out on the pitch: among (\d+) academy (defender|midfielder|forward)s "
    r"(?:aged (\d+)|of all ages), number (\d+) for ([a-z ]+) and number (\d+) for ([a-z ]+) "
    r"per 90 minutes\.$"
)
_OVERLOOKED_GROUPS = {"defender": "مدافعي", "midfielder": "لاعبي وسط", "forward": "مهاجمي"}
_OVERLOOKED_STATS = {
    "goals": "الأهداف", "assists": "التمريرات الحاسمة", "shots": "التسديدات",
    "key passes": "التمريرات المفتاحية", "passes": "التمريرات", "tackles": "الالتحامات",
}
_BREAKOUT = re.compile(
    r"^accounted for ([\d.]+%) of the team's chances \(npxG \+ xA\) per 90 minutes played the "
    r"season before and ([\d.]+%) this season, a rise of ([\d.]+%)$"
)
_BREAKOUT_FROM_NONE = re.compile(
    r"^accounted for ([\d.]+%) of the team's chances \(npxG \+ xA\) per 90 minutes, from none the "
    r"season before$"
)


def reason(text: str | None) -> str | None:
    """An overlooked-talent or breakout reason (ml/detectors/overlooked.py, ml/pro/breakout.py) in
    Arabic with the same numbers; any other reason exactly as the detector wrote it."""
    if not text:
        return text
    if m := _OVERLOOKED.match(text):
        count, group, age, place, stat, place_2, stat_2 = m.groups()
        ages_ = f"في سن {age}" if age else "من كل الأعمار"
        return (f"متميز في الملعب: بين {count} من {_OVERLOOKED_GROUPS[group]} الأكاديميات {ages_}، ترتيبه "
                f"{place} في {_OVERLOOKED_STATS[stat]} و{place_2} في {_OVERLOOKED_STATS[stat_2]} لكل 90 دقيقة.")
    if m := _BREAKOUT.match(text):
        before, after, rise = m.groups()
        return (f"كان نصيبه {before} من فرص فريقه (npxG + xA) لكل 90 دقيقة في الموسم السابق، و{after} "
                f"هذا الموسم، بزيادة {rise}")
    if m := _BREAKOUT_FROM_NONE.match(text):
        return f"نصيبه {m.group(1)} من فرص فريقه (npxG + xA) لكل 90 دقيقة، بعد لا شيء في الموسم السابق"
    return text


# ---------------------------------------------------------------------------
# A governorate named in the question
# ---------------------------------------------------------------------------

# Other spellings people use, beyond the official English and Arabic names in app/regions.py.
_EXTRA = {
    "EG-ALX": ("اسكندريه", "الاسكندريه", "إسكندرية"),
    "EG-AST": ("assiut", "asyout", "assuit", "asiut"),
    "EG-FYM": ("fayoum", "fayum", "el fayoum", "فيوم"),
    "EG-MNF": ("menoufia", "menofia", "minufiya", "منوفيه"),
    "EG-SHR": ("sharkia", "sharqiya", "sharkiya"),
    "EG-KB": ("qalyubiya", "kalyoubia", "qalyoubia"),
    "EG-KFS": ("kafr el-sheikh", "kafr elsheikh", "kafrelsheikh"),
    "EG-PTS": ("portsaid", "بور سعيد"),
    "EG-MN": ("menia", "minia", "el minya"),
    "EG-BNS": ("beni-suef", "bani suef", "بنى سويف"),
    "EG-SHG": ("suhag", "sohaj"),
    "EG-GZ": ("gizah",),
    "EG-BA": ("red-sea",),
    "EG-WAD": ("el wadi el gedid", "الوادى الجديد"),
}
# Several governorates at once: a list is narrowed to one, so these are said, not used.
_AREAS = re.compile(
    r"\bupper egypt\b|\blower egypt\b|\bthe delta\b|\bdelta\b|\bcanal\b|\bsinai\b(?!\s*(?:north|south))"
    r"|الصعيد|صعيد|الدلتا|الوجه البحري|الوجه القبلي|القناه|مدن القناه",
    re.IGNORECASE,
)


# Without its article a name can be an everyday word: "أقصر" is "shorter", "شرقية" "eastern".
_NOT_PLACES = {"اقصر", "شرقيه", "غربيه", "بحر الاحمر", "وادي الجديد"}
# A preposition written onto the name: "بأسيوط", "وأسوان", "فالقاهرة".
_ATTACHED = "(?:[بلوف])?"


def _aliases() -> list[tuple[str, str]]:
    out = []
    for code, g in GOVERNORATES.items():
        names = {g.name.lower(), normalise(g.name_ar)}
        # Without the article: "في الأقصر" and "في أقصر" are both said.
        names |= {n[2:] for n in list(names) if n.startswith("ال") and len(n) > 4} - _NOT_PLACES
        names |= {normalise(e.lower()) for e in _EXTRA.get(code, ())}
        out += [(n, code) for n in names]
    # Longest first, so "شمال سيناء" wins over anything it contains.
    return sorted(out, key=lambda a: -len(a[0]))


_ALIASES = _aliases()


def regions_named(question: str) -> set[str]:
    """Every governorate a question names, as ISO codes. Matched as whole words, so a family
    name that contains one ("الشرقاوي") is not a place."""
    text = normalise(question.lower())
    found = set()
    for name, code in _ALIASES:
        pattern = rf"(?<![\w؀-ۿ]){_ATTACHED}{re.escape(name)}(?![\w؀-ۿ])"
        if re.search(pattern, text):
            found.add(code)
            text = re.sub(pattern, " ", text)
    return found


def region_in(question: str) -> str | None:
    """The one governorate a question names, or None when it names none or several (a list is
    narrowed to one; `not_used` says so)."""
    found = regions_named(question)
    return found.pop() if len(found) == 1 else None


def names_a_region(name: str) -> bool:
    """A "player name" that is only a governorate ("أسيوط"), read as one by mistake."""
    text = normalise(name.lower()).strip()
    text = re.sub(r"^(?:في|من|in|from)\s+", "", text)
    return any(text == alias for alias, _ in _ALIASES)


# ---------------------------------------------------------------------------
# What a question asks for that the records cannot answer
# ---------------------------------------------------------------------------

_NOT_ON_RECORD: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"\bfast\b|\bquick\b|\bpace\b|\bpacy\b|\bspeed|سريع|سرعه|سرعة", re.I),
     "speed", "السرعة"),
    (re.compile(r"\bdribbl|\bskilful|\bskillful|مراوغ|بيراوغ|مهاري", re.I),
     "dribbling", "المراوغة"),
    (re.compile(r"\bheaders?\b|\bheading\b|\baerial|ضربات? (?:ال)?راس|بالراس|الكور(?:ه|ة)? العالي", re.I),
     "headers", "ضربات الرأس"),
    # Not "strong" or "قوي": "أقوى مهاجم" is "the best striker", not a question about strength.
    (re.compile(r"\btall\b|\bheight\b|\bphysical|طويل|بدني|جسماني|بنيان", re.I),
     "size and strength", "الطول والقوة البدنية"),
    (re.compile(r"\bleft[\s-]*foot|\bright[\s-]*foot|\bweak foot|اشول|رجل(?:ه)? (?:ال)?شمال|رجل(?:ه)? (?:ال)?يمين", re.I),
     "the stronger foot", "القدم المفضلة"),
]
_SIDE = re.compile(
    r"(?i:\b(?:left|right)[\s-]*(?:back|wing|winger|sided|side)\b)|\b(?:LB|RB|LW|RW)\b"
    r"|(?:ظهير|جناح) (?:شمال|يمين|ايسر|ايمن)",
)


def not_used(question: str, *, intent: str, region: str | None, arabic: bool) -> list[str]:
    """Sentences saying what the question asked for that the answer does not use, and why."""
    text = normalise(question)
    out = []
    for pattern, en, ar in _NOT_ON_RECORD:
        if pattern.search(text):
            out.append(
                f"{ar}: ليست في السجلات، فلم تُستخدم في الإجابة." if arabic
                else f"Not used: {en}. It is not in the records."
            )
    if _SIDE.search(text):
        out.append(
            "اليمين والشمال: المراكز تُبحث في أربع مجموعات (حراسة، دفاع، وسط، هجوم)، فلا يُفرَّق بين الجهتين."
            if arabic else
            "Not used: left or right. Positions are searched in four groups (goalkeepers, defenders, "
            "midfielders, forwards), so the two sides are not told apart."
        )
    if len(regions_named(question)) > 1:
        out.append(
            "المحافظات: ذُكرت أكثر من محافظة، والقائمة تُحدَّد بمحافظة واحدة. اسأل عن كل محافظة وحدها."
            if arabic else
            "Not used: the governorates. More than one was named, and a list is narrowed to one; ask "
            "about each on its own."
        )
    elif _AREAS.search(text) and region is None:
        out.append(
            "المنطقة: تشمل أكثر من محافظة، والقائمة تُحدَّد بمحافظة واحدة. اذكر المحافظة بالاسم."
            if arabic else
            "Not used: the area. It covers several governorates and a list is narrowed to one; name "
            "the governorate."
        )
    if region is not None and intent != "leaders":
        out.append(
            "المحافظة: قوائم «الأفضل في مجموعة» فقط هي التي تُحدَّد بمحافظة."
            if arabic else
            "Not used: the governorate. Only \"best in a group\" lists can be narrowed to one."
        )
    return out
