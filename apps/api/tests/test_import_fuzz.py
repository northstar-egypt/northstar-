"""Malformed files against the two bulk imports (task 3.6, "Import fuzzing").

POST /players/import and POST /results/import take a whole spreadsheet from a person, so they
see whatever Excel, a phone or a broken export produces: other encodings, huge cells, broken
quotes, Arabic text with marks in it. Every file here must be answered cleanly:

- never a 500: either a 200 with every row's verdict, or a 422 that says why;
- nothing half written: what the database gained is exactly what the answer says was saved,
  and each player saved has its consent record. A file refused as a whole saves nothing.

What the fuzzing found, and how each was settled, is in docs/threat-model.md ("Import
fuzzing"). The tests marked "found here" failed before their fix.

As in tests/test_import.py, every file is built in the test from made-up names. No CSV file is
read or written.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from tests.test_results_import import _tt_player

TODAY = date.today()
HEADER = ("full_name,date_of_birth,gender,sport,position,nationality,consent_signed,"
          "guardian_name,measured_on,height_cm,weight_kg")


def _dob(age: float = 14) -> str:
    return (TODAY - timedelta(days=round(age * 365.25))).isoformat()


def _row(name="Karim Test Nabil", dob=None, guardian="Test Guardian", height="158", position="CM"):
    return (f"{name},{dob or _dob()},male,football,{position},EG,yes,{guardian},"
            f"{TODAY.isoformat()},{height},47")


def _csv(*rows: str, header: str = HEADER) -> str:
    return "\n".join([header, *rows]) + "\n"


def _send(client, auth, path: str, text: str, who: str):
    """The body as a browser sends it: JSON with everything outside ASCII escaped, so a lone
    surrogate travels as the escape \\udcff (the test client would refuse to encode it)."""
    body = json.dumps({"csv": text}).encode()
    return client.post(path, content=body, headers={**auth(who), "Content-Type": "application/json"})


def _send_bytes(client, auth, path: str, body: bytes, who: str):
    return client.post(path, content=body, headers={**auth(who), "Content-Type": "application/json"})


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------

# A whole file refused: nothing saved, and the import answers 422.
REFUSED_FILES = {
    "empty": "",
    "only a byte order mark": "\ufeff",
    "only spaces and newlines": "  \n\n \n",
    "column names but no players": _csv(),
    "an unknown column": _csv(_row(), header=HEADER + ",shoe_size"),
    "a column twice": _csv(_row() + ",x", header=HEADER + ",full_name"),
    "a required column missing": _csv("Karim Test,2012-01-01", header="full_name,date_of_birth"),
    "a broken quote in the header": '"full_name,date_of_birth\n' + _row(),
    "old Mac line ends (CR only)": _csv(_row(), _row(name="Omar Test Fathy")).replace("\n", "\r"),
    "mixed line ends": HEADER + "\r\n" + _row() + "\r" + _row(name="Omar Test Fathy") + "\n",
    "a cell over the CSV field limit": _csv(_row(), _row(name="A" * 200_000)),
    "501 players": _csv(*[_row(name=f"Karim Test {i:03d}") for i in range(501)]),
    # Found here: an Arabic Excel "CSV" is Windows-1256. Read as UTF-8 in the browser, every
    # Arabic letter becomes U+FFFD and the players were saved with names made of nothing else.
    "Windows-1256 read as UTF-8": _csv(_row(), _row(name=b"\xe3\xcd\xe3\xcf Test".decode("utf-8", "replace"))),
    "replacement characters only": _csv(_row(name="\ufffd\ufffd \ufffd")),
}


@pytest.mark.parametrize("case", list(REFUSED_FILES))
def test_a_broken_player_file_is_refused_whole(client, auth, world, db, case):
    from app.models.player import Player

    text = REFUSED_FILES[case]
    before = db.query(Player).count()
    preview = _send(client, auth, "/players/import/preview", text, "coach_a")
    assert preview.status_code == 200, preview.text
    assert preview.json()["fileProblems"], "the preview names the file's problem"
    assert preview.json()["rows"] == []
    imported = _send(client, auth, "/players/import", text, "coach_a")
    assert imported.status_code == 422, imported.text
    assert imported.json()["detail"]["message"] == "Nothing was saved."
    assert db.query(Player).count() == before


def test_a_file_saved_in_another_encoding_says_how_to_fix_it(client, auth, world):
    text = REFUSED_FILES["Windows-1256 read as UTF-8"]
    problem = _send(client, auth, "/players/import/preview", text, "coach_a").json()["fileProblems"][0]
    assert "Line 3" in problem and "UTF-8" in problem and "CSV UTF-8" in problem


# Refused at the door by app/request_guards.py, before any route: 422 and nothing saved.
GUARDED = {
    "a NUL in a name": _csv(_row(name="Karim\x00Test")),
    "UTF-16 read as text (a NUL after every letter)": "\x00".join(_csv(_row())),
    # Found here: half of a character (a lone surrogate) answered 500.
    "a lone low surrogate in a name": _csv(_row(name="Karim \udcff Test")),
    "a lone high surrogate in a name": _csv(_row(name="Karim \ud83c Test")),
}


@pytest.mark.parametrize("case", list(GUARDED))
@pytest.mark.parametrize("path", ["/players/import/preview", "/players/import"])
def test_text_no_database_can_hold_is_refused_not_a_500(client, auth, world, db, case, path):
    from app.models.player import Player

    before = db.query(Player).count()
    response = _send(client, auth, path, GUARDED[case], "coach_a")
    assert response.status_code == 422, response.text
    assert "Nothing was saved" in response.json()["detail"]
    assert db.query(Player).count() == before


def test_a_surrogate_as_raw_bytes_is_refused_not_a_500(client, auth, world, db):
    """Found here. Python's JSON reader turns these bytes into a lone surrogate."""
    row = _row(name="Karim HALF Test").encode().replace(b"HALF", b"\xed\xb3\xbf")
    body = b'{"csv": "' + HEADER.encode() + b"\\n" + row + b'\\n"}'
    for path in ("/players/import/preview", "/players/import"):
        response = _send_bytes(client, auth, path, body, "coach_a")
        assert response.status_code == 422, response.text


