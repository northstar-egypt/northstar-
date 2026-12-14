"""The assistant: a question in plain words, answered from the platform's own numbers.

The language model reads the question. It does not answer it. The design keeps those apart,
for the same reason as the profile summary (services/summary.py), and more strictly:

1. **The model reads.** A local Ollama model (`OLLAMA_ASSISTANT_MODEL`, qwen2.5:3b by
   default, temperature 0, with worked examples in `EXAMPLES`) turns the
   question into a fixed form (`READING_SCHEMA`): what is being asked (`intent`), and the
   sport, gender, position group, ages, statistic and player names it mentions. Ollama is
   told to answer in exactly that JSON shape, and `_clean` throws away anything outside the
   allowed values, then makes the intent agree with the names read. Ages are read by fixed
   rules (`ages_in`), not by the model. English and Arabic both work.
2. **The platform answers.** The reading runs the same services the screens use, as the
   person asking: the explorer's leaders, the radar, similar players. So the answer can hold
   only what that person could open on a screen, and the consent and percentile rules are
   those services' own.
3. **No number is written by the model.** The answer is built from the services' results by
   `_answer_*`. There is nothing for a model to invent and nothing to check afterwards.

The reading is sent back with the answer and the screen prints it ("How this was read"), so a
misreading is visible rather than silent, and each answer links to the screen that shows the
same thing with its filters, where the reading can be corrected by hand.

How often the reading is right is measured by `eval/run_assistant_eval.py` against questions
with known readings, a development set the prompt was written against and a held-out set it
was not. The numbers are in ml/README.md, "Assistant".
"""

from __future__ import annotations

import json
import logging
import re
import threading
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field

from datetime import date
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app import ages, names, regions, sports
from app.config import get_settings
from app.models.player import Player
from app.services import (
    arabic, explore, flags, pro_leaders, radar, rule_reader, scout_home, scouting_report, similar,
    team_answers, team_reader,
)
from app.services.access import Caller, may_view, permissions, visible_players
from app.services.cohort import age_label
from app.services.views import organization_names

log = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 120

# What the model may answer. The two flag lists are recognised by rule (`topic_in`), not by
# the model: taught to the model, they cost the 3B model three of its old readings on dev.
MODEL_INTENTS = ("leaders", "player", "similar", "compare", "unsupported")
# Questions about a professional league season are recognised by rule too (`pro_in`): the
# model's prompt is unchanged, so its readings of the academy questions cannot move.
INTENTS = (*MODEL_INTENTS, "breakouts", "late_bloomers", "pro_leaders")
# Questions about teams and matches are read by rule as a whole (services/team_reader.py).
TEAM_INTENTS = ("team", "team_matches", "team_table", "team_matchup")
GROUPS = ("goalkeeper", "defender", "midfielder", "forward")
STATISTICS = {key: sport for sport, axes in radar.AXES.items() for key, *_ in axes}

READING_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(MODEL_INTENTS)},
        "sport": {"type": ["string", "null"], "enum": ["football", "table_tennis", None]},
        "gender": {"type": ["string", "null"], "enum": ["male", "female", None]},
        "position_group": {"type": ["string", "null"], "enum": [*GROUPS, None]},
        "age_from": {"type": ["integer", "null"]},
        "age_to": {"type": ["integer", "null"]},
        "statistic": {"type": ["string", "null"], "enum": [*STATISTICS, None]},
        "players": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "intent", "sport", "gender", "position_group", "age_from", "age_to", "statistic",
        "players",
    ],
}

SYSTEM_PROMPT = """You read questions about players on a sports talent platform and fill in a JSON form. You never answer the question.

intent:
- "leaders": who is best at a statistic in a group ("top 5 strikers for goals", "best passers among 15 year olds").
- "player": how one named player is doing ("how good is Omar Hassan", "stats for Omar Hassan").
- "similar": players like one named player ("who plays like Omar Hassan").
- "compare": two or three named players against each other ("compare Omar Hassan and Ali Adel").
- "unsupported": anything else (injuries, salaries, transfers, predictions, opinions, news).

sport: "football" or "table_tennis" (table tennis, ping pong, تنس طاولة). null if not said, unless the statistic or position makes it clear.
gender: "male" for boys, men, he; "female" for girls, women, she (بنات, سيدات). null if not said.
position_group: goalkeeper; defender (CB, LB, RB, centre back, full back); midfielder (CDM, CM, CAM); forward (striker, winger, ST, LW, RW). null if not said. Table tennis has none.
age_from and age_to, whole years:
- "15 year olds" or "aged 15": 15 and 15.
- "under 16" or "U16": null and 15.
- "16 and over", "16+" or "aged 16 or older": 16 and null.
- "over 16" or "older than 16": 17 and null.
- "between 14 and 16": 14 and 16.
- "adults" or "seniors": 18 and null.
null when no age is said.
statistic, football: goals, shots, key_passes (chances created), assists, passes_attempted (passes, passing volume), pass_completion (passing accuracy), tackles (defending, winning the ball), distance_km (running, work rate, stamina).
statistic, table tennis: point_share (points won), set_share (sets won, winning), service_winners (serve), unforced_errors (mistakes, consistency).
"best passer" means pass_completion. "scorer" means goals. "creative" means key_passes. null if no statistic is asked for.
players: every person's name exactly as written in the question, in its own script. A position or a group ("a full back", "strikers", "مدافع") is not a name. Empty if none.
"""


# Worked examples, sent as earlier turns of the conversation. Written for this purpose: none
# is a question from eval/assistant_questions.json, so neither score is inflated by them.
EXAMPLES: list[tuple[str, dict]] = [
    ("which centre backs win the most tackles, under 17", {
        "intent": "leaders", "sport": "football", "gender": None, "position_group": "defender",
        "age_from": None, "age_to": 16, "statistic": "tackles", "players": []}),
    ("top goal scorers in the academy", {
        "intent": "leaders", "sport": "football", "gender": None, "position_group": None,
        "age_from": None, "age_to": None, "statistic": "goals", "players": []}),
    ("girls who make the fewest mistakes at table tennis", {
        "intent": "leaders", "sport": "table_tennis", "gender": "female", "position_group": None,
        "age_from": None, "age_to": None, "statistic": "unforced_errors", "players": []}),
    ("how is Tamer Fouad doing", {
        "intent": "player", "sport": None, "gender": None, "position_group": None,
        "age_from": None, "age_to": None, "statistic": None, "players": ["Tamer Fouad"]}),
    ("أحسن جناح في الأسيست", {
        "intent": "leaders", "sport": "football", "gender": None, "position_group": "forward",
        "age_from": None, "age_to": None, "statistic": "assists", "players": []}),
    ("لاعبين زي عمرو خالد", {
        "intent": "similar", "sport": None, "gender": None, "position_group": None,
        "age_from": None, "age_to": None, "statistic": None, "players": ["عمرو خالد"]}),
    ("Nour Samy or Adham Reda, who shoots more?", {
        "intent": "compare", "sport": None, "gender": None, "position_group": None,
        "age_from": None, "age_to": None, "statistic": "shots", "players": ["Nour Samy", "Adham Reda"]}),
    ("which midfielder should start next week", {
        "intent": "unsupported", "sport": None, "gender": None, "position_group": None,
        "age_from": None, "age_to": None, "statistic": None, "players": []}),
]


def _example_turns() -> list[dict]:
    turns = []
    for question, reading in EXAMPLES:
        turns.append({"role": "user", "content": question})
        turns.append({"role": "assistant", "content": json.dumps(reading, ensure_ascii=False)})
    return turns


@dataclass
class Reading:
    intent: str = "unsupported"
    sport: str | None = None
    gender: str | None = None
    position_group: str | None = None
    age_from: int | None = None
    age_to: int | None = None
    statistic: str | None = None
    players: list[str] = field(default_factory=list)
    # Professional league seasons only (intent "pro_leaders"), read by rule (`pro_in`).
    league: str | None = None
    season: str | None = None
    # Only players eligible for Egypt ("top Egyptian scorers in the Premier League").
    egypt_eligible: bool = False
    # The one governorate the question names (ISO 3166-2:EG), read by rule (arabic.region_in).
    # Only "best in a group" lists are narrowed by it.
    region: str | None = None
    # Teams and matches only (TEAM_INTENTS, or "unsupported" with `missing`), read by rule
    # (services/team_reader.py): the clubs named, the measure, the kind of result, best or worst.
    teams: list[str] = field(default_factory=list)
    aspect: str | None = None
    result: str | None = None
    against_xg: bool = False
    order: str | None = None
    missing: str | None = None


