"""Checks that run on every request before any route sees it.

Refusing NUL characters
-----------------------
PostgreSQL text cannot hold the NUL character (code point 0). Before this guard, a NUL in any
text the API stores or filters on (a player's name, a guardian's name, a match label, the
email typed at sign-in, a `status` or `matchLabel` query parameter) reached the database,
which refused it, and the API answered 500 Internal Server Error. Found by the security
testing in docs/threat-model.md ("Hardening request input", finding 2): twelve routes, one of them
the unauthenticated `POST /auth/login`.

Nothing leaked and nothing was half saved, because the transaction failed as a whole. But a
500 is the API saying it does not know what happened, any caller could produce them at will,
and they bury real errors in the log. No legitimate text needs a NUL, so the guard refuses it
at the door with 422 and says why, on every route, including routes added later.

What is checked: the path, the query string, and a JSON body. In JSON a NUL can only arrive
escaped as \\u0000 (JSON forbids a raw control character in a string), and the check counts
the backslashes in front of it, so a text that merely mentions "\\u0000" is not refused.

Refusing half of a character
-----------------------------
Characters outside the Basic Multilingual Plane (an emoji, some rare scripts) are written in
JSON as two escapes, a high and a low surrogate: `\\ud83c\\udfc6` is one trophy. Either half
on its own is not a character, and Python cannot write it as UTF-8. Before this guard, a lone
half anywhere in a JSON body (`\\udcff`, or the raw bytes `ED B3 BF`, which Python's JSON
reader also lets through) reached the route, and the API answered 500 when it wrote the text to
the database or back in its answer: on the bulk imports, on adding a player, and on the
unauthenticated `POST /auth/login`. Found by the import fuzzing in docs/threat-model.md
("Import fuzzing"). No legitimate text holds one, so the guard refuses it like a NUL: a lone
escape in a JSON body, or any surrogate written as raw bytes, which is invalid UTF-8 even
when paired. A query string or path is decoded with replacement characters, so it cannot
carry one.

One route is let past: the file of a coach's match video (`PUT /video/uploads/{id}/file`). Video is
full of zero bytes, none of it is text or reaches the database, and this guard holds a body in
memory, which gigabytes would exhaust. Its path and query string are still checked.
Tested by tests/test_request_guards.py.
"""

from __future__ import annotations

import json
import re

# A JSON escape for NUL that is not itself escaped: \u0000 after an even number of
# backslashes (zero included).
_JSON_NUL = re.compile(rb"(?<!\\)(?:\\\\)*\\u0000")

# The one body that is a file and not text. It streams to disk (services/video_upload.py).
_VIDEO_FILE = re.compile(r"/video/uploads/[0-9a-fA-F-]{36}/file")

# A surrogate escape not itself escaped (an even number of backslashes before it). A high one
# followed at once by a low one is a whole character; a high one alone, or a low one that no
# high one claimed, is half of one.
_JSON_SURROGATE = re.compile(
    rb"(?<!\\)(?:\\\\)*\\u[dD][89abAB][0-9a-fA-F]{2}(?P<low>\\u[dD][c-fC-F][0-9a-fA-F]{2})?"
    rb"|(?P<lone_low>(?<!\\)(?:\\\\)*\\u[dD][c-fC-F][0-9a-fA-F]{2})"
)
# A surrogate written as UTF-8 bytes (ED A0..BF xx). Never valid UTF-8, paired or not.
_RAW_SURROGATE = re.compile(rb"\xed[\xa0-\xbf][\x80-\xbf]")

NUL_REFUSED = "Text sent to NorthStar may not contain a NUL character (code 0). Nothing was saved."
HALF_CHARACTER_REFUSED = (
    "Text sent to NorthStar holds half of a character (a lone surrogate), which is not valid "
    "text. Nothing was saved."
)


def _has_half_character(body: bytes) -> bool:
    if _RAW_SURROGATE.search(body):
        return True
    return any(
        m.group("lone_low") or not m.group("low") for m in _JSON_SURROGATE.finditer(body)
    )


class RefuseNulCharacters:
    """ASGI middleware: answer 422 to any request carrying a NUL character or half a character."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if "\x00" in scope.get("path", "") or b"%00" in scope.get("query_string", b""):
            await _refuse(send)
            return

        if scope["method"] == "PUT" and _VIDEO_FILE.fullmatch(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        # Read the body once, check it, then hand the same bytes on to the app.
        messages = []
        body = b""
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                break
            body += message.get("body", b"")
            if not message.get("more_body", False):
                break

        if b"\x00" in body or _JSON_NUL.search(body):
            await _refuse(send)
            return
        if _has_half_character(body):
            await _refuse(send, HALF_CHARACTER_REFUSED)
            return

        replay = iter(messages)

        async def receive_again():
            try:
                return next(replay)
            except StopIteration:
                return await receive()

        await self.app(scope, receive_again, send)


async def _refuse(send, detail: str = NUL_REFUSED) -> None:
    payload = json.dumps({"detail": detail}).encode()
    await send({
        "type": "http.response.start",
        "status": 422,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
        ],
    })
    await send({"type": "http.response.body", "body": payload})