def test_a_file_over_the_size_limit_is_refused(client, auth, world):
    text = _csv(_row()) + "x" * 1_000_001
    response = _send(client, auth, "/players/import", text, "coach_a")
    assert response.status_code == 422, response.text


# One row refused, the file still read: the row comes back rejected with a reason, and the
# other rows are judged on their own.
REJECTED_ROWS = {
    # Found here: pydantic 2.9 raised a plain ValueError on year 0, and the API answered 500.
    "a date of birth in year 0": _row(dob="0000-01-01"),
    "the 30th of February": _row(dob="2012-02-30"),
    "a date of birth in Arabic-Indic digits": _row(dob="٢٠١٢-٠١-٠١"),
    "a date far in the future": _row(dob="9999-12-31"),
    "height nan": _row(height="nan"),
    "height inf": _row(height="inf"),
    "height 1e308": _row(height="1e308"),
    "height -0": _row(height="-0"),
    "a name of 206 characters": _row(name="Karim " + "x" * 200),
    "a guardian name of 5000 characters": _row(guardian="G" * 5000),
    "a cell like a formula": _row(name="=HYPERLINK(1)"),
    "more cells than columns": _row() + ",,,,,",
    "5000 extra cells": _row() + "," * 5000,
    "a quote opened and never closed": '"Karim Test,' + _dob() + ",male,football",
    # Found here: a name made only of invisible characters was saved, and looked empty.
    "a name of zero-width characters only": _row(name="\u200b\u200b\u200d"),
    "a name of one letter and marks": _row(name="\u200fK\u200f"),
    # Found here: for a minor, an invisible guardian name counted as a named guardian, so a
    # child was added without the consent rule being met.
    "a minor whose guardian is a zero-width space": _row(guardian="\u200b"),
    "a minor whose guardian is right-to-left marks": _row(guardian="\u200f\u200f"),
    # Found in review: blank characters outside the space and format categories.
    "a minor whose guardian is a Hangul filler": _row(guardian="\u3164"),
    "a minor whose guardian is a Braille blank": _row(guardian="\u2800"),
    "a minor whose guardian is a variation selector": _row(guardian="\ufe0f"),
    "a name of Hangul fillers only": _row(name="\u115f\u1160\uffa0"),
    "a name of Braille blanks only": _row(name="\u2800\u2800\u2800"),
    "a name of marks with no letter": _row(name="\u034f\u0301\u0301"),
}


