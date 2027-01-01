"""Reading a scout's phrase as a concept (app/concepts.py), and filtering on it.

The evaluation runs the production reader on every phrase in tests/search_phrases.py, once
with keywords alone (the baseline) and once with the embedding model, and prints both:

    cd apps/api && pytest -s tests/test_concepts.py -k evaluation

The model tests skip when fastembed or the model is not available. Set NORTHSTAR_MODELS_DIR
to a directory holding the downloaded model, or let fastembed download it (about 240 MB).

History, so the numbers are read correctly
------------------------------------------
- The model alone, reading whole phrases, lost to keywords on the tune half (53/76 against
  62/76). It reads single short words badly: Arabic names sat closest to the "potential"
  description at 0.66 to 0.77. So the model only ever reads what is left of a phrase after
  keywords, and only when that is two words or more.
- The threshold, 0.60, was chosen on the tune half with that design, as the one with the
  fewest phrases read as the wrong concept among those with the most right.
- The first held-out run, before the reader was wired into the search: keywords 51/61, with
  the model 54/61. It also showed that "height" was a keyword for tall, so "below average
  height" read as tall; it was removed. The numbers printed now are the production reader,
  after that fix and after merging in the search's earlier "no data" word list.
- The table tennis rating ("highly rated", "beats strong opponents") was added on 2026-10-08,
  with 13 labelled phrases written before its descriptions. Before it: tune 73/83 with the
  model (3 wrong concepts), held out 58/65 (1). After: tune 80/90 (3), held out 62/69 (1);
  no earlier phrase changed reading, and the model read all four held-out rating phrases right
  (keywords alone missed the Arabic one). Two-word keywords came with it, because "strong"
  alone already meant physical strength (no data). A first version also kept one-word
  keywords next to a two-word one, which read "wins against stronger players" as both the
  rating and "wins most matches" and pushed the tune half to 4 wrong; a two-word keyword is now
  the whole reading of its phrase.
- Overlooked talent replaced the late-bloomer concept on 2026-12-22, with ten labelled phrases
  written before its descriptions; the late-bloomer phrases became asks with no data. Before, with
  the model: tune 80/90 (3 wrong concepts), held out 62/69 (1). After: 87/97 (3) and 63/72 (0).
  Keywords alone went from 56/69 to 57/72 held out, because two of the three new phrases hold no
  word to match ("better than people realise"). The keywords were extended from the tune half
  only, so that floor moved from 0.80 to 0.79; every earlier phrase still reads as well.
- One caveat these numbers cannot remove: the phrases, the keywords, the descriptions and
  the filler words were all written by the same person, so the evaluation is kinder than real
  scouts would be.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app import concepts
from tests.search_phrases import CROSS_SPORT, PHRASES, half


def _expected_kind(label: str) -> str:
    return label


def _predicted(reading: concepts.Reading) -> str:
    """One label per phrase, the way PHRASES is labelled."""
    ids = [c.id for c, _, _ in reading.concepts]
    if not ids:
        return "name" if reading.leftover else "nothing"
    labels = {"no_data" if i.startswith("no_data") else i for i in ids}
    return labels.pop() if len(labels) == 1 else "mixed"


def _wrong_concepts(reading: concepts.Reading, label: str) -> int:
    return sum(1 for c, _, _ in reading.concepts if c.answerable and c.id != label)


def _evaluate(reader, which: str) -> tuple[int, int, int, list[str]]:
    right = wrong = 0
    misses = []
    pool = {p: label for p, label in PHRASES.items() if half(p) == which}
    for phrase, label in pool.items():
        reading = concepts.read(concepts.WORD.findall(phrase), reader)
        got = _predicted(reading)
        right += got == label
        wrong += _wrong_concepts(reading, label)
        if got != label:
            misses.append(f"{phrase!r}: want {label}, got {got}")
    return right, len(pool), wrong, misses


@pytest.fixture(scope="module")
def reader():
    pytest.importorskip("fastembed")
    loaded = concepts.get_reader()
    if loaded is None:
        pytest.skip("the embedding model could not be loaded (offline, or not downloaded)")
    return loaded


@pytest.mark.parametrize("which", ["tune", "held out"])
def test_evaluation_keywords_alone(which):
    right, total, wrong, misses = _evaluate(None, which)
    print(f"\nkeywords alone, {which}: {right}/{total} right, {wrong} read as the wrong concept")
    for miss in misses:
        print("   ", miss)
    assert right / total >= {"tune": 0.80, "held out": 0.79}[which]


@pytest.mark.parametrize("which", ["tune", "held out"])
def test_evaluation_with_the_model(reader, which):
    right, total, wrong, misses = _evaluate(reader, which)
    print(f"\nwith the model, {which}: {right}/{total} right, {wrong} read as the wrong concept")
    for miss in misses:
        print("   ", miss)
    baseline, _, _, _ = _evaluate(None, which)
    # Held, so a change that makes the model worse than keywords cannot pass quietly.
    assert right >= baseline
    assert wrong <= 3


@pytest.mark.parametrize("use_model", [False, True])
def test_a_football_phrase_is_never_read_as_a_table_tennis_statistic(request, use_model):
    """Read as anything else, or as a name, is a miss; read as a table tennis statistic, it
    would filter a football search down to table tennis players and say it had helped."""
    reader = request.getfixturevalue("reader") if use_model else None
    table_tennis = {c.id for c in concepts.stat_concepts() if c.sports == ("table_tennis",)}
    for phrase in CROSS_SPORT:
        reading = concepts.read(concepts.WORD.findall(phrase), reader)
        assert not {c.id for c, _, _ in reading.concepts} & table_tennis, phrase


def test_names_never_reach_the_model_alone(reader):
    """One word left over always goes to name search, whatever the model would say."""
    for name in ("Kandil", "الشناوي", "كريم", "Ziad"):
        reading = concepts.read([name], reader)
        assert reading.concepts == [] and reading.leftover == [name]


def test_a_concept_phrase_does_not_search_its_other_words_as_names():
    reading = concepts.read(["physically", "small"], None)
    assert [c.id for c, _, _ in reading.concepts] == ["small_for_age"]
    assert reading.leftover == [] and reading.unused == ["physically"]


def test_filler_is_not_searched_as_a_name():
    reading = concepts.read(concepts.WORD.findall("small for his age"), None)
    assert [c.id for c, _, _ in reading.concepts] == ["small_for_age"]
    assert reading.leftover == []


def test_stat_concepts_come_from_the_sport_modules():
    ids = {c.id: c for c in concepts.stat_concepts()}
    assert ids["goals_per_90"].sports == ("football",)
    assert ids["match_win_rate"].sports == ("table_tennis",)
    assert "goals" in ids["goals_per_90"].keywords


def test_a_new_sport_brings_its_own_search_concepts(tmp_path):
    """The config-change claim, for search: a module nobody wrote code for."""
    import json
    import shutil

    from app import sports

    for existing in sports.default_modules_dir().glob("*.json"):
        shutil.copy(existing, tmp_path / existing.name)
    (tmp_path / "squash.json").write_text(
        json.dumps(
            {
                "sport": "squash",
                "label": "Squash",
                "roles": {"label": "Style", "values": ["attacking", "defensive"]},
                "usesTier": False,
                "periods": {
                    "squash.match.v1": {
                        "periodType": "match",
                        "label": "Matches",
                        "schema": {
                            "type": "object",
                            "required": ["games_won", "games_lost"],
                            "additionalProperties": False,
                            "properties": {
                                "games_won": {"type": "integer", "minimum": 0},
                                "games_lost": {"type": "integer", "minimum": 0},
                            },
                        },
                        "derived": [
                            {
                                "key": "game_win_rate",
                                "label": "Games won",
                                "numerator": ["games_won"],
                                "denominator": ["games_won", "games_lost"],
                                "search": {
                                    "better": "higher",
                                    "minBasis": 3,
                                    "describe": ["wins most of his games"],
                                    "keywords": ["unbeatable"],
                                },
                            }
                        ],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    modules = sports.registry(str(tmp_path))
    found = {c.id: c for c in concepts.stat_concepts(modules)}
    assert found["game_win_rate"].sports == ("squash",)


def test_a_searchable_stat_must_say_what_asking_for_it_sounds_like(tmp_path):
    import json

    from app import sports

    module = {
        "sport": "squash",
        "label": "Squash",
        "roles": {"label": "Style", "values": ["attacking"]},
        "usesTier": False,
        "periods": {
            "squash.match.v1": {
                "periodType": "match",
                "label": "Matches",
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"games_won": {"type": "integer"}},
                },
                "derived": [
                    {
                        "key": "wins",
                        "label": "Wins",
                        "numerator": ["games_won"],
                        "denominator": ["games_won"],
                        "search": {"better": "higher", "minBasis": 1},
                    }
                ],
            }
        },
    }
    path = tmp_path / "squash.json"
    path.write_text(json.dumps(module), encoding="utf-8")
    with pytest.raises(sports.ModuleError, match="describe"):
        sports.load_module(path)


# ---------------------------------------------------------------------------
# Through the search endpoint
# ---------------------------------------------------------------------------


@pytest.fixture
def squad(db, world):
    """Twelve boys of 14 with known heights and sprint times, so the percentiles are known.

    Measured today, so they are the latest reading. The seeded dataset may add to the
    cohort, which is why assertions compare the extremes, not exact cut-offs.
    """
    from app.models.measurement import Measurement
    from app.models.player import Player
    from tests.conftest import TODAY, grant_analytics

    rows = []
    for i in range(12):
        player = Player(
            id=uuid.uuid4(),
            full_name=f"Concept Boy {i}",
            date_of_birth=TODAY - timedelta(days=int(14.2 * 365.25)),
            sex="male",
            nationality=["EG"],
            is_egypt_eligible=True,
            primary_sport="football",
            tier="youth",
            position="CM",
            is_minor=True,
            status="active",
        )
        db.add(player)
        db.flush()
        grant_analytics(db, player)
        for metric, value in (("height_cm", 120 + i * 6), ("sprint_10m_s", 1.5 + i * 0.1)):
            db.add(
                Measurement(
                    id=uuid.uuid4(),
                    player_id=player.id,
                    measured_at=TODAY,
                    metric=metric,
                    value=value,
                    unit="cm" if metric == "height_cm" else "s",
                    source="coach_logged",
                )
            )
        rows.append(player)
    db.flush()
    from app.services import cohort

    cohort.reset_cache()
    return rows


def _search(client, auth, query: str) -> dict:
    return client.post(
        "/search",
        json={"query": query, "limit": 200, "includeMinors": True},
        headers=auth("admin"),
    ).json()


def test_small_for_age_filters_on_the_height_percentile(client, auth, squad):
    body = _search(client, auth, "small for his age")
    found = {r["player"]["id"] for r in body["results"]}
    assert str(squad[0].id) in found  # 120 cm at 14
    assert str(squad[-1].id) not in found  # 186 cm at 14
    labels = [c["label"] for c in body["parsed"]["chips"]]
    assert any(label.startswith("height: bottom quarter") for label in labels)


def test_fast_means_a_low_sprint_time(client, auth, squad):
    body = _search(client, auth, "fast")
    found = {r["player"]["id"] for r in body["results"]}
    assert str(squad[0].id) in found  # 1.5 s
    assert str(squad[-1].id) not in found  # 2.6 s


def test_a_no_data_ask_changes_nothing(client, auth, squad):
    everyone = _search(client, auth, "")["total"]
    body = _search(client, auth, "left footed")
    assert body["total"] == everyone
    chips = body["parsed"]["chips"]
    assert [c["label"] for c in chips] == ["preferred foot: no data", "left: not used"]
    assert not any(c["understood"] for c in chips)


def test_a_player_account_cannot_filter_on_flags(client, auth, squad):
    """Players do not see the models' flags, so they cannot search by one either."""
    body = client.post(
        "/search", json={"query": "hidden gem"}, headers=auth("player_self")
    ).json()
    chips = body["parsed"]["chips"]
    assert chips and all(chip["understood"] is False for chip in chips)


