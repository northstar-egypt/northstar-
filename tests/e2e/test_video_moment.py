"""A coach reads moments of a match video: a pass, a run, a lost ball, a shot, and clicks gone wrong.

Needs a clip loaded with its replay (data/pipelines/video/README.md); skipped without one. The one
moment it saves it removes again, so the clip is left as it was found. E2E_MOMENT ("clip title part;kick;arrive;passer;receiver")
marks that pass, for a picture of a chosen moment; otherwise it is any two teammates.
"""

from __future__ import annotations

import os
import re

import pytest
from conftest import WEB_URL
from test_demo_flow import api

PASS = os.environ.get("E2E_MOMENT", ";10;12;;").split(";")
VERDICT = ("This opened them up|Still dangerous|A step forward, nothing broke|Nothing broke here|Too close to call|"
           "Not sure|Lost in a dangerous place|Lost in a safe place")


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


class Screen:
    """The marking screen, with the flat pitch open so a click can be aimed in metres."""

    def __init__(self, page, clip):
        self.page, self.step = page, clip["tracks"]["step"]
        page.goto(f"{WEB_URL}/video?clip={clip['id']}", wait_until="load")
        page.get_by_role("button", name="Flat pitch").click(timeout=60000)
        self.pitch = page.get_by_role("img", name="Pitch replay")
        self.pitch.wait_for()
        self.time = page.get_by_label("Time in the clip").first
        self.film = page.locator("video").count() > 0

    def where(self, track: dict, t: float):
        k = round(t / self.step) - track["start"]
        return track["xy"][k] if 0 <= k < len(track["xy"]) else None

    def to(self, t: float) -> None:
        self.time.fill(str(t))
        if self.film:  # a click before the picture has arrived is ignored
            self.page.wait_for_function("t => { const v = document.querySelector('video'); return !v || "
                                        "(!v.seeking && v.readyState >= 2 && Math.abs(v.currentTime - t) < 0.1) }", arg=t)
            self.page.wait_for_timeout(200)

    def click(self, x: float, y: float) -> None:
        box = self.pitch.bounding_box()
        self.pitch.click(position={"x": x / 105 * box["width"], "y": y / 68 * box["height"]})

    def on(self, track: dict, t: float) -> None:
        """Click a player, and say which one if two stand together."""
        self.click(*self.where(track, t))
        self.page.wait_for_timeout(200)
        if self.page.get_by_text("Two players are standing together").count():
            self.page.get_by_role("button", name="Number 1").click()

    def verdict(self) -> str:
        found = self.page.locator("div.text-3xl").filter(has_text=re.compile(VERDICT))
        found.wait_for(timeout=15000)
        return found.inner_text()


def test_a_coach_marks_a_pass_and_reads_it(sign_in, page, clip):
    kick, arrive = float(PASS[1]), float(PASS[2])
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    sign_in("Coach", "/dashboard")
    s = Screen(page, clip)
    seen = {t["track"]: t for t in clip["tracks"]["tracks"]
            if t["role"] == "player" and s.where(t, kick) and s.where(t, arrive)}
    if PASS[3]:
        passer, receiver = seen[int(PASS[3])], seen[int(PASS[4])]
    else:
        passer = next(iter(seen.values()))
        receiver = next(t for t in seen.values() if t["team"] == passer["team"] and t is not passer)
    opponent = next(t for t in seen.values() if t["team"] != passer["team"])

    # Clicks gone wrong: empty grass marks nothing, and a second click on the same moment is not an action.
    s.to(kick)
    s.click(1, 1)
    page.get_by_text("Nobody is there").wait_for()
    s.on(passer, kick)
    page.get_by_text("Now move on and click who has the ball next").wait_for()
    s.on(passer, kick)
    page.get_by_text("Got it. Now move on").wait_for()

    # Who was free, before anything else is marked; undo goes back one step at a time.
    page.get_by_role("button", name="Who was free?").click()
    page.get_by_text("likely to arrive").first.wait_for()
    page.get_by_role("button", name="Undo").click()

    s.to(arrive)
    s.on(receiver, arrive)
    said = s.verdict()
    # Only a dangerous moment is explained as one.
    assert (page.get_by_text("Pressure on the ball").count() > 0) <= (said in ("This opened them up", "Still dangerous"))
    shots = os.environ.get("E2E_SHOTS")
    if shots:
        page.screenshot(path=f"{shots}/moment.png", full_page=True)

    # Playing it back starts before the kick and stops by itself just after the ball arrived.
    page.get_by_role("button", name="Play it back").click()
    page.get_by_role("button", name="Play it back").wait_for(timeout=20000)
    assert float(s.time.input_value()) >= arrive

    # The wrong player was clicked: take only that mark back, and an opponent makes it a lost ball.
    page.get_by_role("button", name="Undo").click()
    page.get_by_text("Now move on and click who has the ball next").wait_for()
    s.to(arrive)
    s.on(opponent, arrive)
    assert s.verdict() in ("Lost in a dangerous place", "Lost in a safe place", "Too close to call", "Not sure")

    # The same player at both moments is a run.
    page.get_by_role("button", name="Undo").click()
    s.to(arrive)
    s.on(passer, arrive)
    s.verdict()

    page.get_by_role("button", name="Mark another moment").click()
    page.get_by_text("click the player with the ball").wait_for()

    # Marked backwards, it is the same action.
    s.to(arrive)
    s.on(receiver, arrive)
    s.to(kick)
    s.on(passer, kick)
    assert s.verdict() == said

    page.get_by_role("button", name="Mark another moment").click()
    s.to(kick)
    s.on(passer, kick)
    page.get_by_role("button", name="It was a shot").click()
    page.get_by_text("Chance of a goal").wait_for()
    assert problems == []


