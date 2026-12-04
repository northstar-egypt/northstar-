"""The policy simulation figure: future professionals found by each pipeline, as height matters more.

    python -m ml.run_policy_sim --json policy.json      # the reported run (about 10 minutes)
    python -m ml.figure_policy_sim policy.json          # writes docs/figures/policy-simulation.svg

One line per pipeline: the mean over the reported seeds of future professionals still at an
academy after the review and seen by a scout, at each height weight w (ml/simulation/policy.py).
w = 0 is the generator's own world, where height plays no part in who makes it.
"""

from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from html import escape
from pathlib import Path

DEFAULT_OUT = Path("docs/figures/policy-simulation.svg")
LINES = (
    # pipeline, label, colour, dashed
    ("oracle", "Oracle (knows the future)", "#9aa0a6", True),
    ("NorthStar", "NorthStar: pathway scouting and release", "#1a73e8", False),
    ("pathway scouting, today's release", "Pathway scouting, today's release", "#7baaf7", False),
    ("today's scouting, pathway release", "Nearest-first scouting, pathway release", "#e8a33d", False),
    ("today", "Today: nearest first, release the smallest", "#d93025", False),
    ("random", "Random", "#5f6368", True),
)
W, H = 840, 420
LEFT, RIGHT, TOP, BOTTOM = 60, 330, 40, 50


def draw(data: dict[str, list[dict]]) -> str:
    weights = sorted(data, key=float)
    means = {name: [st.fmean(r["found"][name] for r in data[w]) for w in weights] for name, *_ in LINES}
    seeds = len(data[weights[0]])
    top = max(max(v) for v in means.values())
    ymax = (int(top / 20) + 1) * 20
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    span = float(weights[-1]) - float(weights[0]) or 1.0

    def x(i):
        return LEFT + pw * (float(weights[i]) - float(weights[0])) / span

    def y(v):
        return TOP + ph * (1 - v / ymax)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="sans-serif" font-size="12">',
           f'<rect width="{W}" height="{H}" fill="#fff"/>',
           f'<text x="{LEFT}" y="22" font-size="14" font-weight="bold">Future professionals kept and seen by a scout '
           f'(mean of {seeds} seeds)</text>']
    for v in range(0, ymax + 1, 20):
        out.append(f'<line x1="{LEFT}" x2="{LEFT + pw}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#eee"/>')
        out.append(f'<text x="{LEFT - 8}" y="{y(v) + 4:.1f}" text-anchor="end" fill="#555">{v}</text>')
    for i, w in enumerate(weights):
        out.append(f'<text x="{x(i):.1f}" y="{TOP + ph + 18}" text-anchor="middle" fill="#555">{float(w):g}</text>')
    out.append(f'<text x="{LEFT}" y="{H - 10}" fill="#333">'
               'Height weight: how much adult height decides who makes it (0 = not at all, '
               '1 = as much as football level)</text>')
    for name, _label, colour, dashed in LINES:
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(means[name]))
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        out.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.5"{dash}/>')
        for i, v in enumerate(means[name]):
            out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="3.5" fill="{colour}"/>')
    for j, (_name, label, colour, dashed) in enumerate(LINES):
        ly = TOP + 10 + j * 22
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        out.append(f'<line x1="{W - RIGHT + 20}" x2="{W - RIGHT + 44}" y1="{ly}" y2="{ly}" stroke="{colour}" stroke-width="2.5"{dash}/>')
        out.append(f'<text x="{W - RIGHT + 50}" y="{ly + 4}" fill="#333">{escape(label)}</text>')
    out.append(f'<text x="{W - RIGHT + 20}" y="{TOP + 10 + len(LINES) * 22 + 10}" fill="#777" font-size="11">'
               'Synthetic data, ml/simulation/policy.py</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="figure_policy_sim", description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path, help="the --json file from ml.run_policy_sim")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    args.out.write_text(draw(json.loads(args.results.read_text(encoding="utf-8"))), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
