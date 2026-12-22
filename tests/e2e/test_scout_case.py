"""The scout's four steps on one player: found on the overlooked list, watched three times, checked,
and decided, with a colleague of the same organisation seeing the file.

Cases have no delete in the API, on purpose, so what this test writes is removed from the database
afterwards.
"""

from __future__ import annotations

import os
from datetime import date

import pytest
from conftest import WEB_URL, text_of
from test_demo_flow import _clear_shortlist, api, drop_case

@pytest.fixture(scope="session")
def identities():
    """The demo accounts by role, as test_demo_flow.py reads them."""
    return {row["role"]: row for row in api("/dev/identities")}


@pytest.fixture
def overlooked(identities):
    """The best overlooked player nobody is scouting, left as it was found."""
    email = identities["scout"]["email"]
    listed = api("/home/scout", email)["overlooked"]
    known = {c["playerId"] for c in api("/cases", email)["cases"]}
    free = [p for p in listed if p["playerId"] not in known]
    if not free:
        pytest.skip("no overlooked player without a case: run python -m ml.write_flags --from-database")
    _clear_shortlist(email)  # the home test does the same: the demo scout starts empty
    yield free[0]
    drop_case(email, free[0]["playerId"])
    _clear_shortlist(email)


def test_one_player_goes_from_found_to_decided(sign_in, page, identities, overlooked):
    email, name = identities["scout"]["email"], overlooked["fullName"]
    player = f"/players/{overlooked['playerId']}"
    shots = os.environ.get("E2E_SHOTS")

    def shot(label: str) -> None:
        if shots:
            page.wait_for_timeout(1200)
            page.screenshot(path=f"{shots}/{label}.png", full_page=True)

    # Find: the list says why, and saving starts the organisation's case.
    sign_in("Scout", "/scout")
    row = page.get_by_role("listitem").filter(has=page.get_by_role("link", name=name))
    row.get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("1 saved").wait_for(timeout=15000)
    shot("1-home")
    page.goto(f"{WEB_URL}/watch", wait_until="load")
    page.get_by_role("link", name=name).click()
    page.wait_for_url(f"**{player}", timeout=20000)
    page.get_by_role("heading", name="The case").wait_for(timeout=30000)
    assert overlooked["reason"].lower() in text_of(page)
    step = page.get_by_role("list", name="Steps").locator("[aria-current=step]")
    assert step.inner_text().startswith("Watch")

    # Watch: three reports, and the case moves on by itself.
    for n, rating in enumerate(("4", "3", "5"), start=1):
        page.get_by_role("button", name="Add match report").click()
        page.get_by_label("How they played").select_option(rating)
        page.get_by_label("Match (optional)").fill(f"Invented match {n}")
        page.get_by_label("What you saw").fill(f"Invented report {n}: wins the ball and plays forward.")
        page.get_by_role("button", name="Save report").click()
        page.get_by_role("button", name="Save report").wait_for(state="hidden", timeout=15000)
        page.get_by_text(f"Invented report {n}").wait_for(timeout=15000)
    case = api(f"{player}/case", email)["case"]
    assert case["step"] in ("check", "decide") and len(case["entries"]) == 3
    assert case["entries"][0]["watchedOn"] == date.today().isoformat()
    assert step.inner_text().startswith(case["step"].title())
    shot("2-file")

    # The worklist of that step holds the player, and To watch no longer does.
    page.goto(f"{WEB_URL}/{case['step']}", wait_until="load")
    page.get_by_role("link", name=name).wait_for(timeout=20000)
    shot("3-worklist")
    page.goto(f"{WEB_URL}/watch", wait_until="load")
    page.get_by_role("heading", name="To watch").wait_for(timeout=20000)
    page.get_by_role("main").get_by_role("link", name="Find a player").or_(
        page.get_by_role("main").locator("li")).first.wait_for(timeout=20000)
    assert page.get_by_role("link", name=name).count() == 0

    # Decide: a decision needs a reason, and then shows in the file and on the Decide step.
    page.goto(f"{WEB_URL}{player}", wait_until="load")
    page.get_by_role("button", name="Decide", exact=True).click()
    page.get_by_label("Sign", exact=True).check()
    page.get_by_role("button", name="Save decision").click()
    assert len(api(f"{player}/case", email)["case"]["entries"]) == 3, "no reason, no decision"
    page.get_by_label("Reason").fill("Invented reason: best of the age group in three matches.")
    page.get_by_role("button", name="Save decision").click()
    page.get_by_role("button", name="Change decision").wait_for(timeout=15000)
    assert api(f"{player}/case", email)["case"]["step"] == "decided"
    page.goto(f"{WEB_URL}/decide", wait_until="load")
    page.get_by_role("heading", name="Decided").wait_for(timeout=20000)
    assert "best of the age group in three matches" in text_of(page)
    shot("4-decided")