class _NameAsPotential:
    """Stands in for the model's known failure: a two-word Arabic name read as "potential"."""

    def read(self, phrase: str, threshold: float = concepts.THRESHOLD):
        by_id = {c.id: c for c in concepts.all_concepts()}
        return by_id["no_data:potential"], 0.7


def test_a_phrase_the_model_read_is_searched_as_a_name_when_a_player_has_it():
    from app.services.search import parse_query

    filters, chips, names = parse_query(
        "منير حجازي", reader=_NameAsPotential(), is_a_name=lambda words: True
    )
    assert names == ["منير", "حجازي"]
    assert "concepts" not in filters
    assert [c["label"] for c in chips] == ["name: منير", "name: حجازي"]


def test_a_phrase_the_model_read_stays_a_concept_when_nobody_has_that_name():
    from app.services.search import parse_query

    _, chips, names = parse_query(
        "منير حجازي", reader=_NameAsPotential(), is_a_name=lambda words: False
    )
    assert names == []
    assert [c["label"] for c in chips] == ['potential rating: no data (read from "منير حجازي")']


def test_a_keyword_reading_is_never_checked_against_names():
    from app.services.search import parse_query

    def never(words):
        raise AssertionError("a keyword reading asked whether it was a name")

    filters, _, _ = parse_query("small for his age", is_a_name=never)
    assert filters["concepts"] == ["small_for_age"]


