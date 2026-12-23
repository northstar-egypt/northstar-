"""The newer screens, driven as each role sees them (team plan 3.1, step 3).

The match video screen, match insights, the "find the next <pro>" card on a professional's
profile, the scouting map, and Ask in Arabic. For each one:

- it loads with nothing logged as an error in the console and nothing thrown,
- it shows the data the API holds, or says in words what is missing,
- a role that may not see it is kept off it, on screen and, where the API refuses too, there.

Every expected value is read from the API (or, for the public stories, from the sample file the
page itself loads), never typed in here, so a moved number fails the test instead of being
copied into it. A fresh clone has no match video loaded, so on a fresh clone the video test
checks the "nothing analysed yet" message; once a clip is loaded it checks the clip.

The API helpers come from test_demo_flow.py, so both files sign in and call the API the same
way.
"""

from __future__ import annotations

import urllib.error

import pytest

from conftest import WEB_URL, text_of
from test_demo_flow import api, file_tab, open_profile


@pytest.fixture(scope="session")
def identities():
    """The demo accounts by role, as test_demo_flow.py reads them."""
    return {row["role"]: row for row in api("/dev/identities")}


def status_of(path: str, identity: str, body: dict | None = None) -> int:
    """The HTTP status the API gives `identity` for `path`: a GET, or a POST of `body`."""
    try:
        api(path, identity, body=body)
    except urllib.error.HTTPError as exc:
        return exc.code
    return 200


def percent(x: float) -> str:
    """As the screen rounds it (JavaScript's Math.round, not Python's round-half-even)."""
    return f"{int(x * 100 + 0.5)}%"


def assert_loaded_cleanly(page) -> None:
    assert not page.console_errors, f"the console logged errors: {page.console_errors}"


# ---------------------------------------------------------------------------
# Match video
# ---------------------------------------------------------------------------


def test_the_match_video_screen_shows_the_clips_or_says_none_is_loaded(sign_in, page, identities):
    """Every analysed clip is offered, the first one's players are all in the table, and its
    accuracy is the stored one or the clip says it was not graded. With no clip loaded (a fresh
    clone), the screen says so and where the loader is described."""
    scout = identities["scout"]["email"]
    clips = api("/video", scout)

    sign_in("Scout", "/scout", then="/video")
    page.get_by_role("heading", name="Match video").wait_for(timeout=30000)

    if not clips:
        page.get_by_text("No match video has been analysed yet").wait_for(timeout=30000)
        assert "data/pipelines/video/readme.md" in text_of(page)
    else:
        first = api(f"/video/{clips[0]['id']}", scout)
        page.get_by_text("Physical numbers").wait_for(timeout=30000)
        assert page.locator("main select option").all_inner_texts() == [c["title"] for c in clips]
        assert page.locator("main table tbody tr").count() == len(first["players"])
        body = text_of(page)
        if first.get("accuracy") is None:
            assert "accuracy not measured" in body
        else:
            assert percent(first["accuracy"]["idf1"]) in body
            assert percent(first["accuracy"]["recall"]) in body
    assert_loaded_cleanly(page)


# ---------------------------------------------------------------------------
# Match insights
# ---------------------------------------------------------------------------


def test_match_insights_shows_the_clubs_cards_from_the_api(sign_in, page, identities):
    """The first club offered, its season and match count, and every card headline the API
    gives it, or "nothing stands out" when it gives none. With no matches on record the screen
    says there is nothing to compare."""
    scout = identities["scout"]["email"]
    options = api("/insights", scout)

    sign_in("Scout", "/scout", then="/insights")
    page.get_by_role("heading", name="Match insights").wait_for(timeout=30000)

    if not options["competitions"]:
        page.get_by_text("No matches on record yet").wait_for(timeout=30000)
    else:
        club = options["competitions"][0]["clubs"][0]
        data = api(f"/insights/club/{club['id']}", scout, timeout=60)
        page.get_by_text(f"{data['matchesPlayed']} matches").first.wait_for(timeout=60000)
        body = text_of(page)
        title = f"{data['club']['name']}, {data['competition']} {data['season']}: {data['matchesPlayed']} matches"
        assert title.lower() in body
        if data["cards"]:
            for card in data["cards"]:
                assert card["headline"].lower() in body, card["key"]
        else:
            assert "nothing stands out" in body
    assert_loaded_cleanly(page)


# ---------------------------------------------------------------------------
# Find the next <pro>
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def professional(identities):
    """A professional the scout may open, with his academy matches as the API gives them.

    Prefers one with at least one match, so the list is drawn; if none of the first ten has
    any, the first one is used and the test checks the note that says why the list is empty.
    """
    scout = identities["scout"]["email"]
    found = api("/search", scout, body={"query": "", "sport": "football", "tier": "pro", "limit": 50})["results"]
    found = [r for r in found if not r["withheld"]]
    assert found, "the seeded league should have professionals a scout may open"
    first = None
    for r in found[:10]:
        matches = api(f"/players/{r['player']['id']}/academy-matches", scout, timeout=120)
        first = first or (r["player"]["id"], matches)
        if matches["items"]:
            return r["player"]["id"], matches
    return first


def test_a_scout_sees_the_next_pro_card_on_a_professional_profile(sign_in, page, professional):
    """The card names the professional, lists the academy players the API matched with their
    style match, and keeps the note that says this is style, not level."""
    player_id, matches = professional
    sign_in("Scout", "/scout")
    open_profile(page, player_id)
    file_tab(page, "Similar players")
    page.get_by_text(f"Find the next {matches['pro']}").wait_for(timeout=120000)
    if matches["items"]:
        page.get_by_text("style match").first.wait_for(timeout=60000)
    body = text_of(page)
    for item in matches["items"]:
        assert item["fullName"].lower() in body
        assert f"{item['percent']}% style match" in body
    assert matches["note"].lower() in body
    assert_loaded_cleanly(page)


