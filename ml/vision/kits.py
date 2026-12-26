"""What each team wears, from the picture: the colour of the shirt, the shorts and the socks.

The 3D replay dresses its figures with these, so the team in blue on the video is in blue there too. Each
player is read where they stood closest to the camera, against the grass beside them (a keeper may wear
green), and every player counts once, so one player near the camera, or one in the wrong team, does not
decide the colour. What cannot be read is None and the screen uses a plain colour. Shirt numbers, stripes,
skin and hair are not read.

    python -m ml.vision.kits --video CLIP.mp4 --tracks TRACKS.csv --report REPORT.json
adds a `kits` block to the report's replay.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

# Part of the box from the top, and across from its middle: hips and knees move, so the bands are narrow.
PARTS = {"shirt": (0.20, 0.42, 0.14), "shorts": (0.50, 0.62, 0.20), "socks": (0.76, 0.88, 0.50)}
MIN_HEIGHT = 35  # pixels; a smaller player's shorts are three rows of mixed colours
LOOKS = 12  # frames per player, among the closest quarter of theirs
MIN_LOOKS = 4
NEAREST = 7  # players per team whose colour is used: far ones blur into the grass
MAX_LIFT = 1.6
LIT = 60  # percentile of brightness: only cloth above it counts, because shade turns white cloth blue
GRASS = 22.0  # Lab distance to the grass beside the player that still counts as grass


def part_colour(frame: np.ndarray, box, part: str) -> np.ndarray | None:
    """Colour (Lab) of one part of a player, or None when it is mostly grass."""
    import cv2

    top, bottom, half = PARTS[part]
    x1, y1, x2, y2 = (float(v) for v in box)
    w, h, mid = x2 - x1, y2 - y1, (x1 + x2) / 2
    if h < MIN_HEIGHT:
        return None

    def lab(left: float, right: float, up: float, down: float) -> np.ndarray:
        patch = frame[max(0, int(up)):int(down), max(0, int(left)):max(0, int(right))]
        return cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float) if patch.size else np.zeros((0, 3))

    beside = np.concatenate([lab(x1 - 0.5 * w, x1 - 0.1 * w, y1 + 0.5 * h, y2), lab(x2 + 0.1 * w, x2 + 0.5 * w, y1 + 0.5 * h, y2)])
    cloth = lab(mid - half * w, mid + half * w, y1 + top * h, y1 + bottom * h)
    if len(cloth) < 6 or not len(beside):
        return None
    cloth_only = cloth[np.linalg.norm(cloth - np.median(beside, axis=0), axis=1) > GRASS]
    if len(cloth_only) < max(6, (0.12 if part == "socks" else 0.3) * len(cloth)):
        return None
    # Two colours are told apart: on the legs the one least like the grass, and above them the commoner one,
    # so a dark sleeve or a number on the back does not mix in.
    _, label, centre = cv2.kmeans(cloth_only.astype(np.float32), 2, None, (3, 20, 0.5), 2, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(label[:, 0], minlength=2) / len(cloth_only)
    if np.linalg.norm(centre[0] - centre[1]) < 30:
        main = cloth_only
    elif part == "socks":
        far = np.linalg.norm(centre - np.median(beside, axis=0), axis=1)
        main = cloth_only[label[:, 0] == (int(far.argmax()) if share.min() >= 0.2 else int(share.argmax()))]
    else:
        bright = int(centre[:, 0].argmax())
        main = cloth_only[label[:, 0] == (bright if share[bright] >= 0.5 else 1 - bright)]
    return np.median(main[main[:, 0] >= np.percentile(main[:, 0], LIT)], axis=0)


def to_hex(lab: np.ndarray) -> str:
    import cv2

    b, g, r = cv2.cvtColor(np.uint8([[np.clip(lab, 0, 255)]]), cv2.COLOR_LAB2BGR)[0, 0]
    return f"#{r:02x}{g:02x}{b:02x}"


def summary(looks: dict[tuple[int, str, str, str], list[tuple[float, np.ndarray]]]) -> list[dict]:
    """(team, role, track, part) -> (height in pixels, colour), as one entry per team with its keeper's kit."""
    kits: dict[tuple[int, str, str], np.ndarray] = {}
    for team, role, part in ((t, r, p) for t in (0, 1) for r in ("player", "keeper") for p in PARTS):
        each = [(np.median([h for h, _ in v]), np.median([c for _, c in v], axis=0))
                for (k, r, _, p), v in looks.items() if (k, r, p) == (team, role, part) and len(v) >= MIN_LOOKS]
        each.sort(key=lambda e: -e[0])
        if each:
            kits[(team, role, part)] = np.median([c for _, c in each[:NEAREST]], axis=0)
    # A dark afternoon darkens every kit alike, so the brightest cloth is taken to be near white or bright.
    lift = min(MAX_LIFT, max(1.0, 225 / max((c[0] for c in kits.values()), default=225)))

    def kit(team: int, role: str) -> dict:
        found = {part: kits.get((team, role, part)) for part in PARTS}
        return {part: None if c is None else to_hex(c * [lift, 1, 1]) for part, c in found.items()}

    return [{"team": team, **kit(team, "player"), "keeper": kit(team, "keeper")} for team in (0, 1)]


def closest(rows: list[dict]) -> list[dict]:
    """LOOKS rows of one player, spread over the closest quarter of theirs."""
    near = sorted(rows, key=lambda r: float(r["y1"]) - float(r["y2"]))[:max(LOOKS, len(rows) // 4)]
    near.sort(key=lambda r: int(r["frame"]))
    return near[::max(1, len(near) // LOOKS)][:LOOKS]


def read_kits(video: Path, rows: list[dict]) -> list[dict]:
    import cv2

    tracks = defaultdict(list)
    for r in rows:
        if r["team"] in ("0", "1") and r["role"] in ("player", "keeper"):
            tracks[r["track"]].append(r)
    frames = defaultdict(list)
    for theirs in tracks.values():
        for r in closest(theirs):
            frames[int(r["frame"])].append(r)
    looks: dict[tuple[int, str, str, str], list[tuple[float, np.ndarray]]] = defaultdict(list)
    capture = cv2.VideoCapture(str(video))
    for n in range(max(frames, default=-1) + 1):
        if not capture.grab():
            break
        if n not in frames:
            continue
        ok, frame = capture.retrieve()
        for r in frames[n] if ok else []:
            for part in PARTS:
                c = part_colour(frame, [r[k] for k in ("x1", "y1", "x2", "y2")], part)
                if c is not None:
                    looks[(int(r["team"]), r["role"], r["track"], part)].append((float(r["y2"]) - float(r["y1"]), c))
    capture.release()
    return summary(looks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--tracks", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    if not report.get("replay"):
        parser.error("the report has no replay")
    report["replay"]["kits"] = read_kits(args.video, list(csv.DictReader(args.tracks.open(encoding="utf-8"))))
    args.report.write_text(json.dumps(report), encoding="utf-8")
    for kit in report["replay"]["kits"]:
        print(kit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