@pytest.mark.parametrize("case", list(REJECTED_ROWS))
def test_a_bad_row_is_rejected_and_the_rest_still_saves(client, auth, world, db, case):
    from app.models.consent import Consent
    from app.models.player import Player

    text = _csv(_row(name="Ziad Test Good"), REJECTED_ROWS[case])
    preview = _send(client, auth, "/players/import/preview", text, "coach_a")
    assert preview.status_code == 200, preview.text
    rows = preview.json()["rows"]
    assert rows[0]["status"] == "ready"
    assert rows[-1]["status"] == "rejected" and rows[-1]["problems"], rows[-1]

    players_before, consents_before = db.query(Player).count(), db.query(Consent).count()
    imported = _send(client, auth, "/players/import", text, "coach_a")
    assert imported.status_code == 200, imported.text
    assert imported.json()["counts"]["created"] == 1
    assert db.query(Player).count() == players_before + 1
    assert db.query(Consent).count() > consents_before, "the saved player has its consent"


# Odd but valid: saved, with the name exactly as written (spaces tidied).
SAVED_AS_WRITTEN = {
    "an Arabic name": "محمد أحمد عبد الرحمن",
    "Arabic with right-to-left marks": "\u200fمحمد\u200e \u202bأحمد\u202c",
    "Arabic with tatweel and diacritics": "مُحَمَّــــد أَحْمَد",
    "an emoji": "Karim \U0001f3c6 Test",
    "combining marks": "Kárím Tëst",
    "mojibake that is still valid text": "Ã˜Â£Ã˜Â­Ã™â€¦Ã˜Â¯ Test",
}


@pytest.mark.parametrize("case", list(SAVED_AS_WRITTEN))
def test_unusual_but_valid_names_are_saved_as_written(client, auth, world, db, case):
    from app.models.player import Player

    name = SAVED_AS_WRITTEN[case]
    imported = _send(client, auth, "/players/import", _csv(_row(name=name)), "coach_a")
    assert imported.status_code == 200, imported.text
    created = [r for r in imported.json()["rows"] if r["status"] == "created"]
    assert len(created) == 1, imported.json()
    saved = db.get(Player, created[0]["playerId"])
    assert saved.full_name == " ".join(name.split())


@pytest.mark.parametrize("variant", ["byte order mark", "semicolons", "CRLF line ends", "Arabic-Indic height"])
def test_files_from_excel_in_other_settings_are_read(client, auth, world, db, variant):
    from app.models.player import Player

    text = {
        "byte order mark": "\ufeff" + _csv(_row()),
        "semicolons": _csv(_row().replace(",", ";"), header=HEADER.replace(",", ";")),
        "CRLF line ends": _csv(_row()).replace("\n", "\r\n"),
        "Arabic-Indic height": _csv(_row(height="١٥٨")),
    }[variant]
    before = db.query(Player).count()
    imported = _send(client, auth, "/players/import", text, "coach_a")
    assert imported.status_code == 200, imported.text
    assert imported.json()["counts"]["created"] == 1
    assert db.query(Player).count() == before + 1


def test_a_quoted_newline_inside_a_name_is_one_cell(client, auth, world):
    """A quoted cell may hold a line break. It is read as one name with the break tidied away,
    and it needs confirming because it matches the next row's name and date of birth."""
    text = _csv('"Karim\nTest Nabil"' + _row()[len("Karim Test Nabil"):], _row())
    rows = _send(client, auth, "/players/import/preview", text, "coach_a").json()["rows"]
    assert [r["name"] for r in rows] == ["Karim\nTest Nabil", "Karim Test Nabil"]
    assert rows[1]["status"] == "confirm"


# ---------------------------------------------------------------------------
# Table tennis results
# ---------------------------------------------------------------------------

R_HEADER = "date,event,player_a,player_b,games"


def _match(day=None, event="WTT Youth Contender Test", a="أحمد السيد", b="Karim Zorgani Test",
           games="11-7, 9-11, 11-5, 11-8"):
    return f'{day or (TODAY - timedelta(days=3)).isoformat()},{event},{a},{b},"{games}"'