@pytest.mark.parametrize("role, home", [("Coach", "/dashboard"), ("Player", "/me")])
def test_a_role_that_may_not_open_a_professional_gets_no_next_pro_list(sign_in, page, identities, professional, role, home):
    """A coach (the professional is not in their academy) and a player (not their own record)
    get "no such player" from the API, for the profile and for the list, and the screen shows
    neither."""
    player_id, matches = professional
    email = identities[role.lower()]["email"]
    assert status_of(f"/players/{player_id}/academy-matches", email) == 404
    assert status_of(f"/players/{player_id}/profile", email) == 404

    sign_in(role, home)
    page.goto(f"{WEB_URL}/players/{player_id}", wait_until="load")
    # A 404 is drawn as "no such player", the same as for an id that does not exist, so the
    # screen does not tell a coach or a player that this professional is on record.
    page.get_by_text("No player with that id").wait_for(timeout=30000)
    body = text_of(page)
    assert f"find the next {matches['pro']}".lower() not in body
    for item in matches["items"]:
        assert item["fullName"].lower() not in body


# ---------------------------------------------------------------------------
# The public stories: the scouting map and "meet a boy who plays like a pro"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path, ready",
    [("/map", "future pros seen"), ("/next-pro", "Lay the professional over him")],
)
def test_the_public_stories_load_cleanly_with_their_data(page, path, ready):
    """Public by design, so there is no role to deny: they are opened here without signing in.
    Their numbers are checked against the sample files in test_demo_flow.py; this checks they
    found their data and logged no errors doing it."""
    page.goto(f"{WEB_URL}{path}", wait_until="networkidle")
    page.get_by_text(ready).first.wait_for(timeout=30000)
    assert "data is missing" not in text_of(page)
    assert_loaded_cleanly(page)


# ---------------------------------------------------------------------------
# Ask, in Arabic
# ---------------------------------------------------------------------------


def test_a_coach_asks_in_arabic_and_reads_the_answer_right_to_left(sign_in, page):
    """The scout's Arabic question is in test_demo_flow.py; this is the coach's, whose answer is
    limited to their own academy. Read by rule with or without the model, so it always runs."""
    sign_in("Coach", "/dashboard", then="/ask")
    page.get_by_role("heading", name="Ask NorthStar").wait_for(timeout=30000)
    page.get_by_label("Your question").fill("عايز ظهير شمال سريع في القاهرة")
    page.get_by_role("button", name="Ask", exact=True).click()
    page.get_by_text("كيف فُهم السؤال:").wait_for(timeout=180000)
    answer = page.locator("[dir='rtl']", has=page.get_by_text("كيف فُهم السؤال:")).first
    assert answer.count() == 1
    assert "السرعة" in page.get_by_test_id("not-used").inner_text()
    assert_loaded_cleanly(page)


# ---------------------------------------------------------------------------
# The scout's four steps
# ---------------------------------------------------------------------------


def test_the_scout_menu_is_the_four_steps(sign_in, page):
    """Each step opens on its first page, its pages are tabs, and the menu marks where you are."""
    sign_in("Scout", "/scout")
    menu = page.get_by_role("navigation", name="Main")

    def words(locator):
        """The words without the step number, and not in the capitals that CSS sets them in."""
        return [t.split()[-1].capitalize() for t in locator.all_inner_texts()]

    assert words(menu.get_by_role("link")) == ["Home", "Find", "Watch", "Check", "Decide"]
    for step, path, tabs in (
        ("Find", "/search", ["Search", "Ask", "Explore", "Team gaps", "Players abroad", "Your shortlist"]),
        ("Watch", "/watch", ["To watch", "Match video", "Match insights"]),
        ("Check", "/check", ["To check", "Compare", "Finishing"]),
        ("Decide", "/decide", []),
    ):
        menu.get_by_role("link", name=step, exact=True).click()
        page.wait_for_url(f"**{path}", timeout=30000)
        assert words(menu.locator("[aria-current]")) == [step]
        shown = page.get_by_role("navigation", name=f"{step} pages").get_by_role("link")
        assert shown.all_inner_texts() == tabs
    page.get_by_role("heading", name="To decide").wait_for(timeout=30000)
    # /explore is Find and /explore/finishing is Check: the longer address decides.
    page.goto(f"{WEB_URL}/explore/finishing", wait_until="load")
    page.get_by_role("navigation", name="Check pages").wait_for(timeout=30000)
    assert words(menu.locator("[aria-current]")) == ["Check"]


# ---------------------------------------------------------------------------
# Kept off
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path, heading, role, home, api_path, api_body",
    [
        ("/video", "Match video", "Player", "/me", "/video", None),
        ("/insights", "Match insights", "Coach", "/dashboard", "/insights", None),
        ("/insights", "Match insights", "Player", "/me", "/insights", None),
        ("/decide", "To decide", "Coach", "/dashboard", "/cases", None),
        ("/ask", "Ask NorthStar", "Player", "/me", "/assistant", {"question": "who are the best strikers"}),
    ],
)
def test_a_role_that_may_not_see_a_screen_is_sent_home(
    sign_in, page, identities, path, heading, role, home, api_path, api_body
):
    """The screen sends the role home, and the API refuses it with 403, so the two agree."""
    assert status_of(api_path, identities[role.lower()]["email"], api_body) == 403
    sign_in(role, home)
    page.goto(f"{WEB_URL}{path}", wait_until="load")
    page.wait_for_url(f"**{home}", timeout=20000)
    assert page.get_by_role("heading", name=heading).count() == 0
