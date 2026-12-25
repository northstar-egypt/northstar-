"use client";

/**
 * The match video with the analysis drawn on the grass: a ring under every tracked player, and once
 * a pass is marked, the paths, speeds and distances of the people in it. Everything is placed from
 * pitch metres through the clip's own camera (`view`, ml/vision/pitch.py picture_grid), so a ring
 * lies flat in perspective. A player the camera lost has no ring: it is never guessed.
 *
 * The parent owns the time and what is marked (video-moment.tsx). This only draws, and says which
 * player was clicked.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReplayTrack, VideoView } from "@/lib/types";

export type Spot = { t: number; track: number; team: number; x: number; y: number };
type Point = [number, number];

export const ATTACK = "#ff2d3a";
export const DEFEND = "#ffffff";
const TALL = 1.8; // metres, to find a player's body above their feet

/** Where a track was at a time, between its two nearest samples. Null when it was not seen. */
export function at(track: ReplayTrack, t: number, step: number): Point | null {
  const i = t / step - track.start;
  const a = track.xy[Math.floor(i + 1e-6)];
  const b = track.xy[Math.ceil(i - 1e-6)];
  if (!a || !b) return null;
  const f = Math.max(0, i - Math.floor(i + 1e-6));
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
}

/** Speed at a moment, km/h, over one second around it: the same measure the answer uses. */
export function speedAt(track: ReplayTrack, t: number, step: number): number | null {
  const a = at(track, t - 0.4, step);
  const b = at(track, t + 0.6, step);
  return a && b ? Math.hypot(b[0] - a[0], b[1] - a[1]) * 3.6 : null;
}

/** Pitch metres to pixels of the picture. */
function projector(view: VideoView) {
  const [x0, dx, nx] = view.x;
  const [y0, dy, ny] = view.y;
  return (x: number, y: number): Point | null => {
    const fx = (x - x0) / dx;
    const fy = (y - y0) / dy;
    const i = Math.min(nx - 2, Math.max(0, Math.floor(fx)));
    const j = Math.min(ny - 2, Math.max(0, Math.floor(fy)));
    const [a, b, c, d] = [view.pixels[j * nx + i], view.pixels[j * nx + i + 1], view.pixels[(j + 1) * nx + i], view.pixels[(j + 1) * nx + i + 1]];
    if (!a || !b || !c || !d) return null;
    const [u, v] = [fx - i, fy - j];
    return [0, 1].map((k) => (a[k] * (1 - u) + b[k] * u) * (1 - v) + (c[k] * (1 - u) + d[k] * u) * v) as Point;
  };
}