def _results(*rows: str, header: str = R_HEADER) -> str:
    return "\n".join([header, *rows]) + "\n"


@pytest.fixture
def pair(db, world):
    return (
        _tt_player(db, world["orgs"]["a"], "أحمد السيد"),
        _tt_player(db, world["orgs"]["b"], "Karim Zorgani Test"),
    )


def _entries(db) -> int:
    from app.models.performance_entry import PerformanceEntry

    return db.query(PerformanceEntry).count()


R_REFUSED_FILES = {
    "empty": "",
    "column names but no matches": _results(),
    "an unknown column": _results(_match(), header=R_HEADER + ",umpire"),
    "old Mac line ends (CR only)": _results(_match()).replace("\n", "\r"),
    "501 matches": _results(*[_match(day=(TODAY - timedelta(days=3 + i)).isoformat()) for i in range(501)]),
    "a cell over the CSV field limit": _results(_match(event="E" * 200_000)),
    "Windows-1256 read as UTF-8": _results(_match(a=b"\xc3\xcd\xe3\xcf".decode("utf-8", "replace"))),
}


@pytest.mark.parametrize("case", list(R_REFUSED_FILES))
def test_a_broken_results_file_is_refused_whole(client, auth, world, db, pair, case):
    text = R_REFUSED_FILES[case]
    before = _entries(db)
    preview = _send(client, auth, "/results/import/preview", text, "federation")
    assert preview.status_code == 200, preview.text
    assert preview.json()["fileProblems"]
    imported = _send(client, auth, "/results/import", text, "federation")
    assert imported.status_code == 422, imported.text
    assert _entries(db) == before


@pytest.mark.parametrize("path", ["/results/import/preview", "/results/import"])
def test_half_a_character_in_a_results_file_is_refused_not_a_500(client, auth, world, db, pair, path):
    """Found here: a lone surrogate in an event name answered 500."""
    before = _entries(db)
    response = _send(client, auth, path, _results(_match(event="Cup \udcff")), "federation")
    assert response.status_code == 422, response.text
    assert _entries(db) == before


R_REJECTED_ROWS = {
    "a date in year 0": _match(day="0000-01-01"),
    "the 30th of February": _match(day="2026-02-30"),
    "a date in Arabic-Indic digits": _match(day="٢٠٢٦-٠١-٠١"),
    "an event name of 100000 characters": _match(event="E" * 100_000),
    "20000 games": _match(games="11-7, " * 20000 + "11-5"),
    "a score with 50000 digits a side": _match(games="1" * 50000 + "-" + "1" * 50000),
    "a score of 20 digits": _match(games="99999999999999999999-1"),
    "games split by an Arabic comma": _match(games="11-7، 11-5، 11-8"),
    "the same player on both sides": _match(b="أحمد السيد"),
    "an event like a formula": _match(event="=1+1"),
    "more cells than columns": _match() + ",,,,",
}


@pytest.mark.parametrize("case", list(R_REJECTED_ROWS))
def test_a_bad_match_is_rejected_and_the_rest_still_saves(client, auth, world, db, pair, case):
    good = _match(day=(TODAY - timedelta(days=40)).isoformat())
    text = _results(good, R_REJECTED_ROWS[case])
    preview = _send(client, auth, "/results/import/preview", text, "federation")
    assert preview.status_code == 200, preview.text
    rows = preview.json()["rows"]
    assert rows[0]["status"] == "ready" and rows[-1]["status"] == "rejected", rows

    before = _entries(db)
    imported = _send(client, auth, "/results/import", text, "federation")
    assert imported.status_code == 200, imported.text
    assert imported.json()["counts"]["imported"] == 1
    assert _entries(db) == before + 2, "one match record for each of the two registered players"


@pytest.mark.parametrize("variant", ["Arabic-Indic digits in the scores", "right-to-left marks in a name",
                                     "tatweel in a name", "zero-width spaces in a name"])
