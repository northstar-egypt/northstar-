"""Reading kit colours (ml/vision/kits.py) from drawn players on drawn grass."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("cv2")

from ml.vision.kits import part_colour, summary, to_hex  # noqa: E402

GRASS = (60, 120, 50)  # BGR


def _player(shirt, shorts, socks) -> tuple[np.ndarray, list[int]]:
    """A 40 by 100 pixel figure with bare knees."""
    frame = np.full((140, 100, 3), GRASS, np.uint8)
    for top, bottom, colour in ((20, 34, (90, 120, 170)), (34, 64, shirt), (64, 84, shorts), (84, 94, (90, 120, 170)), (94, 118, socks)):
        frame[top:bottom, 36:64] = colour
    return frame, [30, 20, 70, 120]


def _near(hexed: str, bgr) -> bool:
    return max(abs(int(hexed[i:i + 2], 16) - c) for i, c in zip((5, 3, 1), bgr)) < 25


@pytest.mark.parametrize("shirt", [(200, 90, 30), (240, 240, 240), (40, 90, 20)])
def test_each_part_is_read_even_a_green_shirt(shirt) -> None:
    frame, box = _player(shirt, (30, 30, 30), (200, 90, 30))
    assert _near(to_hex(part_colour(frame, box, "shirt")), shirt)
    assert _near(to_hex(part_colour(frame, box, "shorts")), (30, 30, 30))
    assert _near(to_hex(part_colour(frame, box, "socks")), (200, 90, 30))


def test_a_number_on_the_back_does_not_change_the_shirt() -> None:
    frame, box = _player((200, 90, 30), (30, 30, 30), (30, 30, 30))
    frame[44:52, 47:53] = 255
    assert _near(to_hex(part_colour(frame, box, "shirt")), (200, 90, 30))


def test_nothing_but_grass_or_too_small_is_not_read() -> None:
    frame, box = _player(GRASS, GRASS, GRASS)
    assert part_colour(frame, box, "shorts") is None
    assert part_colour(frame, [30, 20, 40, 45], "shirt") is None


def test_one_player_in_the_wrong_team_does_not_decide_the_colour() -> None:
    blue, white = np.array([120.0, 140, 80]), np.array([235.0, 128, 128])
    looks = {(0, "player", str(k), "shirt"): [(80.0, white)] * 6 for k in range(4)}
    looks[(0, "player", "9", "shirt")] = [(200.0, blue)] * 12  # nearest the camera, seen most
    team = summary(looks)[0]
    assert _near(team["shirt"], (235, 235, 235)) and team["shorts"] is None and team["keeper"]["shirt"] is None