def test_a_two_word_name_finds_that_player_through_the_api(client, auth, db, world, monkeypatch):
    """The search that went wrong on the demo data: the model read "منير حجازي" as potential,
    the name was dropped, and every player came back."""
    from tests.test_results_import import _tt_player

    player = _tt_player(db, world["orgs"]["a"], "منير عصام فارس حجازي")
    monkeypatch.setattr(concepts, "get_reader", lambda: _NameAsPotential())
    body = _search(client, auth, "منير حجازي")
    # Every result is called that (a local database may hold a seeded player of the same name).
    assert str(player.id) in [r["player"]["id"] for r in body["results"]]
    assert all("حجازي" in r["player"]["fullName"] for r in body["results"])
    assert [c["label"] for c in body["parsed"]["chips"]] == ["name: منير", "name: حجازي"]


# ---------------------------------------------------------------------------
# Fast on video
# ---------------------------------------------------------------------------


@pytest.fixture
def filmed(db, squad):
    """The squad on one graded match video, Concept Boy 11 the fastest. Boy 10 was seen for only two
    minutes, at a speed that would otherwise lead."""
    from app.models.performance_entry import PerformanceEntry
    from app.models.video_analysis import VideoAnalysis
    from tests.conftest import TODAY

    named = {}
    for i, player in enumerate(squad):
        short = i == 10
        entry = PerformanceEntry(
            player_id=player.id, sport="football", period_type="video_player", period_start=TODAY,
            metrics={"minutes": 2.0 if short else 40.0, "distance_m": 4000.0, "metres_per_minute": 100.0,
                     "top_speed_ms": 12.0 if short else 5.0 + i * 0.2, "sprints": 0},
            schema_ref="football.video_player.v1", source="test", is_validated=True)
        db.add(entry)
        db.flush()
        named[str(i)] = str(entry.id)
    clip = VideoAnalysis(
        sport="football", title="Speed clip", start_seconds=0.0, duration_seconds=2400.0,
        player_schema_ref="football.video_player.v1", team_schema_ref="football.video_team.v1",
        report={"players": [], "teams": [], "named": named, "accuracy": {"top_speed_error_median_ms": 0.12}},
        source="test", external_id=str(uuid.uuid4()))
    db.add(clip)
    db.flush()
    return clip