def test_arabic_text_in_a_results_file_still_finds_the_player(client, auth, world, db, pair, variant):
    row = {
        "Arabic-Indic digits in the scores": _match(games="١١-٧, ١١-٥, ١١-٨"),
        "right-to-left marks in a name": _match(a="\u200fأحمد السيد\u200f"),
        "tatweel in a name": _match(a="أحـــمد السيد"),
        "zero-width spaces in a name": _match(a="\u200bأحمد\u200b السيد"),
    }[variant]
    before = _entries(db)
    imported = _send(client, auth, "/results/import", _results(row), "federation")
    assert imported.status_code == 200, imported.text
    assert imported.json()["counts"]["imported"] == 1
    assert _entries(db) == before + 2


# ---------------------------------------------------------------------------
# The same fixes, outside the imports
# ---------------------------------------------------------------------------


def _new_player(**changes) -> dict:
    body = {
        "fullName": "Karim Test Minor", "dateOfBirth": _dob(13), "sex": "male", "nationality": ["EG"],
        "primarySport": "football", "consent": {"signed": True, "guardianName": "Test Guardian"},
    }
    body.update(changes)
    return body


def test_a_date_of_birth_in_year_0_is_refused_not_a_500(client, auth, world):
    """Found here: pydantic 2.9 raised a plain ValueError, and POST /players answered 500."""
    response = client.post("/players", json=_new_player(dateOfBirth="0000-01-01"), headers=auth("coach_a"))
    assert response.status_code == 422, response.text


BLANKS = ["\u200b", "\u200f\u200f", " \u200d ", "\u3164", "\u115f", "\u1160", "\uffa0", "\u2800",
          "\ufe0f", "\u034f", "\u0301\u0301"]


@pytest.mark.parametrize("guardian", BLANKS)
def test_a_minor_with_an_invisible_guardian_name_is_refused(client, auth, world, db, guardian):
    from app.models.player import Player

    before = db.query(Player).count()
    body = json.dumps(_new_player(consent={"signed": True, "guardianName": guardian})).encode()
    response = client.post("/players", content=body, headers={**auth("coach_a"), "Content-Type": "application/json"})
    assert response.status_code == 422, response.text
    assert "named guardian" in response.text
    assert db.query(Player).count() == before


@pytest.mark.parametrize("blank", BLANKS)
def test_a_new_player_named_with_blank_characters_is_refused(client, auth, world, blank):
    body = json.dumps(_new_player(fullName=blank + blank)).encode()
    response = client.post("/players", content=body, headers={**auth("coach_a"), "Content-Type": "application/json"})
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("blank", BLANKS)
def test_an_invisible_known_as_is_saved_as_none(client, auth, world, db, blank):
    """Found in review. Screens show `known_as or full_name`, so an invisible one showed the
    player with a blank name."""
    from app.models.player import Player

    body = json.dumps(_new_player(knownAs=blank)).encode()
    response = client.post("/players", content=body, headers={**auth("coach_a"), "Content-Type": "application/json"})
    assert response.status_code == 201, response.text
    assert response.json()["player"]["knownAs"] is None
    assert db.get(Player, response.json()["player"]["id"]).known_as is None


def test_a_known_as_with_letters_is_kept(client, auth, world):
    body = json.dumps(_new_player(knownAs="\u200fأبو تريكة\u200f")).encode()
    response = client.post("/players", content=body, headers={**auth("coach_a"), "Content-Type": "application/json"})
    assert response.status_code == 201, response.text
    assert response.json()["player"]["knownAs"] == "\u200fأبو تريكة\u200f"


def test_an_arabic_guardian_name_with_marks_is_still_a_name(client, auth, world):
    body = json.dumps(_new_player(consent={"signed": True, "guardianName": "\u200fهدى\u200f"})).encode()
    response = client.post("/players", content=body, headers={**auth("coach_a"), "Content-Type": "application/json"})
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("blank", ["\u200b", "\u3164", "\u2800"])
@pytest.mark.parametrize("field", ["fullName", "clubName"])
def test_a_submission_with_an_invisible_name_is_refused(client, auth, world, field, blank):
    """Found here: a diaspora submission named with zero-width spaces only was saved."""
    from tests.test_submissions import _payload

    body = json.dumps(_payload(**{field: blank * 3})).encode()
    response = client.post("/submissions", content=body, headers={**auth("scout"), "Content-Type": "application/json"})
    assert response.status_code == 422, response.text
    assert "empty" in response.text