def ages_in(question: str) -> tuple[int | None, int | None] | None:
    """The age range a question names, by rule (app/ages.py), or None when it names none.

    Read by rule, not by the model: the model's commonest mistake on the development
    questions was "under 16" read as "aged 15"."""
    match = ages.find(question)
    return None if match is None else (match.age_from, match.age_to)


# The two flag lists, by rule. Written from the dev questions and the plain words for each idea,
# in English and Egyptian Arabic; scored on the held-out questions like the model's readings.
TOPICS = (
    ("late_bloomers", re.compile(
        r"late[\s-]*(bloom|develop|matur)|behind in (growth|maturity|size)|growth spurt|catch up"
        r"|تأخر|بلوغ",
        re.IGNORECASE)),
    ("breakouts", re.compile(
        r"\bbr(oke|eak)[\s-]*outs?\b|\bbreakthrough|\bstep(s|ped)?[\s-]*up\b|\brising stars?\b"
        r"|ظهر|برز|طلع",
        re.IGNORECASE)),
)


def topic_in(question: str) -> str | None:
    """"breakouts" or "late_bloomers" when the question asks for that list, else None."""
    for intent, pattern in TOPICS:
        if pattern.search(question):
            return intent
    return None


# Professional league seasons, by rule, like ages: the leagues and seasons are a short fixed list
# with fixed spellings, and the model's prompt stays as it was tuned (see ml/README.md,
# "Assistant", pro league seasons). Written from the dev questions; scored on the held-out half.
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
# League names only, never the nationality on its own: "Egyptian players in the Premier League"
# is about the English league, and المصري (El-Masry) is a common family name.
LEAGUE_WORDS = (
    ("egyptian_premier_league", re.compile(
        r"\begypt(?:ian)?\s+(?:premier\s+)?league|\begyptian\s+pl\b|\bin\s+egypt\b"
        r"|(?:ال)?دوري\s+(?:ال)?مصر[يى]?|الدوري\s+الممتاز|في\s+مصر", re.I)),
    ("liga_mx", re.compile(r"liga\s*mx|mexic|مكسيك", re.I)),
    ("england_premier_league", re.compile(
        r"\bprem\w*\s+le\w*|\bepl\b|english|england|[إا]نجليز|[إا]نجلتر|البريميرليج|بريميرليج", re.I)),
)
# "2023/24", "2023-24", "2023-2024", or "23/24" with a slash only: "15-16" is an age range.
_SEASON_RANGE = re.compile(
    r"(?<!\d)((?:19|20)\d{2})\s*[/-]\s*((?:19|20)?\d{2})(?!\d)|(?<!\d)(\d{2})\s*/\s*(\d{2})(?!\d)")
# The nationality, once league names are taken out of the question.
_EGYPTIAN = re.compile(r"\begypt\w*|مصر[يى]|مصريين|مصريه|مصرية", re.I)
_PER_90 = re.compile(r"\bper\s*90|\bp90\b|/\s*90\b|\bevery 90\b|لكل\s*90|كل\s*90", re.I)
_XG = re.compile(r"\bx\s?g\b|expected goals|أهداف متوقعة|اهداف متوقعة", re.I)
_MINUTES = re.compile(r"\bminutes\b|\bmins\b|دقايق|دقائق", re.I)
_APPEARANCES = re.compile(
    r"\bappearances?\b|\bapps\b|\b(games|matches) played\b|شارك|ماتشات|مباريات|ماتش", re.I)


def _without_leagues(text: str) -> str:
    for _, pattern in LEAGUE_WORDS:
        text = pattern.sub(" ", text)
    return text


def is_league_name(name: str) -> bool:
    """True when a name the reader took for a player is only a league ("Premier League"), not a
    person whose name contains a league word."""
    rest = re.sub(r"\b(?:the|league)\b|\bال?دوري\b", " ", _without_leagues(name), flags=re.I)
    return rest.strip() == "" and rest != name


def egypt_eligible_in(question: str) -> bool:
    """True when the question asks only for Egyptian players, outside a league's own name."""
    return bool(_EGYPTIAN.search(_without_leagues(question)))


def league_in(text: str) -> str | None:
    """The league a question names (a pro_leaders.LEAGUES key), or None."""
    for key, pattern in LEAGUE_WORDS:
        if pattern.search(text):
            return key
    return None


def season_in(text: str) -> str | None:
    """The season named, written "2023/24": from "2023/24", "2023-24", "2023-2024", "23/24"."""
    for match in _SEASON_RANGE.finditer(text.translate(_ARABIC_DIGITS)):
        first, second = match.group(1) or match.group(3), match.group(2) or match.group(4)
        start = int(first) + (2000 if len(first) == 2 else 0)
        end = int(second[-2:])
        if (start + 1) % 100 == end and (len(first) == 4 or len(second) == 2):
            return f"{start}/{end:02d}"
    return None


def pro_in(question: str, statistic: str | None) -> dict | None:
    """The league, season and statistic of a question about a professional league season, or
    None when it is not one. It is one only when it names a league or a season: academy
    rankings are per 90 too, so "per 90" alone says nothing. `statistic` is the reader's own,
    which a per-90, minutes or appearances phrase makes more exact."""
    league, season = league_in(question), season_in(question)
    if not (league or season):
        return None
    per_90, xg = bool(_PER_90.search(question)), bool(_XG.search(question))
    if statistic is None:
        statistic = rule_reader.first_statistic(question)
    if xg:
        statistic = "xg"
    elif per_90 and statistic in ("goals", "assists", None):
        statistic = f"{statistic or 'goals'}_per_90"
    elif _MINUTES.search(question):
        statistic = "minutes_played"
    elif _APPEARANCES.search(question):
        statistic = "appearances"
    return {"league": league, "season": season, "statistic": statistic,
            "egypt_eligible": egypt_eligible_in(question)}


class OllamaUnavailable(Exception):
    """Ollama is not running, or the model is not pulled. Says which in its message."""


def _clean(raw: dict) -> Reading:
    """Keep only allowed values, then fill what the rest makes certain."""
    def pick(key, allowed):
        value = raw.get(key)
        return value if value in allowed else None

    def age(key):
        value = raw.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 60 else None

    reading = Reading(
        intent=raw.get("intent") if raw.get("intent") in INTENTS else "unsupported",
        sport=pick("sport", ("football", "table_tennis")),
        gender=pick("gender", ("male", "female")),
        position_group=pick("position_group", GROUPS),
        age_from=age("age_from"),
        age_to=age("age_to"),
        statistic=pick("statistic", STATISTICS),
        players=[p.strip() for p in raw.get("players") or [] if isinstance(p, str) and p.strip()],
    )
    # The intent has to agree with the names read. A small model often reads "most tackles by
    # a full back" as a comparison; with no names in it, it cannot be one. These are
    # consistency rules on the model's own reading, not a second guess at the question.
    named = len(reading.players)
    narrowed = (
        reading.statistic or reading.position_group or reading.sport or reading.gender
        or reading.age_from is not None or reading.age_to is not None
    )
    # The two flag lists are about nobody in particular: a name makes it a question about that
    # player ("is Omar Hassan a late bloomer"), whose answer shows their flags.
    if reading.intent in ("breakouts", "late_bloomers") and named:
        reading.intent = "player" if named == 1 else "compare"
    if reading.intent in ("player", "similar", "compare") and named == 0:
        reading.intent = "leaders" if narrowed else "unsupported"
    elif reading.intent == "compare" and named == 1:
        reading.intent = "player"
    elif reading.intent in ("player", "leaders") and named >= 2:
        reading.intent = "compare"
    # A statistic or a position belongs to one sport, so it settles an unsaid sport, and a
    # statistic from the other sport than the one said is dropped rather than guessed at.
    if reading.statistic and reading.sport is None:
        reading.sport = STATISTICS[reading.statistic]
    if reading.position_group and reading.sport is None:
        reading.sport = "football"
    if reading.statistic and STATISTICS[reading.statistic] != reading.sport:
        reading.statistic = None
    if reading.sport == "table_tennis":
        reading.position_group = None
    # A sport that registers one gender has nothing to choose. The model sometimes reads "girls"
    # into an Arabic question about football; the answer would then be an error, not players.
    module = sports.registry().get(reading.sport or "football")
    if module is not None and len(module.genders) == 1:
        reading.gender = None
    if (
        reading.age_from is not None and reading.age_to is not None
        and reading.age_from > reading.age_to
    ):
        reading.age_from, reading.age_to = reading.age_to, reading.age_from
    return reading


