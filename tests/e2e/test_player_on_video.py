"""Match video in the player's file: a coach says who a tracked player is, and a scout then finds
the clip in that player's file, opens it on that player, and starts a match report from it.

Needs a clip loaded (data/pipelines/video/README.md); skipped without one. The name is taken off
again afterwards, so the clip is left as it was found.
"""

from __future__ import annotations

import os
import urllib.request

import pytest
from conftest import API_URL, WEB_URL, text_of
from test_demo_flow import _session, api, drop_case

DAY = "2026-11-20"


@pytest.fixture
def unnamed(identities):
    """A clip and one of its players nobody has named."""
    coach = identities["coach"]["email"]
    for listed in api("/video", coach):
        clip = api(f"/video/{listed['id']}", coach)
        free = [p for p in clip["players"] if p["name"] is None and p["role"] == "player"]
        if free and clip["playedOn"] in (None, DAY):
            track = free[0]["track"]
            yield clip, track
            url = f"{API_URL}/video/{clip['id']}/tracks/{track}/player"
            if any(p["track"] == track and p["name"] for p in api(f"/video/{clip['id']}", coach)["players"]):
                _session(coach).open(urllib.request.Request(url, method="DELETE", headers={"Origin": WEB_URL}))
            return
    pytest.skip("no match video with an unnamed player: see data/pipelines/video/README.md")


@pytest.fixture(scope="session")
def identities():
    return {row["role"]: row for row in api("/dev/identities")}


def test_a_coach_names_a_player_and_a_scout_finds_the_clip(sign_in, page, identities, unnamed):
    clip, track = unnamed
    coach, scout = identities["coach"]["email"], identities["scout"]["email"]
    row = next(r for r in api("/players", coach) if r["player"]["primarySport"] == clip["sport"])
    player, name = row["player"]["id"], row["player"]["fullName"]
    known = any(c["playerId"] == player for c in api("/cases", scout)["cases"])
    shots = os.environ.get("E2E_SHOTS")

    def shot(label: str) -> None:
        if shots:
            page.wait_for_timeout(1000)
            page.screenshot(path=f"{shots}/{label}.png", full_page=True)

    # The coach opens the clip on that player and says who it is.
    sign_in("Coach", "/dashboard")
    page.goto(f"{WEB_URL}/video?clip={clip['id']}&track={track}", wait_until="load")
    page.get_by_text("Who is this?").wait_for(timeout=30000)
    page.locator("main form select").select_option(player)
    page.get_by_label("Day of the match").fill(DAY)
    shot("v1-naming")
    page.get_by_role("button", name="Save name").click()
    page.get_by_role("button", name="Wrong player, take the name off").wait_for(timeout=15000)
    assert page.get_by_role("main").get_by_role("link", name=name).count() == 1

    # The scout finds the clip in the player's file.
    page.context.clear_cookies()
    sign_in("Scout", "/scout")
    try:
        page.goto(f"{WEB_URL}/players/{player}", wait_until="load")
        page.get_by_role("heading", name="On match video").wait_for(timeout=120000)
        metrics = next(p for p in clip["players"] if p["track"] == track)["metrics"]
        assert f"{metrics['distance_m']:.1f}" in text_of(page) or str(metrics["distance_m"]) in text_of(page)
        shot("v2-file")

        # A report started from the clip carries its day and its match.
        if not known:
            page.get_by_role("button", name="Start scouting").click()
        page.get_by_role("button", name="Add match report").click()
        page.get_by_role("button", name="Use this match").click()
        assert page.get_by_label("Day of the match").input_value() == DAY
        assert page.get_by_label("Match (optional)").input_value() == clip["title"]
        shot("v3-report")

        # The clip opens on this player, who a scout can read about and not rename.
        page.get_by_role("heading", name=clip["title"]).get_by_role("link").click()
        page.get_by_role("heading", name=f"Where {name}").wait_for(timeout=30000)
        assert page.get_by_role("button", name="Wrong player, take the name off").count() == 0
    finally:
        if not known:
            drop_case(scout, player)
