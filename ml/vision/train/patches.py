"""Training pictures for the ball model: 320x320 px pieces cut out of the clips.

    python -m ml.vision.train.patches marks --marks marks.csv --clips CLIPS --out my_marks.csv
    python -m ml.vision.train.patches cut --list kit/patches_round7.csv --list my_marks.csv \\
        --clips CLIPS --out patches

`marks` turns clicked balls (clip, frame, x, y; the ball marker's marks.csv works as it is) into a
list of places to cut, three around every ball. `cut` cuts the places in one or more lists out of the
clips, into a folder that fit.py trains on. A list is a small CSV, one row per picture:

    clip, frame   which video (CLIPS/<clip>.mp4) and which frame
    x0, y0        top left corner of the 320x320 piece
    ball_x, ball_y  the ball in frame pixels, empty when there is none in the piece
    kind          where the picture came from, for reading only
    split         train, or val (only used to pick the best epoch)

Frames kept for grading are refused (HELD_OUT): a model graded on frames it trained on looks
better than it is. Pictures and lists come from match video and stay outside the repository.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

import numpy as np

SIZE = 320
EDGE = 16  # px a marked ball stays away from the edge of its piece
FIELDS = ["clip", "frame", "x0", "y0", "ball_x", "ball_y", "kind", "split"]

# Never trained on: clip -> frames (first, last) that grade the model. None means to the end.
HELD_OUT: dict[str, tuple[int, int | None]] = {
    "118578": (0, 1749), "132877": (0, 1749),      # hard balls and passes, first 70 seconds
    "117092": (3120, None), "132831": (2750, None),  # the two new cameras, later part
    "SNGS-134": (0, None), "SNGS-147": (0, None), "SNGS-150": (0, None),  # TV pictures
}
HELD_OUT_MATCH_HALVES = ("132877_2nd",)  # the whole second half is the final test


def held_out(clip: str, frame: int) -> bool:
    if clip.startswith(HELD_OUT_MATCH_HALVES):
        return True
    if clip not in HELD_OUT:
        return False
    first, last = HELD_OUT[clip]
    return frame >= first and (last is None or frame <= last)


def refuse_held_out(rows: list[dict]) -> None:
    bad = sorted({r["clip"] for r in rows if held_out(r["clip"], int(r["frame"]))})
    if bad:
        n = sum(held_out(r["clip"], int(r["frame"])) for r in rows)
        raise SystemExit(f"{n} rows are on frames kept for grading, in {', '.join(bad)}. "
                         "Take them out: see HELD_OUT in ml/vision/train/patches.py.")


def read_list(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows or set(FIELDS) - set(rows[0]):
        raise SystemExit(f"{path} is not a patch list: it needs the columns {', '.join(FIELDS)}")
    if {r["split"] for r in rows} - {"train", "val"}:
        raise SystemExit(f"{path}: split must be train or val")
    return rows


def rows_from_marks(marks: list[dict], sizes: dict[str, tuple[int, int]], per_ball: int = 3, seed: int = 7) -> list[dict]:
    """`per_ball` pieces around every marked ball, the ball at a different place in each.
    The last 20% of each clip's balls, in time, are val: neighbouring frames look alike, so a
    random split would put near copies on both sides."""
    rng = random.Random(seed)
    balls = [m for m in marks if m.get("status", "ball") == "ball"]
    out = []
    for clip in sorted({m["clip"] for m in balls}):
        width, height = sizes[clip]
        mine = sorted((m for m in balls if m["clip"] == clip), key=lambda m: int(m["frame"]))
        cut = np.quantile([int(m["frame"]) for m in mine], 0.8) if len(mine) >= 5 else np.inf
        for m in mine:
            x, y, frame = float(m["x"]), float(m["y"]), int(m["frame"])
            for _ in range(per_ball):
                x0 = int(np.clip(x - rng.uniform(EDGE, SIZE - EDGE), 0, width - SIZE))
                y0 = int(np.clip(y - rng.uniform(EDGE, SIZE - EDGE), 0, height - SIZE))
                out.append({"clip": clip, "frame": frame, "x0": x0, "y0": y0, "ball_x": x, "ball_y": y,
                            "kind": "mark", "split": "val" if frame >= cut else "train"})
    return out


def _open(clips: Path, clip: str):
    import cv2

    path = clips / f"{clip}.mp4"
    cap = cv2.VideoCapture(str(path))
    if not path.exists() or not cap.isOpened():
        raise SystemExit(f"cannot open {path}")
    return cap


def cut(rows: list[dict], clips: Path, out: Path) -> None:
    """Writes images.npy, balls.npy and val.npy, in the order of `rows`. The images are written
    straight to disk: round 7's take 3.5 GB, more than many PCs have free in memory."""
    out.mkdir(parents=True, exist_ok=True)
    images = np.lib.format.open_memmap(out / "images.npy", "w+", np.uint8, (len(rows), SIZE, SIZE, 3))
    balls = np.full((len(rows), 2), -1, np.float32)
    for i, r in enumerate(rows):
        if r["ball_x"] not in ("", None):
            balls[i] = float(r["ball_x"]) - int(r["x0"]), float(r["ball_y"]) - int(r["y0"])
    for clip in sorted({r["clip"] for r in rows}):
        wanted: dict[int, list[int]] = {}
        for i, r in enumerate(rows):
            if r["clip"] == clip:
                wanted.setdefault(int(r["frame"]), []).append(i)
        cap = _open(clips, clip)
        for f in range(max(wanted) + 1):
            if not cap.grab():
                raise SystemExit(f"{clip}.mp4 ends at frame {f}, but frame {max(wanted)} is needed. "
                                 "The download may be cut short.")
            if f in wanted:
                frame = cap.retrieve()[1]
                for i in wanted[f]:
                    x0, y0 = int(rows[i]["x0"]), int(rows[i]["y0"])
                    piece = frame[y0:y0 + SIZE, x0:x0 + SIZE]
                    if piece.shape != (SIZE, SIZE, 3):
                        raise SystemExit(f"{clip} frame {f}: the piece at {x0}, {y0} is outside the picture")
                    images[i] = piece
        cap.release()
        print(f"{clip}: {sum(map(len, wanted.values()))} pictures", flush=True)
    images.flush()
    np.save(out / "balls.npy", balls)
    np.save(out / "val.npy", np.array([r["split"] == "val" for r in rows]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("marks", help="clicked balls to a patch list")
    a.add_argument("--marks", required=True, type=Path)
    a.add_argument("--clips", required=True, type=Path)
    a.add_argument("--out", required=True, type=Path)
    b = sub.add_parser("cut", help="patch lists to a folder of pictures")
    b.add_argument("--list", required=True, type=Path, action="append", dest="lists")
    b.add_argument("--clips", required=True, type=Path)
    b.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.command == "marks":
        with args.marks.open(encoding="utf-8-sig") as handle:
            marks = list(csv.DictReader(handle))
        refuse_held_out(marks)
        sizes = {}
        for clip in {m["clip"] for m in marks}:
            cap = _open(args.clips, clip)
            sizes[clip] = (int(cap.get(3)), int(cap.get(4)))
        rows = rows_from_marks(marks, sizes)
        with args.out.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{len(rows)} pictures around {len(rows) // 3} balls -> {args.out}")
    else:
        rows = [r for path in args.lists for r in read_list(path)]
        refuse_held_out(rows)
        cut(rows, args.clips, args.out)
        print(f"{len(rows)} pictures, {sum(r['ball_x'] != '' for r in rows)} with a ball -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
