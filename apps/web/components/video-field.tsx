"use client";

/** The coloured ground under a flat pitch: a canvas that fills the box its SVG pitch is drawn over. */

import { useEffect, useRef } from "react";
import { ground, paint, rgb, smooth, type Field } from "@/lib/field";

const PX = 6; // canvas pixels per metre
const step = (from: number, to: number, x: number) => {
  const k = Math.min(1, Math.max(0, (x - from) / (to - from)));
  return k * k * (3 - 2 * k);
};

/** Who owns the space: each team's ground in its colour, darker where it is close, with a bright line between them. */
export function OwnersField({ field, length, width, colours }: { field: Field; length: number; width: number; colours: (team: number) => string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const [a, b] = [ground(colours(0)), ground(colours(1))];
    if (canvas.current) paint(canvas.current, field, length, 0.5, (v, away) => {
      const c = v > 0.5 ? a : b;
      const line = 1 - step(0.06, 0.24, away);
      const k = 0.42 + 0.2 * step(0.1, 0.9, Math.abs(2 * v - 1)) + 0.3 * (1 - step(0, 1.3, away));
      return [c[0] * k + (255 - c[0] * k) * line, c[1] * k + (255 - c[1] * k) * line, c[2] * k + (255 - c[2] * k) * line, 1];
    });
  }, [field, length, colours]);
  return <canvas ref={canvas} aria-hidden width={Math.round(length * PX)} height={Math.round(width * PX)} className="absolute inset-0 h-full w-full" />;
}

/** Where the time was spent: from dark, through the team's colour, to white where it was most. */
export function HeatField({ grid, length, width, tint }: { grid: number[][]; length: number; width: number; tint: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!canvas.current || !grid.length) return;
    const field = smooth(grid.flat(), grid[0].length, grid.length);
    const peak = Math.max(1e-6, field.v.reduce((m, v) => Math.max(m, v), 0));
    const c = rgb(tint);
    paint(canvas.current, field, length, 0, (v) => {
      const heat = Math.sqrt(v / peak); // so places visited now and then still show
      const white = 0.75 * step(0.78, 1, heat);
      return [c[0] + (255 - c[0]) * white, c[1] + (255 - c[1]) * white, c[2] + (255 - c[2]) * white, 0.92 * step(0.12, 0.95, heat)];
    });
  }, [grid, length, tint]);
  return <canvas ref={canvas} aria-hidden width={Math.round(length * PX)} height={Math.round(width * PX)} className="absolute inset-0 h-full w-full" />;
}
