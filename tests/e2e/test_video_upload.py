"""A coach sends their academy's match video: marks the pitch on it, sends it, and takes it back.

The video is drawn here (an invented empty pitch), so no footage is needed. It needs OpenCV to
make it (ml/vision/requirements.txt) and an API started with VIDEO_DIR; skipped without either.
"""

from __future__ import annotations

import os

import pytest
from conftest import WEB_URL, text_of
from test_demo_flow import api

TITLE = "E2E drawn pitch"
SIZE = (1280, 720)
# Where the drawn pitch's points are, in the video's own pixels.
AT = {
    "Far left corner": (330, 200), "Halfway line, far side": (640, 200), "Far right corner": (950, 200),
    "Near right corner": (1240, 640), "Halfway line, near side": (640, 640), "Near left corner": (40, 640),
    "Centre spot": (640, 339),
}


@pytest.fixture
def drawn(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    path = tmp_path / "match.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"vp09"), 10, SIZE)
    if not out.isOpened():
        pytest.skip("this OpenCV cannot write a video a browser plays")
    frame = np.full((SIZE[1], SIZE[0], 3), (60, 120, 60), np.uint8)
    edge = np.array([AT[k] for k in ("Far left corner", "Far right corner", "Near right corner", "Near left corner")])
    cv2.polylines(frame, [edge], True, (255, 255, 255), 3)
    cv2.line(frame, AT["Halfway line, far side"], AT["Halfway line, near side"], (255, 255, 255), 3)
    cv2.circle(frame, AT["Centre spot"], 5, (255, 255, 255), -1)
    for _ in range(30):
        out.write(frame)
    out.release()
    return path


@pytest.fixture
def coach(drawn):
    who = next(row for row in api("/dev/identities") if row["role"] == "coach")["email"]
    if not api("/video/uploads", who)["enabled"]:
        pytest.skip("the API was started without VIDEO_DIR")
    return who


def test_a_coach_marks_the_pitch_sends_the_video_and_takes_it_back(sign_in, page, coach, drawn):
    shots = os.environ.get("E2E_SHOTS")

    def shot(label: str) -> None:
        if shots:
            page.screenshot(path=f"{shots}/{label}.png", full_page=True)

    sign_in("Coach", "/dashboard")
    page.goto(f"{WEB_URL}/video", wait_until="load")
    page.get_by_role("button", name="Upload a match").click(timeout=30000)
    page.get_by_label("Video file").set_input_files(str(drawn))
    picture = page.get_by_role("img", name="Place the pitch point")
    picture.wait_for(timeout=30000)
    send = page.get_by_role("button", name="Send the video")
    assert send.is_disabled()

    # The screen asks for the needed points one after the other.
    for label, (x, y) in AT.items():
        page.get_by_role("button", name=label, exact=False).first.click()
        box = picture.bounding_box()
        picture.click(position={"x": x / SIZE[0] * box["width"], "y": y / SIZE[1] * box["height"]})
    shot("u1-marked")
    page.get_by_label("Match", exact=True).fill(TITLE)
    page.get_by_label("Day of the match").fill("2026-12-01")
    assert send.is_enabled()
    send.click()
    page.get_by_text("The video has arrived and is in the queue.").wait_for(timeout=30000)
    try:
        assert TITLE.lower() in text_of(page) and "waiting" in text_of(page)
        shot("u2-queued")
    finally:
        page.get_by_role("button", name=f"Remove {TITLE}").first.click()
        page.get_by_role("button", name="Delete for good").click()
        # This button goes once the server has answered; "Remove" went as soon as it was pressed.
        page.get_by_role("button", name="Delete for good").wait_for(state="detached", timeout=15000)
    assert all(u["title"] != TITLE for u in api("/video/uploads", coach)["uploads"])


def test_only_a_coach_is_offered_the_upload(sign_in, page):
    sign_in("Scout", "/scout")
    page.goto(f"{WEB_URL}/video", wait_until="load")
    page.get_by_role("heading", name="Match video").wait_for(timeout=30000)
    page.wait_for_timeout(1500)
    assert page.get_by_role("button", name="Upload a match").count() == 0
