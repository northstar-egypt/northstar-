"""A coach marks one pass on the pitch replay and reads what opened the other team up.

Needs a clip loaded with its replay (data/pipelines/video/README.md); skipped without one. Nothing
is saved, so the clip is left as it was found. E2E_MOMENT ("clip title part;kick;arrive;passer;receiver")
marks that pass, for a picture of a chosen moment; otherwise it is any two teammates.
"""

from __future__ import annotations

import os

import pytest
from conftest import WEB_URL
from test_demo_flow import api

PASS = os.environ.get("E2E_MOMENT", ";10;12;;").split(";")


@pytest.fixture(scope="session")
def identities():
    return {row["role"]: row for row in api("/dev/identities")}


@pytest.fixture
def clip(identities):
    coach = identities["coach"]["email"]
    for listed in api("/video", coach):
        if PASS[0] in listed["title"] and api(f"/video/{listed['id']}", coach)["hasReplay"]:
            return listed | {"coach": coach, "tracks": api(f"/video/{listed['id']}/replay", coach)}
    pytest.skip("no match video with a replay: see data/pipelines/video/README.md")


def test_a_coach_marks_a_pass_and_reads_what_opened_them_up(sign_in, page, clip):
    kick, arrive = float(PASS[1]), float(PASS[2])
    step = clip["tracks"]["step"]

    def where(track: dict, t: float):
        k = round(t / step) - track["start"]
        return track["xy"][k] if 0 <= k < len(track["xy"]) else None

    seen = {t["track"]: t for t in clip["tracks"]["tracks"]
            if t["role"] == "player" and where(t, kick) and where(t, arrive)}
    if PASS[3]:
        passer, receiver = seen[int(PASS[3])], seen[int(PASS[4])]
    else:
        passer = next(iter(seen.values()))
        receiver = next(t for t in seen.values() if t["team"] == passer["team"] and t is not passer)
    shots = os.environ.get("E2E_SHOTS")
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    sign_in("Coach", "/dashboard")
    page.goto(f"{WEB_URL}/video?clip={clip['id']}", wait_until="load")
    pitch = page.get_by_role("img", name="Pitch replay")
    pitch.wait_for(timeout=60000)
    time = page.get_by_label("Time in the clip").first
    pitch.scroll_into_view_if_needed()

    def click(x: float, y: float) -> None:
        box = pitch.bounding_box()
        pitch.click(position={"x": x / 105 * box["width"], "y": y / 68 * box["height"]})

    time.fill(str(kick))
    click(1, 1)  # by the corner flag: nobody is there, so nothing is marked
    page.get_by_text("Nobody is there").wait_for()
    click(*where(passer, kick))
    # Clicking again without moving on is not a pass, so it asks nothing.
    page.get_by_text("Move on to the moment a teammate gets the ball").wait_for()
    click(*where(receiver, arrive))
    page.get_by_text("First move on").wait_for()
    assert page.get_by_text("Pressure on the ball").count() == 0
    time.fill(str(arrive))
    page.get_by_text("Now click the teammate who gets the ball").wait_for()
    click(*where(receiver, arrive))
    page.get_by_text("Pressure on the ball").wait_for(timeout=15000)
    assert page.get_by_text("Checked on").count() == 1
    if api(f"/video/{clip['id']}", clip["coach"])["hasVideo"]:
        film = page.locator("video")
        page.wait_for_function("t => { const v = document.querySelector('video'); "
                               "return v.readyState >= 2 && Math.abs(v.currentTime - t) < 0.1 }", arg=arrive)
        assert film.evaluate("v => v.error") is None
        assert page.get_by_role("img", name="Match video").locator("polygon").count() >= 2
    if shots:
        page.wait_for_timeout(500)
        page.locator("section, div").filter(has=pitch).last.screenshot(path=f"{shots}/moment.png")
        page.screenshot(path=f"{shots}/moment-page.png")

    # Playing it back starts before the kick and stops by itself just after the ball arrived.
    page.get_by_role("button", name="Play it back").click()
    page.get_by_role("button", name="Play it back").wait_for(timeout=20000)
    assert float(time.input_value()) >= arrive
    if shots:
        page.screenshot(path=f"{shots}/moment-played.png")

    page.get_by_role("button", name="Mark another pass").click()
    page.get_by_text("Move to the moment the pass is kicked").wait_for()
    assert page.get_by_text("Pressure on the ball").count() == 0
    assert problems == []