@pytest.mark.parametrize("query", ["fast on video", "boys, top speed on video", "سريع في الفيديو"])
def test_fast_on_video_goes_by_the_speed_measured_on_video(client, auth, squad, filmed, query):
    body = _search(client, auth, query)
    found = {r["player"]["id"]: r for r in body["results"]}
    # Boy 11 has the slowest sprint test and the highest speed on video.
    assert "top speed 7.2 m/s on video; half of such readings are within 0.12 m/s" in found[str(squad[11].id)]["highlights"]
    assert str(squad[0].id) not in found
    assert str(squad[10].id) not in found, "two minutes of video is too little to go by"
    assert all(c["understood"] for c in body["parsed"]["chips"])


def _seen(db, clip, player, day, *tracks):
    """Name the player on more tracks of the clip, each (minutes, top speed)."""
    from app.models.performance_entry import PerformanceEntry

    for minutes, speed in tracks:
        entry = PerformanceEntry(
            player_id=player.id, sport="football", period_type="video_player", period_start=day,
            metrics={"minutes": minutes, "distance_m": 1000.0, "metres_per_minute": 100.0, "top_speed_ms": speed,
                     "sprints": 0}, schema_ref="football.video_player.v1", source="test", is_validated=True)
        db.add(entry)
        db.flush()
        named = clip.report["named"]
        clip.report = clip.report | {"named": named | {str(len(named) + 100): str(entry.id)}}
    db.flush()


