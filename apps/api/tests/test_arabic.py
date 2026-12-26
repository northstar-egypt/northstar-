"""app/services/arabic.py: the words and fixed patterns Arabic answers are built from.

No database: these are pure functions. The rule they all keep is that a number in an Arabic
answer is the number in the English one, and a sentence with no known pattern stays English.
"""

from __future__ import annotations

import pytest

from app.services import arabic


@pytest.mark.parametrize(
    ("question", "code"),
    [
        ("عايز ظهير شمال سريع في أسيوط", "EG-AST"),
        ("أحسن مهاجم بأسوان", "EG-ASN"),
        ("best left back in Cairo", "EG-C"),
        ("top scorers in alexandria", "EG-ALX"),
        ("مين أحسن لاعب في الإسكندرية", "EG-ALX"),
    ],
)
def test_the_one_governorate_a_question_names(question, code):
    assert arabic.region_in(question) == code


@pytest.mark.parametrize(
    "question",
    [
        "مين أقصر لاعب",  # "shortest", not Luxor
        "players like Alex Hassan",  # a first name, not Alexandria
        "محمد الشرقاوي",  # a family name that contains a governorate
        "أحسن مهاجم في أسيوط وأسوان",  # two: narrowed to neither
    ],
)
def test_no_governorate_when_none_or_several_are_named(question):
    assert arabic.region_in(question) is None


def test_a_population_is_rewritten_with_the_same_numbers_and_unknown_text_is_left():
    assert arabic.population("forwards, boys aged 15: 30 with enough on record") == (
        "المهاجمين الأولاد بعمر 15 سنة: 30 لاعب لهم بيانات كافية"
    )
    assert arabic.population("men and boys aged 13 to 16: 7 with enough on record") == (
        "الذكور بأعمار من 13 إلى 16 سنة: 7 لاعبين لهم بيانات كافية"
    )
    assert arabic.population("something new") == "something new"


def test_a_detectors_reason_keeps_its_numbers_and_an_unknown_reason_stays_english():
    text = ("accounted for 8.1% of the team's chances (npxG + xA) per 90 minutes played the season "
            "before and 14.2% this season, a rise of 6.1%")
    out = arabic.reason(text)
    assert "8.1%" in out and "14.2%" in out and "6.1%" in out and "الموسم السابق" in out
    assert arabic.reason("a reason written another way") == "a reason written another way"
    # The flag names the season around the same sentence, and a share can be kept while others fall.
    flag = arabic.reason(f"Stepped up in 2025/26: {text}.")
    assert "2025/26" in flag and out in flag
    kept = arabic.reason("accounted for 12.0% of the team's chances (npxG + xA) per 90 minutes played the season "
                         "before and 11.8% this season, while teammates' shares typically fell")
    assert "12.0%" in kept and "11.8%" in kept and "زملائه" in kept


def test_counts_take_the_noun_arabic_gives_them():
    assert [arabic.players(n) for n in (1, 2, 3, 10, 11, 103)] == [
        "لاعب واحد", "لاعبان", "3 لاعبين", "10 لاعبين", "11 لاعب", "103 لاعبين",
    ]


def test_a_latin_name_does_not_make_an_arabic_question_english():
    assert arabic.is_arabic("مستوى Erling Braut Haaland", ["Erling Braut Haaland"])
    assert not arabic.is_arabic("how is محمد صلاح doing", ["محمد صلاح"])
    assert arabic.age_label("14y 9m") == "14 سنة و9 شهور" and arabic.age_label("32") == "32"


def test_not_used_names_what_was_asked_and_not_used():
    said = arabic.not_used("strong striker", intent="leaders", region=None, arabic=False)
    assert said == [], "'strong' is how people say 'best', not a question about strength"
    said = arabic.not_used("tall left back in Cairo", intent="player", region="EG-C", arabic=False)
    assert len(said) == 3 and "governorate" in said[-1]


def test_an_overlooked_reason_keeps_its_numbers_in_arabic():
    """The pattern has to match the sentence ml/detectors/overlooked.py really writes."""
    from app.services import arabic

    for who in ("defenders aged 14", "midfielders of all ages", "forwards aged 9"):
        text = (f"Stands out on the pitch: among 31 academy {who}, number 1 for key passes and "
                "number 4 for goals per 90 minutes.")
        said = arabic.reason(text)
        assert said != text and all(n in said for n in ("31", " 1 ", "4", "90"))
