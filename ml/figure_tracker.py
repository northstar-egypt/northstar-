"""Tracking figures for the thesis: scores minute by minute, and why the tracker fails.

    python -m ml.figure_tracker      # reads ml/vision/whole_clips.json, writes docs/figures/

The input holds totals only, written by ml/vision/evaluate_whole.py. Nothing here is computed
from a video, and nothing is drawn for a result that is not in the file.
"""

from __future__ import annotations

import argparse
import json
from html import escape
from pathlib import Path

DEFAULT_IN = Path("ml/vision/whole_clips.json")
DEFAULT_DIR = Path("docs/figures")
INK, MUTED, GRID = "#1f2937", "#6b7280", "#e5e7eb"
# Colour and dash together, so the clips stay apart in black and white print.
SERIES = (("#0f766e", ""), ("#b45309", "7 4"), ("#4338ca", "2 3"))
PANELS = (("recall", "Recall"), ("precision", "Precision"), ("mota", "MOTA"), ("idf1", "IDF1"),
          ("id_switches", "ID switches"))


def _text(x: float, y: float, body: str, size: int = 12, fill: str = INK, anchor: str = "start") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}">{escape(body)}</text>'


def _svg(width: int, height: int, label: str, parts: list[str]) -> str:
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" '
        f'style="max-width:{width}px" font-family="Segoe UI, Helvetica, Arial, sans-serif" '
        f'role="img" aria-label="{escape(label)}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>', *parts, "</svg>"]) + "\n"


def per_minute(results: dict) -> str:
    clips = results["clips"]
    minutes = max(row["minute"] for d in clips.values() for row in d["minutes"])
    parts = [_text(30, 30, "Tracker scores minute by minute, settings frozen", 17)]
    for i, clip in enumerate(clips):
        colour, dash = SERIES[i % len(SERIES)]
        x = 30 + i * 150
        parts.append(f'<line x1="{x}" y1="48" x2="{x + 30}" y2="48" stroke="{colour}" stroke-width="2" '
                     f'stroke-dasharray="{dash}"/>')
        parts.append(_text(x + 36, 52, f"clip {clip}"))
    for p, (key, title) in enumerate(PANELS):
        left, top = 60 + (p % 2) * 400, 90 + (p // 2) * 190
        w, h = 320, 130
        values = [row[key] for d in clips.values() for row in d["minutes"]]
        # Shares use 0 to 1, so a small change is not drawn as a large one; MOTA can be negative.
        lo = 0.0 if key == "id_switches" else min(0.0, *values)
        hi = max(max(values), 1) * 1.1 if key == "id_switches" else 1.0

        def xy(minute: int, value: float, left=left, top=top, w=w, h=h, lo=lo, hi=hi) -> tuple[float, float]:
            fx = (minute - 1) / (minutes - 1) if minutes > 1 else 0.5
            return left + fx * w, top + h - (value - lo) / (hi - lo) * h

        parts.append(_text(left, top - 10, title, 13))
        for k in range(5):
            v = lo + (hi - lo) * k / 4
            y = xy(1, v)[1]
            parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + w}" y2="{y:.1f}" stroke="{GRID}"/>')
            parts.append(_text(left - 6, y + 4, f"{v:.0f}" if key == "id_switches" else f"{v:.2f}", 10, MUTED, "end"))
        for m in range(1, minutes + 1):
            parts.append(_text(xy(m, lo)[0], top + h + 16, f"min {m}", 10, MUTED, "middle"))
        for i, data in enumerate(clips.values()):
            colour, dash = SERIES[i % len(SERIES)]
            points = [xy(row["minute"], row[key]) for row in data["minutes"]]
            line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            parts.append(f'<polyline points="{line}" fill="none" stroke="{colour}" stroke-width="2" '
                         f'stroke-dasharray="{dash}"/>')
            parts.extend(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{colour}"/>' for x, y in points)
    # A minute with few frames (the tail of a clip) is named, so it is not read as a full one.
    short = [f"clip {c} minute {r['minute']}: {r['frames']} frames"
             for c, d in clips.items() for r in d["minutes"] if r["frames"] < 300]
    if short:
        parts.append(_text(30, 668, "Short minutes: " + "; ".join(short), 11, MUTED))
    return _svg(820, 680, "Tracker scores minute by minute", parts)


def causes(data: dict) -> str:
    totals = {c: sum(k.values()) for c, k in data["counts"].items()}
    n = data["sample_size"]
    top = max(max(totals.values()), 1)
    parts = [_text(30, 30, "Why the tracker fails", 17),
             _text(30, 50, f"{n} errors drawn at random from {data['errors_total']}, each given one cause by hand.",
                   12, MUTED)]
    for i, (cause, total) in enumerate(sorted(totals.items(), key=lambda kv: -kv[1])):
        y = 80 + i * 44
        kinds = data["counts"][cause]
        width = 360 * total / top
        parts.append(_text(200, y + 14, cause.replace("_", " "), 13, INK, "end"))
        parts.append(f'<rect x="210" y="{y}" width="{width:.1f}" height="20" fill="{SERIES[0][0]}"/>')
        parts.append(_text(216 + width, y + 14, str(total), 13))
        parts.append(_text(210, y + 34, f"missed {kinds['missed']}, false {kinds['false']}, "
                                        f"switches {kinds['switch']}", 10, MUTED))
    return _svg(640, 90 + len(totals) * 44, "Causes of tracker errors", parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="figure_tracker", description=__doc__.split("\n")[0])
    parser.add_argument("--results", type=Path, default=DEFAULT_IN)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)
    if not args.results.exists():
        raise SystemExit(f"{args.results} is missing: run ml.vision.evaluate_whole score first")
    results = json.loads(args.results.read_text(encoding="utf-8"))
    figures = {"tracker-per-minute.svg": per_minute(results)}
    if results.get("causes"):
        figures["tracker-causes.svg"] = causes(results["causes"])
    else:
        print("no cause counts yet: only the per-minute figure is drawn")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, svg in figures.items():
        (args.out_dir / name).write_text(svg, encoding="utf-8", newline="\n")
        print(args.out_dir / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