def test_a_player_the_tracker_lost_has_the_minutes_of_every_track_added_up(db, squad, filmed):
    """Filmed for an hour in four pieces of fifteen minutes, he was seen for an hour."""
    from app.services.video import top_speeds
    from tests.conftest import TODAY

    boy = squad[10]
    assert boy.id not in top_speeds(db, [boy.id]), "two minutes so far"
    _seen(db, filmed, boy, TODAY, (15.0, 6.0), (15.0, 6.4), (15.0, 5.0), (15.0, 5.5))
    found = top_speeds(db, [boy.id])[boy.id]
    assert found.matches == 1 and found.value == 12.0, "one match, at its own top speed"


def test_being_filmed_more_often_does_not_make_a_player_faster(db, squad, filmed):
    """The middle of his matches, not the best of them."""
    from datetime import timedelta

    from app.services.video import top_speeds
    from tests.conftest import TODAY

    boy = squad[0]  # 5.0 m/s on the first video
    for week, speed in enumerate((5.2, 9.0), start=1):
        _seen(db, filmed, boy, TODAY - timedelta(days=7 * week), (40.0, speed))
    _seen(db, filmed, boy, TODAY - timedelta(days=28), (5.0, 11.0))  # too short a match to count
    found = top_speeds(db, [boy.id])[boy.id]
    assert (found.value, found.matches, found.day) == (5.2, 3, TODAY)
    assert found.words() == ("top speed 5.2 m/s on video, the middle of 3 matches; "
                             "half of such readings are within 0.12 m/s")


def test_fast_alone_stays_the_sprint_test(client, auth, squad, filmed):
    body = _search(client, auth, "fast")
    found = {r["player"]["id"]: r for r in body["results"]}
    assert str(squad[0].id) in found and str(squad[11].id) not in found
    assert not any("on video" in h for r in body["results"] for h in r["highlights"])


def test_a_clip_that_was_not_graded_says_so(client, auth, db, squad, filmed):
    filmed.report = {k: v for k, v in filmed.report.items() if k != "accuracy"}
    db.flush()
    body = _search(client, auth, "fast on video")
    mine = next(r for r in body["results"] if r["player"]["id"] == str(squad[11].id))
    assert mine["highlights"][-1].endswith("accuracy not measured")


def test_video_speed_leaves_out_a_player_without_analytics_consent(client, auth, db, squad, filmed):
    from app.models.consent import Consent

    db.query(Consent).filter_by(player_id=squad[11].id, purpose="analytics").delete()
    db.flush()
    found = {r["player"]["id"] for r in _search(client, auth, "fast on video")["results"]}
    assert str(squad[11].id) not in found and str(squad[9].id) in found


def test_video_speed_needs_enough_players_to_compare_with(client, auth, db, squad, filmed):
    filmed.report = filmed.report | {"named": dict(list(filmed.report["named"].items())[:7])}
    db.flush()
    assert not {str(p.id) for p in squad} & {r["player"]["id"] for r in _search(client, auth, "fast on video")["results"]}
