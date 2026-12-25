"""The federation's Egypt simulator: move the days, change the rule, see who is found and missed.

Expected values are read from the saved results the screen loads, which ml/tests/test_scouting_map.py
holds equal to ml/README.md, so no number is typed in here.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import SETTLE_MS, WEB_URL, text_of

DATA = json.loads(
    (Path(__file__).resolve().parents[2] / "apps/web/public/story/scouting-map.sample.json").read_text("utf-8")
)
FAIR, GREEDY = "NorthStar, every governorate", "NorthStar, most pros"
EVERYONE = sum(g["pros"] for g in DATA["governorates"].values())
PHONE = {"width": 390, "height": 844}


def shown(x: float) -> str:
    return str(round(x)) if abs(x - round(x)) < 0.05 else f"{x:.1f}"


def figures(page) -> list[str]:
    """Found, missed, governorates and academies, as the screen prints them."""
    return page.get_by_role("region", name="What happens").locator("dd").all_inner_texts()


def expected(plan: str, days: int) -> list[str]:
    at = DATA["plans"][plan][str(days)]
    return [shown(at["seen"]), shown(EVERYONE - at["seen"]), shown(at["governorates"]), shown(at["visits"])]


def test_the_federation_moves_the_days_and_the_rule(sign_in, page):
    sign_in("Federation", "/oversight")
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Simulator").click()
    page.get_by_role("heading", name="Egypt simulator").wait_for(timeout=20000)
    body = text_of(page)
    assert "simulated" in body and "made-up players" in body

    days = page.get_by_label("Scouting days in a season")
    for budget in (30, 60, 120):  # the budgets ml/README.md publishes
        days.fill(str(budget))
        for plan, button in ((GREEDY, "Go where the chance is highest"), (FAIR, "Cover every governorate first")):
            page.get_by_role("button", name=button).click()
            assert figures(page) == expected(plan, budget), (plan, budget)

    # At 60 days covering every governorate finds fewer than going nearest first, and it says so.
    days.fill("60")
    nearest = DATA["plans"]["Nearest academies first"]["60"]["seen"] - DATA["plans"][FAIR]["60"]["seen"]
    assert f"{shown(nearest)} fewer than visiting the nearest academies first" in text_of(page)
    assert not page.console_errors, page.console_errors


def test_enough_days_find_everyone(sign_in, page):
    sign_in("Federation", "/oversight", then="/simulator")
    days = page.get_by_label("Scouting days in a season")
    days.wait_for(timeout=20000)
    days.press("End")
    found, missed, governorates, academies = figures(page)
    assert (found, missed) == (shown(EVERYONE), "0")
    assert (governorates, academies) == (str(len(DATA["governorates"])), str(DATA["academies"]))
    assert "more days would find nobody new" in text_of(page)


def test_pointing_at_a_governorate_gives_its_numbers(sign_in, page):
    sign_in("Federation", "/oversight", then="/simulator")
    page.locator("g[data-code='EG-SHG']").click(timeout=20000)
    at, whole = DATA["plans"][FAIR]["60"]["byGovernorate"]["EG-SHG"][0], DATA["governorates"]["EG-SHG"]
    assert f"{whole['name']}: {shown(at)} of its {shown(whole['pros'])} future pros found".lower() in text_of(page)


@pytest.mark.parametrize("role, home", [("Coach", "/dashboard"), ("Player", "/me")])
def test_other_roles_are_sent_home(sign_in, page, role, home):
    sign_in(role, home)
    page.goto(f"{WEB_URL}/simulator", wait_until="load")
    page.wait_for_url(f"**{home}", timeout=20000)
    assert page.get_by_role("heading", name="Egypt simulator").count() == 0


def test_the_simulator_fits_a_phone(browser):
    context = browser.new_context(viewport=PHONE, has_touch=True)
    page = context.new_page()
    try:
        page.goto(f"{WEB_URL}/login", wait_until="networkidle")
        page.get_by_role("button", name="Federation").click()
        page.wait_for_url("**/oversight", timeout=20000)
        page.goto(f"{WEB_URL}/simulator", wait_until="networkidle")
        page.wait_for_timeout(SETTLE_MS)
        assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 1
        for box in page.locator("main button, main input").evaluate_all(
                "els => els.map(e => e.getBoundingClientRect()).map(b => [b.left, b.right])"):
            assert box[0] >= -1 and box[1] <= PHONE["width"] + 1
    finally:
        context.close()