def warm_up(then=None) -> None:
    """Load the assistant's model into Ollama now, in the background, so the first question is
    quick and the model takes the GPU before the summary's larger one asks for memory. `then`
    runs after it, in the same thread: the API passes the summary model's warm-up, so the two
    load one after the other and in that order.

    Loaded second, after the summary model, it was seen to push that model out of memory when
    memory was tight (see config.ollama_summary_num_gpu). Never raises: no Ollama simply means
    no warm-up, and the Ask screen says the model is not running when asked.
    """
    settings = get_settings()
    if not settings.ollama_url:
        return

    def load() -> None:
        body = json.dumps({
            "model": settings.ollama_assistant_model, "prompt": "", "stream": False,
            "keep_alive": "1h",
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{settings.ollama_url.rstrip('/')}/api/generate", data=body,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=300):
                pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            log.info("assistant model not warmed: %s", exc)
        if then is not None:
            then()

    threading.Thread(target=load, name="model-warm-up", daemon=True).start()


def read_question(question: str, *, model: str | None = None, url: str | None = None) -> Reading:
    """Ask the model to fill in the form for one question."""
    settings = get_settings()
    model = model or settings.ollama_assistant_model
    url = url or settings.ollama_url
    if not url:
        raise OllamaUnavailable("No language model is configured (OLLAMA_URL is unset).")
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "format": READING_SCHEMA,
            # Ollama unloads a model after five idle minutes, and loading it again takes most
            # of a minute on a laptop. An hour keeps the question box quick through a session.
            "keep_alive": "1h",
            "options": {"temperature": 0, "seed": 0, "num_predict": 200},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                *_example_turns(),
                {"role": "user", "content": question},
            ],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{url.rstrip('/')}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            reply = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise OllamaUnavailable(
                f"The model {model} is not pulled into Ollama. Run: "
                f"docker exec northstar-ollama ollama pull {model}"
            ) from exc
        raise OllamaUnavailable(f"Ollama answered with an error ({exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OllamaUnavailable(
            "The local language model is not running or did not answer. Start it with: "
            "docker compose -f docker/docker-compose.yml --profile llm up -d ollama"
        ) from exc
    text = (reply.get("message") or {}).get("content", "")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        log.warning("assistant reading was not JSON: %r", text[:200])
        raw = {}
    return _finish(raw if isinstance(raw, dict) else {}, question)


def read_by_rule(question: str) -> Reading:
    """Fill in the same form with fixed rules (services/rule_reader.py), no model needed."""
    return _finish(rule_reader.read(question), question)


def read(question: str) -> tuple[Reading, str]:
    """The reading and which reader made it, "model" or "rules".

    The model reads when it can. When it is not running, or `ASSISTANT_READER=rules` says not to
    use it (a machine where it is too slow), the rules read instead, so Ask still answers and
    the screen says how the question was read."""
    if get_settings().assistant_reader == "rules":
        return read_by_rule(question), "rules"
    try:
        return read_question(question), "model"
    except OllamaUnavailable as error:
        log.info("assistant reading by rule: %s", error)
        return read_by_rule(question), "rules"


def _finish(raw: dict, question: str, team: team_reader.TeamReading | None = None) -> Reading:
    """Clean a raw reading, then apply what is read by rule whichever reader made it."""
    # A question about teams or matches is read wholly by rule, whichever reader ran, so the
    # model's readings of every other question are unchanged.
    if team is not None or (team := team_reader.read(question)) is not None:
        return Reading(intent=team.intent, sport="football", league=team.league, season=team.season,
                       teams=team.teams, aspect=team.aspect, result=team.result,
                       against_xg=team.against_xg, order=team.order, missing=team.missing)
    # A league is not a person: "Premier League" is two capitalised words. A name is dropped
    # only when the whole of it is a league or the nationality, so "محمد المصري" stays.
    raw = {**raw, "players": [
        p for p in raw.get("players") or []
        if not (isinstance(p, str) and (is_league_name(p) or _EGYPTIAN.fullmatch(p.strip())
                                        or arabic.names_a_region(p)))
    ]}
    reading = _clean(raw)
    if (
        not reading.players and not rule_reader.UNSUPPORTED.search(question)
        and (pro := pro_in(question, reading.statistic)) is not None
    ):
        reading.intent = "pro_leaders"
        reading.league, reading.season, reading.statistic = pro["league"], pro["season"], pro["statistic"]
        reading.egypt_eligible = pro["egypt_eligible"]
        # The position comes from the question's own words, not the model's: on the held-out
        # pro questions the model read "forwards" into "top scorers" and "midfielders" into
        # "most assists", which narrowed the answer to a group nobody asked about.
        reading.position_group = rule_reader.position_in(question)
        reading.sport, reading.gender = "football", None
    if (ages := ages_in(question)) is not None:
        reading.age_from, reading.age_to = ages
    # A flag list named in the question, with no player named, is that list.
    if not reading.players and reading.intent != "pro_leaders" and (topic := topic_in(question)) is not None:
        reading.intent = topic
    # Read by rule whichever reader made the reading, so the model's scored fields are unchanged.
    reading.region = arabic.region_in(question)
    return reading


# ---------------------------------------------------------------------------
# Answering, from the services the screens use
# ---------------------------------------------------------------------------
#
# A question asked in Arabic is answered in Arabic (app/services/arabic.py): every handler takes
# `ar` and writes its own sentences in both languages, with the same numbers from the same
# service. Text another service wrote is rewritten only by its fixed pattern; anything else stays
# as written, in English, rather than guessed at.

GROUP_WORDS = {
    "goalkeeper": "goalkeepers", "defender": "defenders", "midfielder": "midfielders",
    "forward": "forwards",
}
STAT_LABELS = {key: (label, unit) for axes in radar.AXES.values() for key, label, unit, _ in axes}
MAX_CANDIDATES = 8

CAN_DO = (
    "I can answer four kinds of question from the match records: who is best at a statistic "
    "in a group (\"top passers among 15 year old midfielders\"), how one player is doing "
    "(\"stats for Omar Hassan\"), who plays like a player (\"players like Omar Hassan\"), and "
    "how two or three players compare (\"compare Omar Hassan and Ali Adel\"). For league "
    "seasons, who leads one on goals, assists, per 90, minutes or appearances (\"top scorers "
    "in the Premier League 2023/24\")."
)
CAN_DO_AR = (
    "أقدر أجاوب على أربعة أنواع من الأسئلة من سجلات المباريات: مين الأفضل في إحصائية داخل مجموعة "
    "(«أحسن مهاجم تحت 17 سنة في الأهداف»)، ومستوى لاعب واحد («مستوى عمر حسن»)، ومين بيلعب زي لاعب "
    "(«لاعبين زي عمر حسن»)، ومقارنة لاعبين أو ثلاثة («قارن بين عمر حسن و علي عادل»). ولمواسم "
    "الدوري: مين المتصدر في الأهداف أو التمريرات الحاسمة أو لكل 90 دقيقة أو الدقائق أو المباريات "
    "(«هدافين الدوري الإنجليزي 2023/24»)."
)


def _say(ar: bool, english: str, arabic_text: str) -> str:
    return arabic_text if ar else english


def _ordinal(n: int) -> str:
    if 11 <= n % 100 <= 13:
        return f"{n}th"
    return str(n) + {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _place(p: int, ar: bool) -> str:
    """A percentile in a table cell: "90th", or "90" under an Arabic المئين column."""
    return str(p) if ar else _ordinal(p)


def _value(value: float, unit: str, ar: bool = False) -> str:
    if ar:
        return arabic.value(value, unit)
    return f"{value}%" if unit == "%" else f"{value} {unit}"


def _stat(key: str, ar: bool) -> str:
    return arabic.stat(key) if ar else STAT_LABELS[key][0]


def _age(label: str, ar: bool) -> str:
    return arabic.age_label(label) if ar else label


def _region_name(code: str, ar: bool) -> str:
    g = regions.GOVERNORATES[code]
    return g.name_ar if ar else g.name


def _ask(ar: bool, kind: str, *names: str) -> str:
    """A follow-up question, worded so the rule reader reads it back (tests/test_assistant.py)."""
    if kind == "player":
        return _say(ar, f"How is {names[0]} doing", f"مستوى {names[0]}")
    if kind == "similar":
        return _say(ar, f"Players like {names[0]}", f"لاعبين زي {names[0]}")
    if kind == "compare":
        return _say(ar, f"Compare {names[0]} and {names[1]}", f"قارن بين {names[0]} و {names[1]}")
    if kind == "late_bloomers":
        return _say(ar, "Who are the late bloomers", "مين المتأخرين في النمو؟")
    return _say(ar, "Who broke out this season", "مين اللي برز الموسم ده؟")


def chips(reading: Reading, ar: bool = False) -> list[str]:
    """The reading in words, for "How this was read"."""
    words = {
        "leaders": ("best in a group", "الأفضل في مجموعة"),
        "player": ("one player's statistics", "إحصائيات لاعب واحد"),
        "similar": ("players like one player", "لاعبون يشبهون لاعبًا"),
        "compare": ("players compared", "مقارنة لاعبين"),
        "breakouts": ("breakouts this season", "طفرات هذا الموسم"),
        "late_bloomers": ("late bloomers", "المتأخرون في النمو"),
        "unsupported": ("not a question these records answer", "سؤال لا تجيب عنه هذه السجلات"),
        "pro_leaders": ("best in a league season", "الأفضل في موسم دوري"),
        "team": ("one club", "نادي واحد"),
        "team_matches": ("one club's matches", "ماتشات نادي"),
        "team_table": ("clubs ranked", "ترتيب الأندية"),
        "team_matchup": ("two clubs head to head", "ناديين قدام بعض"),
    }
    out = [words[reading.intent][1 if ar else 0]]
    if reading.intent in TEAM_INTENTS or reading.missing:
        return out + _team_chips(reading, ar)
    if reading.intent == "pro_leaders":
        if reading.league:
            league = pro_leaders.LEAGUES[reading.league][0]
            out.append(arabic.LEAGUES.get(league, league) if ar else league)
        else:
            out.append(_say(ar, "league not named", "لم يُذكر الدوري"))
        if reading.season:
            out.append(_say(ar, f"season {reading.season}", f"موسم {reading.season}"))
        else:
            out.append(_say(ar, "latest season", "آخر موسم"))
        if reading.egypt_eligible:
            out.append(_say(ar, "Egypt-eligible players only", "المؤهلون لتمثيل مصر فقط"))
        if reading.position_group:
            out.append(arabic.GROUPS[reading.position_group] if ar else GROUP_WORDS[reading.position_group])
        if reading.age_from is not None or reading.age_to is not None:
            out.append(
                f"{arabic.ages(reading.age_from, reading.age_to)} في بداية الموسم" if ar
                else f"aged {ages.words(reading.age_from, reading.age_to)} at the season's start"
            )
        stat = reading.statistic
        if stat in pro_leaders.PUBLISHED:
            label = pro_leaders.PUBLISHED[stat][0]
            out.append(arabic.PRO_STATISTICS.get(label, label) if ar else label.lower())
        elif stat in pro_leaders.NOT_PUBLISHED:
            name = pro_leaders.NOT_PUBLISHED[stat]
            out.append(arabic.PRO_NOT_PUBLISHED.get(name, name) if ar else name)
        else:
            out.append(_say(ar, "no statistic named", "لم تُذكر إحصائية"))
        return out
    if reading.intent == "leaders":
        sport = reading.sport or "football"
        out.append(arabic.SPORTS.get(sport, sport) if ar else sport.replace("_", " "))
        if reading.gender:
            out.append(
                arabic.GENDERS[reading.gender] if ar
                else {"male": "men and boys", "female": "women and girls"}[reading.gender]
            )
        if reading.position_group:
            out.append(arabic.GROUPS[reading.position_group] if ar else GROUP_WORDS[reading.position_group])
        if reading.age_from is not None or reading.age_to is not None:
            if ar:
                out.append(arabic.ages(reading.age_from, reading.age_to))
            elif reading.age_from == reading.age_to:
                out.append(f"aged {reading.age_from}")
            elif reading.age_to is None:
                out.append(f"aged {reading.age_from} and over")
            elif reading.age_from is None:
                out.append(f"aged {reading.age_to} and under")
            else:
                out.append(f"aged {reading.age_from} to {reading.age_to}")
        if reading.region:
            out.append(_say(ar, f"clubs in {_region_name(reading.region, False)}",
                            f"أندية {_region_name(reading.region, True)}"))
    if reading.statistic and reading.intent in ("leaders", "player"):
        out.append(_stat(reading.statistic, ar) if ar else STAT_LABELS[reading.statistic][0].lower())
    if reading.intent not in ("leaders", "breakouts", "late_bloomers"):
        out += [_say(ar, f"player: {name}", f"لاعب: {name}") for name in reading.players]
    return out


def _team_chips(reading: Reading, ar: bool) -> list[str]:
    out = [_say(ar, f"club: {name}", f"نادي: {name}") for name in reading.teams]
    if reading.missing:
        out.append(_say(ar, {"player_events": "on-ball events", "team_events": "possession, shots, cards",
                             "off_pitch": "off the pitch", "competitions": "cups and titles",
                             "players": "a club's players"}[reading.missing],
                        {"player_events": "أحداث بالكرة", "team_events": "استحواذ وتسديدات وكروت",
                         "off_pitch": "خارج الملعب", "competitions": "كاسات وبطولات",
                         "players": "لاعبي النادي"}[reading.missing]))
        return out
    if reading.intent == "team_table":
        if reading.league:
            league = pro_leaders.LEAGUES[reading.league][0]
            out.append(arabic.LEAGUES.get(league, league) if ar else league)
        out.append(_say(ar, "worst first" if reading.order == "worst" else "best first",
                        "الأسوأ الأول" if reading.order == "worst" else "الأحسن الأول"))
    if reading.intent in ("team", "team_table"):
        words = team_answers.ASPECT_WORDS[reading.aspect]
        out.append(words[1] if ar else words[0])
    if reading.result:
        out.append(_say(ar, {"win": "wins", "draw": "draws", "loss": "defeats"}[reading.result],
                        {"win": "المكسب", "draw": "التعادل", "loss": "الخسارة"}[reading.result]))
    if reading.against_xg:
        out.append(_say(ar, "against the chances (xG)", "عكس الفرص (الأهداف المتوقعة)"))
    season = {None: ("latest season", "آخر موسم"), "previous": ("previous season", "الموسم اللي فات")}
    out.append(season[reading.season][1 if ar else 0] if reading.season in season
               else _say(ar, f"season {reading.season}", f"موسم {reading.season}"))
    return out


def _role_label(sport: str | None, ar: bool = False) -> str:
    """What the sport module calls a player's role: a position in football, a style in table
    tennis."""
    module = sports.registry().get(sport or "football")
    label = module.role_label if module is not None else "Role"
    return arabic.ROLE_LABELS.get(label, label) if ar else label


def _result(answer: str, *, columns=(), rows=(), link=None, note="", blocks=(), follow_ups=()) -> dict:
    """An answer. `columns` and `rows` are the plain table every answer can fall back to;
    `blocks` are the same results drawn as cards and bars (see BLOCKS), and `follow_ups` are
    questions the reader can ask next, built from the answer's own players."""
    return {
        "answer": answer, "columns": list(columns), "rows": list(rows), "link": link,
        "note": note, "blocks": list(blocks), "follow_ups": list(dict.fromkeys(follow_ups))[:3],
    }


# BLOCKS: the shapes the Ask screen draws. Every value in them is copied from a service's
# result, the same as the table's cells.
#
# - "bars": {title, items: [{label, sub, display, percentile, player_id}]}, one bar per item,
#   its length the percentile (null draws no bar and says why in `display`).
# - "people": {title, items: [{player_id, name, sub, text, tags}]}, a card per player.
# - "verdict": a pro scouting report's verdict: {player_id, grade, recommendation, confidence,
#   summary, areas: [{label, grade}]}.
# - "compare": {players: [{player_id, name}], rows: [{label, cells: [{display, percentile}]}]}.


def _sub(*parts) -> str:
    return " · ".join(str(p) for p in parts if p)


def _find(db: Session, caller: Caller, name: str) -> list[Player]:
    """Players the caller may open whose name matches, in Arabic or Latin spelling."""
    found = [
        p for p in db.execute(visible_players(caller)).scalars().unique()
        if names.matches(name, p.full_name, p.known_as)
    ]
    # A name typed in full and exactly is that player, even when other names sound alike.
    wanted = " ".join(name.split()).casefold()
    exact = [
        p for p in found
        if wanted in {" ".join((n or "").split()).casefold() for n in (p.full_name, p.known_as)}
    ]
    return [p for p in exact or found if may_view(db, caller, p)[0]]


def _one(db: Session, caller: Caller, name: str, ar: bool = False) -> tuple[Player | None, dict | None]:
    """The single player a name means, or a result that says why there is not one."""
    found = _find(db, caller, name)
    if len(found) == 1:
        return found[0], None
    if not found:
        return None, _result(
            _say(ar,
                 f"No player you may open matches \"{name}\". Check the spelling, or find them on "
                 "the search screen.",
                 f"لا يوجد لاعب يمكنك فتح ملفه يطابق «{name}». راجع الإملاء، أو ابحث عنه في شاشة البحث."),
            link={"label": _say(ar, "Search", "البحث"), "href": "/search"},
        )
    today = date.today()
    found.sort(key=lambda p: p.full_name)
    return None, _result(
        _say(ar, f"{len(found)} players you may open match \"{name}\". Which one did you mean?",
             f"{arabic.players(len(found))} يمكنك فتح ملفاتهم يطابقون «{name}». أيهم تقصد؟"),
        columns=_say(ar, "Player|Role|Age", "اللاعب|المركز|العمر").split("|"),
        rows=[
            {
                "player_id": str(p.id),
                "cells": [p.full_name, p.position or "", _age(age_label(p.date_of_birth, today), ar)],
            }
            for p in found[:MAX_CANDIDATES]
        ],
        note=(_say(ar, f"Showing {MAX_CANDIDATES} of {len(found)}.", f"يظهر {MAX_CANDIDATES} من {len(found)}.")
              if len(found) > MAX_CANDIDATES else ""),
    )


def _explore_link(reading: Reading, ar: bool = False) -> dict:
    params: dict = {"view": "leaders", "sport": reading.sport or "football"}
    if reading.gender:
        params["gender"] = reading.gender
    params["group"] = reading.position_group or "all"
    if reading.age_from is not None:
        params["ageFrom"] = reading.age_from
    if reading.age_to is not None:
        params["ageTo"] = reading.age_to
    if reading.region:
        params["region"] = reading.region
    return {"label": _say(ar, "Open in Explore", "افتح في الاستكشاف"), "href": "/explore?" + urlencode(params)}


def _leaders_note(body: dict, ar: bool) -> str:
    """explore.leaders' note. In Arabic it is written again from the same counts."""
    if not ar:
        return body["note"]
    parts = [
        f"أفضل {explore.LEADERS} في كل إحصائية بين اللاعبين الذين يمكنك فتح ملفاتهم. كل مئين محسوب بين "
        "المجموعة كلها المذكورة أعلاه، فيُقرأ كما يُقرأ في الملف الشخصي."
    ]
    hidden = body["total"] - body["shown"]
    if hidden:
        parts.append(f"{hidden} من {body['total']} محسوبون في الوسيط والمئين لكنهم غير معروضين، لأنك لا تملك "
                     "فتح ملفاتهم.")
    if body.get("region"):
        parts.append(f"المعروضون هم لاعبو أندية {_region_name(body['region'], True)} فقط ({arabic.players(body['listed'])})، "
                     "وكل منهم ما زال مرتّبًا بين المجموعة كلها في كل المحافظات.")
    empty = sum(b["median"] is None for b in body["boards"])
    if empty:
        parts.append(f"{empty} من {len(body['boards'])} إحصائيات بلا متصدرين: أقل من {explore.MIN_COHORT} لاعبين "
                     "لديهم بيانات فيها، أو كلهم بنفس القيمة.")
    needed = "450 دقيقة من كرة القدم" if body["sport"] == "football" else "20 شوطًا"
    parts.append(f"يُشترط أن يكون للاعب {needed} مسجلة وموافقة على التحليلات ليُضمَّن.")
    return " ".join(parts)


def _answer_leaders(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    try:
        body = explore.leaders(
            db, caller, sport=reading.sport, gender=reading.gender,
            group=reading.position_group, age_from=reading.age_from, age_to=reading.age_to,
            region=reading.region, own_age=False,
        )
    except explore.ExploreError as error:
        return _result(str(error))
    link = _explore_link(reading, ar)
    note = _leaders_note(body, ar)
    population = arabic.population(body["population"]) if ar else body["population"]
    boards = {b["key"]: b for b in body["boards"]}
    where_en = f" at clubs in {_region_name(reading.region, False)}" if reading.region else ""
    where_ar = f" من أندية {_region_name(reading.region, True)}" if reading.region else ""

    if reading.statistic:
        board = boards.get(reading.statistic)
        label, unit = STAT_LABELS[reading.statistic]
        label_ar = arabic.stat(reading.statistic)
        if board is None:
            return _result(
                _say(ar,
                     f"{label} is not compared for goalkeepers: the records hold no goalkeeping "
                     "statistics, so goalkeepers are compared on passing and distance only.",
                     f"{label_ar} لا تُقارن لحراس المرمى: السجلات لا تحتوي إحصائيات حراسة، فالحراس يُقارنون "
                     "في التمرير والمسافة فقط."),
                link=link,
            )
        if not board["leaders"]:
            if board["median"] is None:
                reason = _say(ar, "too few players have it on record, or they all have the same value. Try "
                                  "a wider age range or every position",
                              "عدد قليل جدًا من اللاعبين لديهم بيانات فيها، أو كلهم بنفس القيمة. جرّب مدى أعمار "
                              "أوسع أو كل المراكز")
            elif reading.region:
                reason = _say(ar, f"none of them is at a club in {_region_name(reading.region, False)} "
                                  "and yours to open",
                              f"لا أحد منهم في نادٍ في {_region_name(reading.region, True)} ويمكنك فتح ملفه")
            else:
                reason = _say(ar, "none of them are players you may open",
                              "لا أحد منهم من اللاعبين الذين يمكنك فتح ملفاتهم")
            return _result(
                _say(ar, f"No leaders for {label.lower()} among {population}: {reason}.",
                     f"لا متصدرين في {label_ar} بين {population}: {reason}."),
                link=link, note=note,
            )
        direction = "" if board["higher_is_better"] else _say(ar, " (lower is better)", " (الأقل أفضل)")
        top = board["leaders"]
        follow = [_ask(ar, "player", top[0]["full_name"]), _ask(ar, "similar", top[0]["full_name"])]
        if len(top) > 1:
            follow.append(_ask(ar, "compare", top[0]["full_name"], top[1]["full_name"]))
        blocks = [{
            "type": "bars",
            "title": _say(ar, f"{label}, percentile among {population}", f"{label_ar}، المئين بين {population}"),
            "items": [
                {
                    "label": leader["full_name"], "player_id": str(leader["player_id"]),
                    "sub": _sub(leader["position"], _age(leader["age_label"], ar)),
                    "display": _value(leader["value"], unit, ar), "percentile": leader["percentile"],
                }
                for leader in top
            ],
        }]
        median = _value(board["median"], unit, ar)
        return _result(
            _say(ar,
                 f"Best for {label.lower()}{direction}{where_en}, ranked among {population}. "
                 f"The median is {median}." if reading.region else
                 f"Best for {label.lower()}{direction} among {population}. The median is {median}.",
                 f"الأفضل في {label_ar}{direction}{where_ar}، مرتّبين بين {population}. الوسيط {median}."
                 if reading.region else
                 f"الأفضل في {label_ar}{direction} بين {population}. الوسيط {median}."),
            columns=[_say(ar, "Player", "اللاعب"), _role_label(body["sport"], ar), _say(ar, "Age", "العمر"),
                     label_ar if ar else label, _say(ar, "Percentile", "المئين")],
            rows=[
                {
                    "player_id": str(leader["player_id"]),
                    "cells": [
                        leader["full_name"], leader["position"] or "", _age(leader["age_label"], ar),
                        _value(leader["value"], unit, ar), _place(leader["percentile"], ar),
                    ],
                }
                for leader in top
            ],
            link=link, note=note, blocks=blocks, follow_ups=follow,
        )

    tops = [(board, board["leaders"][0]) for board in body["boards"] if board["leaders"]]
    if not tops:
        return _result(
            _say(ar, f"No leaders{where_en} among {population}.", f"لا متصدرين{where_ar} بين {population}."),
            link=link, note=note,
        )

    def board_label(board: dict) -> str:
        return arabic.stat(board["key"]) if ar else board["label"]

    rows = [
        {
            "player_id": str(leader["player_id"]),
            "cells": [
                leader["full_name"], board_label(board), _value(leader["value"], board["unit"], ar),
                _place(leader["percentile"], ar),
            ],
        }
        for board, leader in tops
    ]
    blocks = [{
        "type": "bars",
        "title": _say(ar, f"The best on each statistic, percentile among {population}",
                      f"الأفضل في كل إحصائية، المئين بين {population}"),
        "items": [
            {
                "label": leader["full_name"], "player_id": str(leader["player_id"]),
                "sub": board_label(board), "display": _value(leader["value"], board["unit"], ar),
                "percentile": leader["percentile"],
            }
            for board, leader in tops
        ],
    }]
    first = tops[0][1]["full_name"]
    return _result(
        _say(ar, f"The best on each statistic{where_en}, ranked among {population}." if reading.region
             else f"The best on each statistic among {population}.",
             f"الأفضل في كل إحصائية{where_ar}، مرتّبين بين {population}." if reading.region
             else f"الأفضل في كل إحصائية بين {population}."),
        columns=_say(ar, "Player|Statistic|Value|Percentile", "اللاعب|الإحصائية|القيمة|المئين").split("|"),
        rows=rows, link=link, note=note, blocks=blocks,
        follow_ups=[_ask(ar, "player", first), _ask(ar, "similar", first)],
    )


def _flags(db: Session, caller: Caller, player: Player) -> tuple[list[str], str | None]:
    """The model flags on a player, only for a caller the profile would show them to."""
    if not permissions(db, caller, player)["can_see_flags"]:
        return [], None
    return [f["label"] for f in flags.flags_for_player(db, player.id)], flags.flag_reason(db, player.id)


def _tags(tags: list[str], ar: bool) -> list[str]:
    return [arabic.TAGS.get(t, t) for t in tags] if ar else tags


def _verdict(db: Session, caller: Caller, player: Player, ar: bool = False) -> dict | None:
    """A pro adult's scouting report verdict, or None when there is no report for them.

    In Arabic the recommendation and confidence are translated on the screen from their fixed
    values; the report's own summary stays as the report wrote it."""
    if player.is_minor or (player.primary_sport or "football") != "football":
        return None
    report = scouting_report.player_report(db, caller, player)["report"]
    if report is None:
        return None
    competition = report["competition"]
    return {
        "type": "verdict", "player_id": str(player.id), "grade": report["level_grade"],
        "recommendation": report["recommendation"], "confidence": report["confidence"],
        "summary": report["summary"],
        "context": (
            f"{arabic.LEAGUES.get(competition, competition)} {report['season']}، بين {arabic.players(report['population'])} "
            f"في نفس المركز، {report['minutes']:,} دقيقة" if ar else
            f"{competition} {report['season']}, among {report['population']} "
            f"{report['group_label'].lower()}, {report['minutes']:,} minutes"
        ),
        "areas": [{"label": a["label"], "grade": a["grade"]} for a in report["areas"] if a["graded"]],
    }


def _radar_note(body: dict, axes: list[dict], ar: bool) -> str:
    """radar.player_radar's note. In Arabic it is written again from the same axes."""
    if not ar:
        return body["note"]
    parts = ["كل محور مئين بين اللاعبين المذكورين: 50 هو المنتصف، والأعلى أفضل في كل المحاور."]
    missing = sum(a["percentile"] is None for a in axes)
    if missing:
        parts.append(f"{missing} من {len(axes)} بلا مئين: أقل من {radar.MIN_COHORT} لاعبين مشابهين لديهم بيانات "
                     "فيها، أو كلهم بنفس القيمة.")
    if "goalkeeping" in body["note"]:
        parts.append("لا تحتوي البيانات إحصائيات حراسة (التصديات، الأهداف المستقبلة)، فالحارس يُعرض في التمرير "
                     "والمسافة فقط.")
    return " ".join(parts)


def _answer_player(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    if not reading.players:
        return _result(_say(ar, "Which player? Name them in the question.", "أي لاعب؟ اذكر اسمه في السؤال."))
    player, problem = _one(db, caller, reading.players[0], ar)
    if problem:
        return problem
    today = date.today()
    body = radar.player_radar(db, player)
    link = {"label": _say(ar, "Open profile", "افتح الملف"), "href": f"/players/{player.id}"}
    clubs = organization_names(db, [player.id])
    flag_labels, flag_reason = _flags(db, caller, player)
    verdict = _verdict(db, caller, player, ar)
    tier = None
    if player.tier:
        tier = _say(ar, f"{player.tier} tier", f"فئة {arabic.TIERS.get(player.tier, player.tier)}")
    card = {
        "type": "people", "title": None,
        "items": [{
            "player_id": str(player.id), "name": player.full_name,
            "sub": _sub(player.position, _age(age_label(player.date_of_birth, today), ar), clubs.get(player.id),
                        tier),
            "text": (arabic.reason(flag_reason) if ar else flag_reason) or "", "tags": _tags(flag_labels, ar),
        }],
    }
    follow = [_ask(ar, "similar", player.full_name)]
    if "late bloomer" in flag_labels:
        follow.append(_ask(ar, "late_bloomers"))
    if verdict:
        follow.append(_ask(ar, "breakouts"))

    if not body["axes"]:
        if verdict:
            return _result(
                _say(ar, f"{player.full_name}: the scouting report's verdict, from the league season.",
                     f"{player.full_name}: حكم تقرير الكشافة، من موسم الدوري."),
                link={"label": _say(ar, "Open the scouting report", "افتح تقرير الكشافة"),
                      "href": f"/players/{player.id}/report"},
                blocks=[card, verdict], follow_ups=follow,
            )
        note = arabic.fixed(body["note"]) if ar else body["note"]
        return _result(f"{player.full_name}: {note}", link=link, blocks=[card], follow_ups=follow)
    # The statistic asked about first, then the rest as the radar orders them.
    axes = sorted(body["axes"], key=lambda a: a["key"] != reading.statistic)
    population = arabic.population(body["population"]) if ar else body["population"]
    role = player.position or _say(ar, "no " + _role_label(player.primary_sport).lower(),
                                   "بدون " + _role_label(player.primary_sport, True))
    who = f"{player.full_name} ({role}{_say(ar, ', ', '، ')}{_age(age_label(player.date_of_birth, today), ar)})"
    few = _say(ar, ", too few players to rank", "، لاعبون قليلون جدًا للترتيب")
    bars = {
        "type": "bars", "title": _say(ar, f"Percentile among {population}", f"المئين بين {population}"),
        "items": [
            {
                "label": arabic.stat_label(a["label"]) if ar else a["label"], "player_id": None, "sub": "",
                "display": _value(a["value"], a["unit"], ar) + ("" if a["percentile"] is not None else few),
                "percentile": a["percentile"],
            }
            for a in axes
        ],
    }
    return _result(
        _say(ar, f"{who}, compared among {population}.", f"{who}، مقارنةً بـ{population}."),
        columns=_say(ar, "Statistic|Value|Percentile", "الإحصائية|القيمة|المئين").split("|"),
        rows=[
            {
                "player_id": None,
                "cells": [
                    arabic.stat_label(a["label"]) if ar else a["label"], _value(a["value"], a["unit"], ar),
                    _place(a["percentile"], ar) if a["percentile"] is not None
                    else _say(ar, "not enough players", "لاعبون غير كافين"),
                ],
            }
            for a in axes
        ],
        link=link, note=_radar_note(body, axes, ar),
        blocks=[card, *([verdict] if verdict else []), bars], follow_ups=follow,
    )


def _answer_similar(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    if not reading.players:
        return _result(_say(ar, "Like which player? Name them in the question.",
                            "يشبهون أي لاعب؟ اذكر اسمه في السؤال."))
    player, problem = _one(db, caller, reading.players[0], ar)
    if problem:
        return problem
    body = similar.similar_players(db, caller, player)
    link = {"label": _say(ar, "Open profile", "افتح الملف"), "href": f"/players/{player.id}"}
    if not body["items"]:
        return _result(
            _say(ar, f"No similar players for {player.full_name}. {body['note']}",
                 f"لا لاعبين مشابهين لـ{player.full_name}. {arabic.fixed(body['note'])}"),
            link=link,
        )
    football = player.primary_sport in (None, "football")
    note = body["note"] if not ar else (
        f"المقارنة على سجل المباريات فقط ({'لكل 90 دقيقة' if football else 'لكل شوط'})، مع لاعبين من نفس الرياضة "
        "والجنس، في أي عمر. تجد لاعبين يؤدون دورًا مشابهًا بشكل جيد، ولاعبين في مستوى مشابه جزئيًا فقط."
    )

    def alike(item: dict) -> list[str]:
        return [arabic.stat_label(a) for a in item["alike"]] if ar else item["alike"]

    first = body["items"][0]["full_name"]
    return _result(
        _say(ar, f"Players whose match record is most like that of {player.full_name}, closest first.",
             f"اللاعبون الأقرب في سجل مبارياتهم إلى {player.full_name}، الأقرب أولًا."),
        columns=[_say(ar, "Player", "اللاعب"), _role_label(player.primary_sport, ar), _say(ar, "Age", "العمر"),
                 _say(ar, "Most alike on", "الأكثر تشابهًا في")],
        rows=[
            {
                "player_id": str(item["player_id"]),
                "cells": [
                    item["full_name"], item["position"] or "", _age(item["age_label"], ar),
                    _say(ar, ", ", "، ").join(alike(item)),
                ],
            }
            for item in body["items"]
        ],
        link=link, note=note,
        blocks=[{
            "type": "people", "title": None,
            "items": [
                {
                    "player_id": str(item["player_id"]), "name": item["full_name"],
                    "sub": _sub(item["position"], _age(item["age_label"], ar)),
                    "text": "",
                    "tags": [f"يشبهه في {a}" for a in alike(item)] if ar
                    else [f"alike on {a.lower()}" for a in item["alike"]],
                }
                for item in body["items"]
            ],
        }],
        follow_ups=[_ask(ar, "compare", player.full_name, first), _ask(ar, "player", first)],
    )


def _answer_compare(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    asked = reading.players[:3]
    if len(asked) < 2:
        return _result(_say(ar, "Compare whom? Name two or three players in the question.",
                            "قارن بين مين؟ اذكر اسمين أو ثلاثة في السؤال."))
    players = []
    for name in asked:
        player, problem = _one(db, caller, name, ar)
        if problem:
            return problem
        players.append(player)
    if len({p.primary_sport for p in players}) > 1:
        return _result(_say(ar, "Those players play different sports, so their statistics do not compare.",
                            "هؤلاء اللاعبون يلعبون رياضات مختلفة، فإحصائياتهم لا تُقارن."))
    radars = [radar.player_radar(db, p) for p in players]
    keys = [a["key"] for a in max(radars, key=lambda r: len(r["axes"]))["axes"]]
    compare_link = {
        "label": _say(ar, "Open in Compare", "افتح في المقارنة"),
        "href": "/compare?players=" + ",".join(str(p.id) for p in players),
    }
    follow = [_ask(ar, "similar", p.full_name) for p in players]
    if not keys:
        # Pros have league seasons rather than match records: compare their verdicts instead.
        verdicts = [_verdict(db, caller, p, ar) for p in players]
        if any(verdicts):
            return _result(
                _say(ar, "Their scouting reports side by side, each among their own position group.",
                     "تقارير الكشافة جنبًا إلى جنب، كل لاعب بين مجموعة مركزه."),
                link=compare_link,
                blocks=[
                    v or {"type": "people", "title": None, "items": [{
                        "player_id": str(p.id), "name": p.full_name, "sub": "",
                        "text": _say(ar, "No scouting report: " + r["note"],
                                     "لا يوجد تقرير كشافة: " + (arabic.fixed(r["note"]) or "")),
                        "tags": []}]}
                    for p, v, r in zip(players, verdicts, radars)
                ],
                follow_ups=follow,
            )
    by_player = [{a["key"]: a for a in r["axes"]} for r in radars]
    missing = _say(ar, "n/a", "غير متاح")

    def cell(axes: dict, key: str) -> str:
        a = axes.get(key)
        if a is None:
            return missing
        if a["percentile"] is None:
            place = _say(ar, "no percentile", "بلا مئين")
        else:
            place = _say(ar, _ordinal(a["percentile"]), arabic.percentile(a["percentile"]))
        return f"{_value(a['value'], a['unit'], ar)} ({place})"

    if ar:
        among = "؛ ".join(
            f"{p.full_name} بين {arabic.population(r['population'])}" if r["population"]
            else f"{p.full_name}: {arabic.fixed(r['note'])}"
            for p, r in zip(players, radars)
        )
    else:
        among = "; ".join(
            f"{p.full_name} among {r['population']}" if r["population"]
            else f"{p.full_name}: {r['note']}"
            for p, r in zip(players, radars)
        )
    return _result(
        _say(ar, "Each value with its percentile among comparable players. " + among + ".",
             "كل قيمة مع مئينها بين لاعبين مشابهين. " + among + "."),
        columns=[_say(ar, "Statistic", "الإحصائية"), *(p.full_name for p in players)],
        rows=[
            {"player_id": None, "cells": [_stat(k, ar), *(cell(a, k) for a in by_player)]}
            for k in keys
        ],
        link=compare_link,
        blocks=[{
            "type": "compare",
            "players": [{"player_id": str(p.id), "name": p.full_name} for p in players],
            "rows": [
                {
                    "label": _stat(k, ar),
                    "cells": [
                        {"display": _value(a[k]["value"], a[k]["unit"], ar), "percentile": a[k]["percentile"]}
                        if k in a else {"display": missing, "percentile": None}
                        for a in by_player
                    ],
                }
                for k in keys
            ],
        }],
        follow_ups=follow,
        note=_say(ar,
                  "Each player is placed among players like them, so two percentiles can come from "
                  "different groups.",
                  "كل لاعب يوضع بين لاعبين يشبهونه، فقد يأتي مئينان من مجموعتين مختلفتين."),
    )


def _answer_breakouts(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    found, season = scout_home._breakouts(db, caller, date.today())
    link = {"label": _say(ar, "Open the scout home", "افتح صفحة الكشاف"), "href": "/scout"}
    if not found:
        return _result(_say(ar, "No breakouts this season among the players you may open.",
                            "لا طفرات هذا الموسم بين اللاعبين الذين يمكنك فتح ملفاتهم."), link=link)

    def why(b: dict) -> str:
        return arabic.reason(b["reason"]) if ar else b["reason"]

    first = found[0]["fullName"]
    return _result(
        _say(ar,
             f"Players aged 18 to 23 whose share of their team's chances clearly rose in {season} on "
             "the season before, strongest first. A claim to check, not a verdict.",
             f"لاعبون من 18 إلى 23 سنة ارتفع نصيبهم من فرص فريقهم بوضوح في {season} عن الموسم السابق، الأقوى "
             "أولًا. ادعاء يُتحقق منه، لا حكم."),
        columns=_say(ar, "Player|Club|Age|Why", "اللاعب|النادي|العمر|السبب").split("|"),
        rows=[
            {"player_id": b["playerId"], "cells": [b["fullName"], b["club"] or "", _age(b["ageLabel"], ar), why(b)]}
            for b in found
        ],
        link=link,
        note=_say(ar, "How often the breakout detector is right is in ml/README.md, \"Pro tier\".",
                  "مدى صحة كاشف الطفرات منشور في ml/README.md، قسم «Pro tier»."),
        blocks=[{
            "type": "people", "title": None,
            "items": [
                {
                    "player_id": b["playerId"], "name": b["fullName"],
                    "sub": _sub(b["position"], _age(b["ageLabel"], ar), b["club"]),
                    "text": why(b) + ".", "tags": _tags(["breakout"], ar),
                }
                for b in found
            ],
        }],
        follow_ups=[_ask(ar, "player", first), _ask(ar, "similar", first), _ask(ar, "late_bloomers")],
    )


def _answer_late_bloomers(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    if caller.is_player:
        return _result(_say(ar,
                            "The models' flags are for coaches, scouts and federation staff, so they are not "
                            "shown here.",
                            "علامات النماذج للمدربين والكشافين وموظفي الاتحاد، فلا تظهر هنا."))
    found = [
        f for f in scout_home._late_bloomers(db, caller, date.today())
        if permissions(db, caller, db.get(Player, uuid.UUID(f["playerId"])))["can_see_flags"]
    ]
    if not found:
        return _result(_say(ar, "No late-bloomer flags among the players you may open.",
                            "لا علامات نضج متأخر بين اللاعبين الذين يمكنك فتح ملفاتهم."))

    def why(f: dict) -> str:
        return arabic.reason(f["reason"]) if ar else f["reason"]

    first = found[0]["fullName"]
    return _result(
        _say(ar,
             "Young players the models think are behind their age group in growth, not in ability. "
             "Federation staff review each one.",
             "لاعبون صغار ترى النماذج أنهم متأخرون عن فئتهم العمرية في النمو، لا في القدرة. موظفو الاتحاد "
             "يراجعون كل حالة."),
        columns=_say(ar, "Player|Club|Age|Why", "اللاعب|النادي|العمر|السبب").split("|"),
        rows=[
            {"player_id": f["playerId"], "cells": [f["fullName"], f["club"] or "", _age(f["ageLabel"], ar), why(f)]}
            for f in found
        ],
        note=_say(ar, "How often the late-bloomer detector is right is in ml/README.md.",
                  "مدى صحة كاشف النضج المتأخر منشور في ml/README.md."),
        blocks=[{
            "type": "people", "title": None,
            "items": [
                {
                    "player_id": f["playerId"], "name": f["fullName"],
                    "sub": _sub(f["position"], _age(f["ageLabel"], ar), f["club"]),
                    "text": why(f),
                    "tags": _tags(["late bloomer", *(["confirmed"] if f["status"] == "confirmed" else [])], ar),
                }
                for f in found
            ],
        }],
        follow_ups=[_ask(ar, "player", first), _ask(ar, "similar", first), _ask(ar, "breakouts")],
    )


def _answer_pro_leaders(db: Session, caller: Caller, reading: Reading, ar: bool = False) -> dict:
    try:
        body = pro_leaders.leaders(
            db, caller, league=reading.league, season=reading.season, statistic=reading.statistic,
            position_group=reading.position_group, age_from=reading.age_from, age_to=reading.age_to,
            egypt_eligible=reading.egypt_eligible,
        )
    except pro_leaders.ProLeadersError as error:
        return _result(str(error))
    competition = arabic.LEAGUES.get(body["competition"], body["competition"]) if ar else body["competition"]
    where = f"{competition} {body['season']}"
    label = arabic.PRO_STATISTICS.get(body["label"], body["label"]) if ar else body["label"]
    has_ages = reading.age_from is not None or reading.age_to is not None
    if ar:
        group = arabic.GROUPS[reading.position_group] if reading.position_group else ""
        if reading.egypt_eligible:
            group = f"{group or 'اللاعبين'} المؤهلين لتمثيل مصر"
        ages_said = f"، {arabic.ages(reading.age_from, reading.age_to)} في بداية الموسم" if has_ages else ""
        left = "؛ ".join(f"{n} مستبعدون: {arabic.left_out(why)}" for why, n in body["left_out"].items())
        note = " ".join(filter(None, [
            f"لكل 90 دقيقة فقط للاعبين الذين لعبوا {pro_leaders.MIN_MINUTES_PER_90} دقيقة أو أكثر."
            if body["per_90"] else "",
            f"{left}." if left else "",
            "من مجاميع الموسم في FootyStats.",
        ]))
        if not body["leaders"]:
            return _result(f"لا يوجد {group or 'لاعبون'} مسجلون في {where}{ages_said}.", note=note)
        headline = (f"{label}، {where}{'، ' + group if group else ''}{ages_said}. "
                    f"{arabic.players(body['considered'])} في الترتيب.")
        columns = ["اللاعب", "النادي", "المركز", "العمر", label, "الدقائق"]
    else:
        group = f" {GROUP_WORDS[reading.position_group]}" if reading.position_group else ""
        if reading.egypt_eligible:
            group = f" Egypt-eligible{group or ' players'}"
        ages_said = f", aged {ages.words(reading.age_from, reading.age_to)} at the season's start" if has_ages else ""
        left = "; ".join(f"{n} left out: {why}" for why, n in body["left_out"].items())
        note = " ".join(filter(None, [
            f"Per 90 only for players with {pro_leaders.MIN_MINUTES_PER_90}+ minutes." if body["per_90"] else "",
            f"{left}." if left else "",
            "From FootyStats' season totals.",
        ]))
        if not body["leaders"]:
            who = group if group.endswith("players") else f"{group} players"
            return _result(f"No{who} on record for {where}{ages_said}.", note=note)
        headline = (f"{label}, {where}{', ' + group.strip() if group else ''}{ages_said}. "
                    f"{body['considered']} players ranked.")
        columns = ["Player", "Club", "Position", "Age", label, "Minutes"]
    top = body["leaders"]
    return _result(
        headline,
        columns=columns,
        rows=[
            {
                "player_id": leader["player_id"],
                "cells": [
                    leader["name"], leader["club"] or "",
                    (arabic.ONE_OF_GROUP.get(leader["position_group"], leader["position_group"]) if ar
                     else leader["position_group"]) or "",
                    "" if leader["age"] is None else str(leader["age"]),
                    str(leader["value"]), f"{leader['minutes']:,}",
                ],
            }
            for leader in top
        ],
        note=note,
        follow_ups=[_ask(ar, "player", top[0]["name"])],
    )


_ANSWERS = {
    "leaders": _answer_leaders,
    "player": _answer_player,
    "similar": _answer_similar,
    "compare": _answer_compare,
    "breakouts": _answer_breakouts,
    "late_bloomers": _answer_late_bloomers,
    "pro_leaders": _answer_pro_leaders,
}


def answer(db: Session, caller: Caller, question: str) -> dict:
    """Read the question, run it as the caller, and say what was read and what was found.

    The answer is in the question's language (`language`), and `not_used` lists what the
    question asked for that the answer could not use (speed, a side of the pitch, several
    governorates), so nothing asked for is dropped without a word."""
    # A question about teams or matches is read by rule before the model is asked, with the
    # clubs on record as well, so a club outside team_reader.CLUBS is found by its full name.
    team = team_reader.read(question, clubs=team_answers.clubs_on_record(db))
    if team is not None:
        reading, reader = _finish({}, question, team), "rules"
    else:
        reading, reader = read(question)
    ar = arabic.is_arabic(question, reading.players)
    if reading.intent in TEAM_INTENTS or reading.missing:
        result = _result(**team_answers.answer(db, caller, reading, ar))
    else:
        handler = _ANSWERS.get(reading.intent)
        result = handler(db, caller, reading, ar) if handler else _result(CAN_DO_AR if ar else CAN_DO)
    return {
        "question": question,
        "reading": dict(reading.__dict__),
        "chips": chips(reading, ar),
        "reader": reader,
        "model": get_settings().ollama_assistant_model if reader == "model" else None,
        "language": "ar" if ar else "en",
        "not_used": arabic.not_used(question, intent=reading.intent, region=reading.region, arabic=ar),
        **result,
    }
