"""A coach asks for a second opinion before letting a player go, and saves the decision.

The API never deletes a decision, so the one written here is removed from the database afterwards. Its
audit row stays, as every audit row does.
"""

from __future__ import annotations

import os

import pytest
from conftest import WEB_URL, text_of
from test_demo_flow import api

REASON = "Invented reason for the browser test: the family is moving."


@pytest.fixture
def forget():
    yield
    sqlalchemy = pytest.importorskip("sqlalchemy")
    url = os.environ.get("E2E_DATABASE_URL", "postgresql+psycopg://northstar:northstar@localhost:5432/northstar")
    with sqlalchemy.create_engine(url).begin() as db:
        db.execute(sqlalchemy.text(
            "DELETE FROM release_decision WHERE reason = :r"), {"r": REASON})


def test_a_coach_reads_the_second_opinion_and_decides(sign_in, page, forget):
    sign_in("Coach", "/dashboard")
    coach = {row["role"]: row for row in api("/dev/identities")}["coach"]["email"]
    squad = [r["player"]["id"] for r in api("/players", coach)]
    player = next((i for i in squad if api(f"/players/{i}/profile", coach, timeout=120)["permissions"]["canRelease"]), None)
    if player is None:
        pytest.skip("the demo coach has no young player")

    page.goto(f"{WEB_URL}/players/{player}", wait_until="load")
    page.get_by_role("link", name="Release check").click()
    page.get_by_role("heading", name="Check first").wait_for(timeout=30000)
    said = api(f"/players/{player}/release-check", coach)
    body = text_of(page)
    assert (said["opinion"]["headline"] or said["opinion"]["reason"]).lower() in body
    if said["opinion"]["rank"] is None:
        assert "became professionals" not in body and " of them" not in body
    else:
        assert "simulated players, not real careers" in body

    save = page.get_by_role("button", name="Save decision")
    page.get_by_role("button", name="Let the player go").click()
    assert save.is_disabled(), "no reason, no decision"
    page.get_by_label("Reason").fill(REASON)
    save.click()
    page.get_by_role("heading", name="Decided before").wait_for(timeout=15000)
    assert REASON.lower() in text_of(page)
    assert api(f"/players/{player}/release-check", coach)["decisions"][0]["decision"] == "release"
    assert api(f"/players/{player}/profile", coach, timeout=120)["permissions"]["canRelease"], "still on the list"
