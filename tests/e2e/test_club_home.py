"""The club home page. It needs the real league loaded (data/pipelines/egypt), and skips without it."""

from __future__ import annotations

import pytest


@pytest.fixture
def club_page(page, sign_in):
    def _open(role: str, home: str):
        sign_in(role, home, then="/club")
        if page.get_by_text("Club pages open here").count():
            pytest.skip("the real league is not loaded")
        page.get_by_role("heading", name="Who to go and watch").wait_for()
        return page

    return _open


def test_a_scout_goes_from_a_clubs_weak_spot_to_a_player(club_page):
    page = club_page("Scout", "/scout")
    choice = page.get_by_label("Choose a club")
    # Any club the page finds short of goals; the table changes with every fetch.
    for value in [o.get_attribute("value") for o in choice.locator("option").all()][::-1]:
        choice.select_option(value)
        page.wait_for_url(f"**/club?id={value}")
        page.wait_for_timeout(700)
        if page.get_by_role("heading", name="Not enough goals").count():
            break
    else:
        pytest.skip("no club is short of goals")
    page.get_by_role("button", name="Forwards").click()
    page.get_by_role("heading", name="The league's top scorers").wait_for()
    page.locator("ul.sheet a").first.click()
    page.wait_for_url("**/players/*")


def test_a_coach_sees_one_club_and_no_other_clubs_players(club_page):
    page = club_page("Coach", "/dashboard")
    assert page.get_by_label("Choose a club").count() == 0
    assert page.get_by_role("button", name="Start scouting").count() == 0
    assert page.locator("ul.sheet a").count() == 0


def test_the_club_page_leads_to_the_next_opponent(club_page):
    page = club_page("Coach", "/dashboard")
    page.get_by_role("link", name="Who we play next").click()
    page.wait_for_url("**/club/next?id=*")
    waiting = page.get_by_text("The next match appears here")
    page.get_by_role("heading", name="Side by side").or_(waiting).first.wait_for()
    if waiting.count():
        pytest.skip("no fixture is loaded")
    for heading in ("Where to go at them", "What to watch for", "The last matches"):
        page.get_by_role("heading", name=heading).wait_for()
    # A coach reads the opponent's list, and opens nobody on it.
    assert page.locator('section[aria-labelledby="squad"] a').count() == 0
