"""Fixtures for the browser tests.

Firefox, because that is the browser the team uses. See the README.

The suite skips rather than fails when the web app or the API is not answering. A developer
who forgot a terminal should be told that, not handed twelve red assertions that look like
broken code.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

WEB_URL = os.environ.get("E2E_WEB_URL", "http://localhost:3000")
API_URL = os.environ.get("E2E_API_URL", "http://localhost:8000")
HEADED = os.environ.get("E2E_HEADED") == "1"
# Recording (docs/demo.md, "A recording to fall back on"): E2E_VIDEO names a folder, and every
# browser window a test opens is saved there as a .webm when it closes. E2E_SLOW_MO waits that
# many milliseconds before each action, so a recording can be followed by eye.
VIDEO_DIR = os.environ.get("E2E_VIDEO")
SLOW_MO = int(os.environ.get("E2E_SLOW_MO", "0"))
VIEWPORT = {"width": 1280, "height": 900}


def context_options() -> dict:
    """What every browser window in the suite opens with: the size, and the recording if asked."""
    options: dict = {"viewport": VIEWPORT}
    if VIDEO_DIR:
        options["record_video_dir"] = VIDEO_DIR
        options["record_video_size"] = VIEWPORT
    return options

# Generous, because the first paint has to wait on a round trip to the API and then on React
# hydrating. Too short here produces flakes that look like application bugs.
SETTLE_MS = 4000


def _reachable(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status < 500
    except (urllib.error.URLError, OSError):
        return False


@pytest.fixture(scope="session", autouse=True)
def services_up():
    if not _reachable(f"{API_URL}/health"):
        pytest.skip(
            f"No API at {API_URL}. Start it with:\n"
            f"  cd apps/api && uvicorn app.main:app --port 8000"
        )
    if not _reachable(WEB_URL):
        pytest.skip(
            f"No web app at {WEB_URL}. Start it with:\n"
            f"  npm run build --workspace @northstar/web\n"
            f"  npx next start apps/web -p 3000"
        )


@pytest.fixture(scope="session")
def browser():
    playwright = pytest.importorskip(
        "playwright.sync_api",
        reason="pip install -r data/pipelines/requirements.txt, then python -m playwright install firefox",
    )
    with playwright.sync_playwright() as p:
        try:
            firefox = p.firefox.launch(headless=not HEADED, slow_mo=SLOW_MO)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(
                f"Could not launch Firefox ({exc}). Install it with:\n"
                f"  python -m playwright install firefox"
            )
        yield firefox
        firefox.close()


def _from_dev_overlay(error) -> bool:
    """An error thrown by Next.js's development overlay, not by the application.

    The Docker web container runs `next dev`, which injects that overlay. When a test leaves a
    page while the overlay has a request open, it cancels it and Firefox reports "The
    operation was aborted" with the overlay's code on the stack. That failed about one test
    run in four, at random. A production build (`next start`) has no overlay.
    """
    return "next-devtools" in (getattr(error, "stack", None) or "")


@pytest.fixture
def page(browser):
    """A fresh context per test, so one test's signed-in state cannot leak into another."""
    context = browser.new_context(**context_options())
    page = context.new_page()

    # Anything the page throws is a failure worth seeing, even when the assertions pass.
    errors: list[str] = []
    page.on("pageerror", lambda e: None if _from_dev_overlay(e) else errors.append(str(e)))
    page.errors = errors  # type: ignore[attr-defined]

    # What the page logged as an error in the console. Recorded for every test, asserted only by
    # the tests that check a screen loads cleanly (test_newer_screens.py), so the older tests do
    # not start failing on a warning nobody has looked at yet.
    console: list[str] = []
    page.on(
        "console",
        lambda m: console.append(m.text)
        if m.type == "error" and "next-devtools" not in (m.location or {}).get("url", "")
        else None,
    )
    page.console_errors = console  # type: ignore[attr-defined]

    yield page

    context.close()
    assert not errors, f"the page raised: {errors}"


@pytest.fixture
def sign_in(page):
    """Sign in through the login screen as one of the demo roles.

    The demo buttons call the real POST /auth/login with the published demo password, so this
    exercises the same sign-in a person would, and the browser then holds a real session
    cookie.
    """

    def _sign_in(role: str, expect_url: str, then: str | None = None) -> None:
        """Sign in, check the role landed on its home (`expect_url`), then optionally open
        another screen (`then`)."""
        page.goto(f"{WEB_URL}/login", wait_until="networkidle")
        page.get_by_role("button", name=role).click()
        page.wait_for_url(f"**{expect_url}", timeout=20000)
        page.wait_for_timeout(SETTLE_MS)
        if then:
            page.goto(f"{WEB_URL}{then}", wait_until="networkidle")
            page.wait_for_timeout(SETTLE_MS)

    return _sign_in


def text_of(page) -> str:
    """The page as the user reads it, lowercased.

    Lowercased deliberately. Several labels are uppercased in CSS, and `inner_text` reports the
    rendered casing, so a case-sensitive assertion fails on a page that is working. That
    mistake cost an hour of chasing a bug that did not exist.
    """
    return page.locator("body").inner_text().lower()


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

_TABLE = json.loads(
    (Path(__file__).resolve().parents[2] / "apps/web/lib/english-names.json").read_text(encoding="utf-8")
)
_ARABIC = re.compile("[\u0621-\u064a]+(?: +[\u0621-\u064a]+)*")


def _plain(text: str) -> str:
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ؤ", "و"), ("ى", "ي")):
        text = text.replace(a, b)
    return " ".join(text.split())


_ENGLISH = {_plain(k): v for k, v in {**_TABLE["words"], **_TABLE["phrases"]}.items()}


def english(value):
    """The names in an API answer as the screens show them (apps/web/lib/english-names.ts)."""
    if isinstance(value, dict):
        return {k: v if k in ("fields", "chips") else english(v) for k, v in value.items()}
    if isinstance(value, list):
        return [english(v) for v in value]
    if not isinstance(value, str):
        return value

    def convert(match: re.Match) -> str:
        words, out, i = _plain(match[0]).split(" "), [], 0
        while i < len(words):
            for n in range(min(5, len(words) - i), 0, -1):
                if spelled := _ENGLISH.get(" ".join(words[i:i + n])):
                    out.append(spelled)
                    i += n
                    break
            else:
                return match[0]
        return " ".join(out)

    return _ARABIC.sub(convert, value)