export function VideoStage({
  src, view, tracks, step, t, videoRef, kick, arrival, defender, presser, metres, tops, caption, whole, onPick, onFail, label,
}: {
  src: string;
  view: VideoView;
  tracks: ReplayTrack[];
  step: number;
  t: number;
  videoRef: React.RefObject<HTMLVideoElement>;
  kick: Spot | null;
  arrival: Spot | null;
  /** Who chased the receiver, and who was closest to the passer, once that is known. */
  defender?: number;
  presser?: number;
  metres?: number;
  /** Top speeds of the receiver and the defender, shown once the ball has arrived. */
  tops?: [number, number];
  caption: string | null;
  /** Show the whole pitch instead of following the play. */
  whole: boolean;
  /** The clicked player, or null for a click on nobody. Absent when nothing is being marked. */
  onPick?: (track: ReplayTrack | null) => void;
  onFail: () => void;
  label: (track: number) => string;
}) {
  const [W, H] = view.frame;
  const box = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(1000);
  const [hover, setHover] = useState<number | null>(null);
  const place = useMemo(() => projector(view), [view]);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([e]) => setWidth(e.contentRect.width || 1000));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  // Where the play is: the middle of all the outfield players, smoothed over four seconds, so the
  // picture glides and gives the same view for the same moment however one got there.
  const play = useMemo(() => {
    const first = Math.min(...tracks.map((r) => r.start));
    const last = Math.max(...tracks.map((r) => r.start + r.xy.length));
    const raw: (Point | null)[] = [];
    for (let k = first; k < last; k += 1) {
      const seen = tracks.filter((r) => r.role === "player").map((r) => r.xy[k - r.start]).filter((p): p is Point => !!p);
      raw.push(seen.length ? [seen.reduce((s, p) => s + p[0], 0) / seen.length, seen.reduce((s, p) => s + p[1], 0) / seen.length] : null);
    }
    const half = Math.round(2 / step);
    const smooth = raw.map((_, k) => {
      const near = raw.slice(Math.max(0, k - half), k + half + 1).filter((p): p is Point => !!p);
      return near.length ? ([near.reduce((s, p) => s + p[0], 0) / near.length, near.reduce((s, p) => s + p[1], 0) / near.length] as Point) : null;
    });
    return { track: -1, team: -1, role: "player", start: first, xy: smooth } as ReplayTrack;
  }, [tracks, step]);

  // The part of the picture shown, in its own pixels.
  const middle = place(52.5, 34) ?? [W / 2, H / 2];
  let cw = W;
  let ch = H;
  let look: Point = [W / 2, H / 2];
  if (!whole) {
    let target = at(play, t, step) ?? [52.5, 34];
    let tight = Math.min(W, H * (16 / 9));
    if (kick && arrival) {
      const go = Math.min(1, Math.max(0, (t - kick.t) / Math.max(0.2, arrival.t - kick.t)));
      const ease = go * go * (3 - 2 * go);
      target = [kick.x + (arrival.x - kick.x) * ease, kick.y + (arrival.y - kick.y) * ease];
      const [a, b] = [place(kick.x, kick.y), place(arrival.x, arrival.y)];
      const apart = a && b ? Math.hypot(a[0] - b[0], a[1] - b[1]) : 0;
      tight = Math.min(tight, Math.max(W * 0.24, apart * 1.6));
    }
    look = place(target[0], target[1]) ?? middle;
    cw = tight;
    ch = (tight * 9) / 16;
  }
  const left = Math.min(W - cw, Math.max(0, look[0] - cw / 2));
  const top = Math.min(H - ch, Math.max(0, look[1] - ch * 0.58));
  const px = cw / width; // picture pixels in one screen pixel, so text and lines keep their size

  const now = useMemo(
    () => tracks.flatMap((track) => {
      const p = at(track, t, step);
      const foot = p && place(p[0], p[1]);
      const side = p && place(p[0] + 1, p[1]);
      if (!p || !foot || !side) return [];
      return [{ track, p, foot, scale: Math.hypot(side[0] - foot[0], side[1] - foot[1]) }];
    }),
    [tracks, t, step, place],
  );

  const ring = (p: Point, r: number) => {
    const out: string[] = [];
    for (let k = 0; k < 28; k += 1) {
      const q = place(p[0] + r * Math.cos((k / 14) * Math.PI), p[1] + r * Math.sin((k / 14) * Math.PI));
      if (q) out.push(`${q[0].toFixed(1)},${q[1].toFixed(1)}`);
    }
    return out.join(" ");
  };
  const path = (n: number, from: number, to: number) => {
    const track = tracks.find((r) => r.track === n);
    const out: string[] = [];
    if (!track) return "";
    for (let s = from; s < to + step; s += step) {
      const p = at(track, Math.min(s, to), step);
      const q = p && place(p[0], p[1]);
      if (q) out.push(`${q[0].toFixed(1)},${q[1].toFixed(1)}`);
    }
    return out.join(" ");
  };

  const nearest = (e: React.MouseEvent<SVGSVGElement>) => {
    const matrix = svg.current?.getScreenCTM();
    if (!matrix) return null;
    const c = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse());
    let best: ReplayTrack | null = null;
    let reach = Infinity;
    for (const { track, foot, scale } of now) {
      if (kick && !arrival && (track.team !== kick.team || track.track === kick.track)) continue;
      const up = Math.min(TALL * scale, Math.max(0, foot[1] - c.y));
      const far = Math.hypot(c.x - foot[0], c.y - (foot[1] - up));
      if (far < reach && far <= Math.max(0.9 * scale, 16 * px)) {
        reach = far;
        best = track;
      }
    }
    return best;
  };

  const marked = !!(kick && arrival);
  const cast = new Map<number, string>();
  if (kick) cast.set(kick.track, ATTACK);
  if (presser !== undefined) cast.set(presser, DEFEND);
  if (defender !== undefined) cast.set(defender, DEFEND);
  if (arrival) cast.set(arrival.track, ATTACK);
  const speaks = new Set(marked ? [arrival.track, defender] : []);
  const running = marked && t >= kick.t - 0.05;
  const until = marked ? Math.min(t, arrival.t + 1) : 0;
  const kicked = kick && place(kick.x, kick.y);
  const pressing = marked && presser !== undefined && metres !== undefined && Math.abs(t - kick.t) < 0.45
    ? now.find((n) => n.track.track === presser) : undefined;
  const flown = marked ? Math.min(1, Math.max(0, (t - kick.t) / Math.max(0.2, arrival.t - kick.t))) : 0;
  const tip = marked && flown > 0 ? place(kick.x + (arrival.x - kick.x) * flown, kick.y + (arrival.y - kick.y) * flown) : null;

  const tag = (key: string, x: number, y: number, text: string, colour: string) => {
    const wide = (text.length * 7.6 + 14) * px;
    return (
      <g key={key} transform={`translate(${x},${y})`} pointerEvents="none">
        <rect x={-wide / 2} y={-22 * px} width={wide} height={22 * px} fill="#0a0a0b" fillOpacity={0.88} />
        <rect x={-wide / 2} y={-2 * px} width={wide} height={3 * px} fill={colour} />
        <text y={-7 * px} textAnchor="middle" fontSize={14 * px} fontWeight={700} fill="#ffffff">{text}</text>
      </g>
    );
  };

  return (
    <div ref={box} className="relative w-full overflow-hidden bg-black" style={{ aspectRatio: `${cw} / ${ch}` }}>
      <div
        className="absolute left-0 top-0 origin-top-left"
        style={{ width: `${(W / cw) * 100}%`, height: `${(H / ch) * 100}%`, transform: `translate(${(-left / W) * 100}%, ${(-top / H) * 100}%)` }}
      >
        <video
          ref={videoRef} src={src} muted playsInline preload="auto" onError={onFail}
          className="absolute inset-0 h-full w-full object-fill" aria-hidden tabIndex={-1}
        />
        <svg
          ref={svg} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
          aria-label="Match video. Click the player who kicks the pass, then the teammate who gets it."
          className="absolute inset-0 h-full w-full touch-manipulation"
          style={{ cursor: onPick ? (hover === null ? "crosshair" : "pointer") : "default" }}
          onClick={(e) => onPick?.(nearest(e))}
          onPointerMove={(e) => onPick && setHover(nearest(e)?.track ?? null)}
          onPointerLeave={() => setHover(null)}
        >
          {running && arrival ? (
            <g fill="none" strokeLinecap="round" strokeLinejoin="round" pointerEvents="none">
              {[defender, arrival.track].map((n, k) => n === undefined ? null : (
                <g key={n}>
                  <polyline points={path(n, kick.t, until)} stroke="#000000" strokeOpacity={0.45} strokeWidth={8 * px} />
                  <polyline points={path(n, kick.t, until)} stroke={k ? ATTACK : DEFEND} strokeOpacity={0.95} strokeWidth={4 * px} />
                </g>
              ))}
              {kicked && tip ? (
                <line x1={kicked[0]} y1={kicked[1]} x2={tip[0]} y2={tip[1]} stroke="#ffffff" strokeOpacity={0.75} strokeWidth={2 * px} strokeDasharray={`${8 * px} ${7 * px}`} />
              ) : null}
            </g>
          ) : null}

          {now.map(({ track, p }) => {
            const colour = cast.get(track.track);
            const open = !kick || (!arrival && track.team === kick.team);
            const lit = colour ?? (hover === track.track ? ATTACK : "#ffffff");
            if (marked && !colour) return null;
            return (
              <polygon
                key={track.track} points={ring(p, colour ? 1 : 0.75)} pointerEvents="none"
                fill={lit} fillOpacity={colour ? 0.28 : hover === track.track ? 0.35 : 0.06}
                stroke={lit} strokeOpacity={colour || hover === track.track ? 1 : open ? 0.75 : 0.25}
                strokeWidth={(colour || hover === track.track ? 3 : 1.5) * px}
              />
            );
          })}

          {pressing && kicked ? (
            <g pointerEvents="none">
              <line x1={kicked[0]} y1={kicked[1]} x2={pressing.foot[0]} y2={pressing.foot[1]} stroke="#ffffff" strokeWidth={3 * px} />
              {tag("press", (kicked[0] + pressing.foot[0]) / 2, Math.max(kicked[1], pressing.foot[1]) + 34 * px, `${metres!.toFixed(1)} m`, DEFEND)}
            </g>
          ) : null}
          {running ? now.filter((n) => speaks.has(n.track.track)).map(({ track, foot, scale }) => {
            // Two people side by side would cover each other's number, so the defender's is lower.
            const attacks = track.track === arrival!.track;
            const over = tops && t >= arrival!.t - 0.05;
            const v = over ? tops[attacks ? 0 : 1] : speedAt(track, t, step);
            const y = attacks ? foot[1] - TALL * scale - 10 * px : foot[1] + 34 * px;
            return v === null ? null : tag(`v${track.track}`, foot[0], y, `${over ? "Top " : ""}${Math.round(v)} km/h`, attacks ? ATTACK : DEFEND);
          }) : null}
          {!marked && hover !== null ? now.filter((n) => n.track.track === hover).map(({ foot, scale }) =>
            tag("hover", foot[0], foot[1] - TALL * scale - 10 * px, label(hover), ATTACK)) : null}
        </svg>
      </div>
      {caption ? (
        <div className="pointer-events-none absolute bottom-0 start-0 border-s-4 border-brand-500 bg-black/85 px-4 py-2 text-base font-semibold text-white sm:text-xl">
          {caption}
        </div>
      ) : null}
    </div>
  );
}
