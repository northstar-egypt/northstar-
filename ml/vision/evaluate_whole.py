"""Tracker accuracy over whole clips, minute by minute, and why it fails. Measures, never tunes.

    python -m ml.vision.evaluate_whole score  --clip ID TRUTH.txt TRACKS.csv ... --out ml/vision/whole_clips.json
    python -m ml.vision.evaluate_whole sample --clip ID TRUTH.txt TRACKS.csv ... --out-dir DIR [--video ID CLIP.mp4 ...]
    python -m ml.vision.evaluate_whole count  --sheet DIR/errors.csv --results ml/vision/whole_clips.json

`--clip` and `--video` are repeated, one per clip. TRACKS.csv is track.py's output over the whole
clip. `score` writes totals only. `sample` draws errors at random from all clips pooled, so a clip
with more errors gets more rows; a person then writes one cause per row in errors.csv. The sheet
and the frame crops show real people, so DIR must be outside the repository. `count` adds the
cause totals to the results file, which ml/figure_tracker.py draws.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections.abc import Sequence
from pathlib import Path

from ml.vision import evaluate as E

REPO = Path(__file__).resolve().parents[2]
CAUSES = ("bunched", "far_touchline", "referee_or_staff", "shadow_or_floodlight", "other")
KINDS = ("missed", "false", "switch")
SHEET = ["n", "clip", "minute", "frame", "seconds", "kind", "player", "track", "previous_track",
         "x1", "y1", "x2", "y2", "marked_official", "seed", "cause", "note"]


def _records(truth_path: str, tracks_path: str) -> list[dict]:
    return E.match(E.read_truth(truth_path), E.read_tracks(tracks_path), E.searched_frames(tracks_path))


def score_clips(clips: Sequence[Sequence[str]], fps: float = 25.0) -> dict:
    out: dict = {"fps": fps, "clips": {}, "causes": None}
    for clip, truth, tracks in clips:
        records = _records(truth, tracks)
        whole = E.score(records)
        errs = E.errors(records)
        whole["missed"] = sum(e["kind"] == "missed" for e in errs)
        whole["false_boxes"] = sum(e["kind"] == "false" for e in errs)
        out["clips"][clip] = {"minutes": E.per_minute(records, fps), "whole": whole}
    return out


def markdown(results: dict) -> str:
    lines = ["| clip | minute | frames | player boxes | recall | precision | ID switches | MOTA | IDF1 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for clip, data in results["clips"].items():
        for row in [*data["minutes"], {**data["whole"], "minute": "whole"}]:
            lines.append(f"| {clip} | {row['minute']} | {row['frames']} | {row['true_boxes']} | "
                         f"{row['recall']:.3f} | {row['precision']:.3f} | {row['id_switches']} | "
                         f"{row['mota']:.3f} | {row['idf1']:.3f} |")
    return "\n".join(lines)


def _official_boxes(tracks_path: str) -> dict[int, list]:
    """Boxes track.py marked official, which the score leaves out."""
    out: dict[int, list] = {}
    with open(tracks_path, encoding="utf-8") as handle:
        for r in csv.DictReader(handle):
            if r.get("role") == "official":
                out.setdefault(int(r["frame"]), []).append([float(r[k]) for k in ("x1", "y1", "x2", "y2")])
    return out


def sample_errors(clips: Sequence[Sequence[str]], size: int = 100, seed: int = 0,
                  fps: float = 25.0) -> list[dict]:
    """`size` errors at random from all clips together, as rows of the labelling sheet."""
    import numpy as np

    pool = []
    for clip, truth, tracks in clips:
        officials = _official_boxes(tracks)
        for e in E.errors(_records(truth, tracks)):
            # A missed player we did see but called an official: the role rule, not the detector.
            boxes = officials.get(e["frame"], [])
            marked = bool(e["kind"] == "missed" and boxes and
                          E.iou(np.array([e["box"]]), np.array(boxes)).max() >= 0.5)
            pool.append({**e, "clip": clip, "marked_official": "yes" if marked else ""})
    picked = random.Random(seed).sample(pool, min(size, len(pool)))
    picked.sort(key=lambda e: (e["clip"], e["frame"]))
    rows = []
    for n, e in enumerate(picked, 1):
        x1, y1, x2, y2 = (round(v, 1) for v in e["box"])
        rows.append({"n": n, "clip": e["clip"], "minute": E.minute_of(e["frame"], fps) + 1,
                     "frame": e["frame"], "seconds": round(e["frame"] / fps, 2), "kind": e["kind"],
                     "player": e["player"], "track": e["track"], "previous_track": e["previous_track"],
                     "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                     "marked_official": e["marked_official"], "seed": seed, "cause": "", "note": ""})
    return rows


def write_crops(rows: Sequence[dict], videos: dict[str, str], out_dir: Path, pad: int = 150) -> int:
    """One picture per row: the frame around the error, with its box drawn."""
    import cv2

    written = 0
    for clip, video in videos.items():
        cap = cv2.VideoCapture(video)
        wanted: dict[int, list[dict]] = {}
        for r in rows:
            if str(r["clip"]) == clip:
                wanted.setdefault(int(r["frame"]), []).append(r)
        frame_no = 0
        while wanted and cap.grab():  # read in order: seeking is not frame exact in every codec
            if frame_no in wanted:
                ok, frame = cap.retrieve()
                for r in wanted.pop(frame_no) if ok else []:
                    x1, y1, x2, y2 = (int(float(r[k])) for k in ("x1", "y1", "x2", "y2"))
                    image = frame.copy()
                    cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 255), 1)
                    crop = image[max(y1 - pad, 0):y2 + pad, max(x1 - pad, 0):x2 + pad]
                    crop = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
                    written += bool(cv2.imwrite(str(out_dir / f"{int(r['n']):03d}_{clip}_{r['kind']}.jpg"), crop))
            frame_no += 1
        cap.release()
    return written


def count_causes(rows: Sequence[dict]) -> dict:
    """Cause totals by kind of error. Every row needs a known cause: a half-labelled sheet is
    refused, so a count can never be published from part of the sample."""
    bad = [r["n"] for r in rows if r["cause"].strip() not in CAUSES]
    if bad:
        raise ValueError(f"rows without a known cause ({', '.join(CAUSES)}): {', '.join(map(str, bad))}")
    counts = {c: {k: 0 for k in KINDS} for c in CAUSES}
    for r in rows:
        counts[r["cause"].strip()][r["kind"]] += 1
    return {"sample_size": len(rows), "seed": int(rows[0]["seed"]) if rows else None, "counts": counts}


def _outside_repo(path: Path) -> Path:
    if path.resolve().is_relative_to(REPO):
        raise SystemExit(f"{path} is inside the repository; frames and labels of real people stay outside it")
    return path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("score")
    s.add_argument("--out", type=Path, required=True)
    a = sub.add_parser("sample")
    a.add_argument("--out-dir", type=Path, required=True)
    a.add_argument("--size", type=int, default=100)
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--video", nargs=2, action="append", default=[], metavar=("ID", "PATH"))
    for p in (s, a):
        p.add_argument("--clip", nargs=3, action="append", required=True, metavar=("ID", "TRUTH", "TRACKS"))
    c = sub.add_parser("count")
    c.add_argument("--sheet", type=Path, required=True)
    c.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "score":
        results = score_clips(args.clip)
        args.out.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(markdown(results))
    elif args.command == "sample":
        out_dir = _outside_repo(args.out_dir)
        sheet = out_dir / "errors.csv"
        if sheet.exists():
            raise SystemExit(f"{sheet} exists; it may hold your labels, so it is not overwritten")
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = sample_errors(args.clip, args.size, args.seed)
        with sheet.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=SHEET)
            writer.writeheader()
            writer.writerows(rows)
        crops = write_crops(rows, dict(args.video), out_dir)
        print(f"{len(rows)} errors in {sheet}, {crops} crops")
    else:
        results = json.loads(args.results.read_text(encoding="utf-8"))
        # utf-8-sig: a sheet saved from Excel starts with a byte order mark.
        with args.sheet.open(encoding="utf-8-sig", newline="") as handle:
            causes = count_causes(list(csv.DictReader(handle)))
        causes["errors_total"] = sum(
            d["whole"]["missed"] + d["whole"]["false_boxes"] + d["whole"]["id_switches"]
            for d in results["clips"].values())
        results["causes"] = causes
        args.results.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8", newline="\n")
        for cause, by_kind in causes["counts"].items():
            print(f"{cause}: {sum(by_kind.values())} of {causes['sample_size']} {by_kind}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