def test_a_moment_is_saved_counted_and_removed(sign_in, page, clip):
    kick, arrive = float(PASS[1]), float(PASS[2])
    sign_in("Coach", "/dashboard")
    s = Screen(page, clip)
    seen = {t["track"]: t for t in clip["tracks"]["tracks"]
            if t["role"] == "player" and s.where(t, kick) and s.where(t, arrive)}
    passer = seen[int(PASS[3])] if PASS[3] else next(iter(seen.values()))
    before = page.get_by_role("button", name="Remove the moment at").count()
    # A run: one player at both ends, so there is no question of who got it.
    s.to(kick)
    s.on(passer, kick)
    s.to(arrive)
    s.on(passer, arrive)
    said = s.verdict()
    page.get_by_role("button", name="Save this moment").click()
    page.get_by_text("Saved.", exact=True).wait_for()
    removes = page.get_by_role("button", name="Remove the moment at")
    assert removes.count() == before + 1
    if not before:
        # Calling the answer wrong takes it out of the totals; calling it right puts it back.
        page.locator("th", has_text="Threat added").wait_for()
        page.get_by_role("button", name="No", exact=True).click()
        page.get_by_text("It will not count in the totals").wait_for()
        assert page.locator("th", has_text="Threat added").count() == 0
        page.get_by_role("button", name="Yes", exact=True).click()
        page.locator("th", has_text="Threat added").wait_for()

    # It is still there after leaving the page, and opens as it was marked.
    page.reload(wait_until="load")
    at = f"{int(kick // 60)}:{int(kick % 60):02d}"
    page.get_by_role("button", name=f"Watch the moment at {at}").last.click(timeout=60000)
    assert s.verdict() == said
    page.get_by_role("button", name=f"Remove the moment at {at}").last.click()
    page.wait_for_function("n => document.querySelectorAll('[aria-label^=\"Remove the moment\"]').length === n", arg=before)


def test_a_paused_moment_shows_shapes_and_the_3d_replay_turns(sign_in, page, clip):
    sign_in("Coach", "/dashboard")
    s = Screen(page, clip)
    s.to(float(PASS[1]))
    page.get_by_role("button", name="Team shapes").click()
    page.get_by_text("m deep").or_(page.get_by_text("Not enough of either team")).first.wait_for()
    page.get_by_role("button", name="Who owns the space?").click()
    page.get_by_text("of the pitch").or_(page.get_by_text("One of the teams is not in view")).first.wait_for()
    page.get_by_role("button", name="3D replay").click()
    page.wait_for_timeout(3000)
    scene = page.get_by_role("img", name="The moment in 3D")
    if not scene.count():
        # No 3D on this machine: the screen goes back to the flat pitch by itself.
        s.pitch.wait_for()
        return
    page.get_by_text("Building the pitch").wait_for(state="hidden")
    scene.scroll_into_view_if_needed()
    box = scene.bounding_box()
    page.mouse.move(box["x"] + 300, box["y"] + 200)
    page.mouse.down()
    page.mouse.move(box["x"] + 450, box["y"] + 220, steps=4)
    page.mouse.up()
    page.wait_for_function("e => Number(e.dataset.turned) === 1", arg=scene.element_handle())
    assert page.get_by_text("Now move on").count() == 0  # turning it is not a click on somebody
    # Everybody on the flat pitch is somewhere on the 3D one: sweep it until a click finds one of them.
    for k in range(60):
        page.mouse.click(box["x"] + box["width"] * (0.1 + 0.08 * (k % 11)), box["y"] + box["height"] * (0.35 + 0.1 * (k // 11)))
        if page.get_by_text("Now move on").count() or page.get_by_text("Two players are standing together").count():
            break
    else:
        raise AssertionError("no click on the 3D pitch found a player")
