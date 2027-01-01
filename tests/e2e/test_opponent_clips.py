"""A coach cuts a clip of the next opponent from their own video, watches it, and takes it back.

The video is drawn here, so no footage is needed. Skipped without OpenCV, VIDEO_DIR or the real league.
"""

from __future__ import annotations

import os

import pytest
from conftest import WEB_URL
from test_demo_flow import api
from test_video_upload import coach, drawn  # noqa: F401  (fixtures)

TITLE = "E2E drawn match"
NOTE = "E2E nobody follows the late run"


@pytest.fixture
def opponent(coach):  # noqa: F811
    clubs = api("/opponents", coach)
    if not clubs or not clubs[0]["next"]:
        pytest.skip("no fixture of this coach's club is loaded")
    return clubs[0]


def _at(page, seconds: float) -> None:
    page.get_by_label("The video to cut from").evaluate(
        "(v, t) => new Promise(r => { v.addEventListener('seeked', r, { once: true }); v.currentTime = t; })", seconds)


def test_a_coach_cuts_a_clip_of_the_next_opponent(sign_in, page, opponent, drawn):  # noqa: F811
    shots = os.environ.get("E2E_SHOTS")

    def shot(label: str) -> None:
        if shots:
            page.screenshot(path=f"{shots}/{label}.png", full_page=True)

    sign_in("Coach", "/dashboard")
    page.goto(f"{WEB_URL}/club/next", wait_until="load")
    section = page.locator("section#clips")
    section.wait_for(timeout=30000)
    shot("clips_before")
    section.get_by_role("button", name="Add a clip").click()
    save = section.get_by_role("button", name="Save the clip")
    section.get_by_label("Video file").set_input_files(str(drawn))
    section.get_by_role("button", name="Starts here").wait_for()
    page.wait_for_function("document.querySelector('section#clips video')?.readyState >= 2")
    assert save.is_disabled()

    # An end before the start is not a clip.
    _at(page, 2.4)
    section.get_by_role("button", name="Starts here").click()
    _at(page, 0.5)
    section.get_by_role("button", name="Ends here").click()
    section.get_by_text("The end has to come after the start.").wait_for()
    assert save.is_disabled()
    section.get_by_role("button", name="Starts here").click()
    _at(page, 2.4)
    section.get_by_role("button", name="Ends here").click()

    section.get_by_label("Match", exact=True).fill(TITLE)
    section.get_by_label("Day of the match").fill("2026-12-20")
    section.get_by_label("What it shows").select_option("defence")
    section.get_by_label("What to notice").fill(NOTE)
    shot("clips_form")
    save.click()
    section.get_by_text("Saved. Mark the next one").wait_for(timeout=30000)
    section.get_by_role("button", name="Done").click()
    try:
        # It opens at its start and plays its own stretch.
        clip = section.get_by_label(f"Clip: {NOTE}")
        clip.wait_for()
        page.wait_for_function("document.querySelector('section#clips video')?.currentTime > 0.4")
        section.get_by_role("button", name="Play the clip").click()
        page.wait_for_function("(v => v.paused && v.currentTime >= 2.3)(document.querySelector('section#clips video'))")
        assert clip.evaluate("v => v.currentTime") < 2.95
        shot("clips_after")

        section.get_by_role("button", name="Remove", exact=True).click()
        section.get_by_role("button", name="Remove this clip").click()
        section.get_by_text(NOTE).first.wait_for(state="detached")

        # The video itself stays until the academy removes it.
        page.goto(f"{WEB_URL}/video", wait_until="load")
        page.get_by_text(TITLE).first.wait_for(timeout=30000)
        page.get_by_role("button", name=f"Remove {TITLE}").first.click()
        page.get_by_role("button", name="Delete for good").click()
        page.get_by_text(TITLE).first.wait_for(state="detached")
    finally:
        _clean(page)


def _clean(page) -> None:
    """Whatever happened, this test's own video and its clips do not stay."""
    page.evaluate("""async (title) => {
        const base = location.origin.replace(/:3000$/, ":8000");
        const r = await fetch(`${base}/video/uploads`, { credentials: "include" });
        for (const u of (await r.json()).uploads.filter((u) => u.title === title))
          await fetch(`${base}/video/uploads/${u.id}`, { method: "DELETE", credentials: "include" });
    }""", TITLE)
