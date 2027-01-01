"use client";

/**
 * The match video with the analysis drawn on the grass: a ring under every tracked player, and once
 * an action is marked, the paths, speeds and distances of the people in it, the passes that were on, and
 * the shape of each team. Everything is placed from
 * pitch metres through the clip's own camera (`view`, ml/vision/pitch.py picture_grid), so a ring
 * lies flat in perspective. A player the camera lost has no ring: it is never guessed.
 *
 * The parent owns the time and what is marked (video-moment.tsx). This only draws, and says which
 * player was clicked.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReplayTrack, VideoKit, VideoView } from "@/lib/types";

export type Spot = { t: number; track: number; team: number; x: number; y: number };
type Point = [number, number];

/** What is drawn on the grass, in pitch metres. The video and the 3D view draw the same. */
export interface Overlay {
  /** Players to pick out besides the marked ones. */
  key: number[];
  trails: { track: number; team: number; points: Point[] }[];
  lanes: { key: string; from: Point; to: Point; on: boolean; best: boolean; label?: string }[];
  shapes: { team: number; outline: Point[]; label: string; gap?: { from: Point; to: Point; metres: number } }[];
}

export const ATTACK = "#ff2d3a";
export const DEFEND = "#ffffff";

/** The colour a team is marked in: its own shirt, lifted enough to be seen on grass. Shirts that were not
 * read, or two that look alike, get red for the team on the ball and white for the other. */
export function teamColours(kits: VideoKit[], ours: number): (team: number) => string {
  const shirts = [0, 1].map((k) => {
    const hex = kits.find((kit) => kit.team === k)?.shirt;
    if (!hex) return null;
    const rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
    const light = 0.3 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2];
    const lift = light < 110 ? (110 - light) / (255 - light) : 0;
    return rgb.map((v) => Math.round(v + (255 - v) * lift));
  });
  const [a, b] = shirts;
  if (!a || !b || Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < 90) return (team) => (team === ours ? ATTACK : DEFEND);
  return (team) => `#${(team === 0 ? a : b).map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}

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
  src, view, tracks, step, t, videoRef, first, second, overlay, speeds, presser, choices, colours, spotlight, caption, tone, whole, onPick, onFail, label,
}: {
  src: string;
  view: VideoView;
  tracks: ReplayTrack[];
  step: number;
  t: number;
  videoRef: React.RefObject<HTMLVideoElement>;
  first: Spot | null;
  second: Spot | null;
  overlay: Overlay;
  /** Players whose speed is written beside them while the action runs, with their top speed for the end. */
  speeds: { track: number; top: number }[];
  /** The nearest defender to the ball at the start, and how far. */
  presser?: { track: number; metres: number };
  /** Two players a click could have meant, numbered so the person can say which. */
  choices: number[];
  colours: (team: number) => string;
  spotlight?: number;
  caption: string | null;
  tone: "danger" | "calm";
  /** Show the whole pitch instead of following the play. */
  whole: boolean;
  /** The clicked player; both when two stand together; none for a click on nobody. Absent when nothing is being marked. */
  onPick?: (tracks: ReplayTrack[]) => void;
  onFail: () => void;
  label: (track: ReplayTrack) => string;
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
    if (first && second) {
      const go = Math.min(1, Math.max(0, (t - first.t) / Math.max(0.2, second.t - first.t)));
      const ease = go * go * (3 - 2 * go);
      target = [first.x + (second.x - first.x) * ease, first.y + (second.y - first.y) * ease];
      const [a, b] = [place(first.x, first.y), place(second.x, second.y)];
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
  const line = (points: Point[]) => points.flatMap((p) => {
    const q = place(p[0], p[1]);
    return q ? [`${q[0].toFixed(1)},${q[1].toFixed(1)}`] : [];
  }).join(" ");

  /** Who a click means: the closest player, and the next one too when they stand about as close. */
  const nearest = (e: React.MouseEvent<SVGSVGElement>): ReplayTrack[] => {
    const matrix = svg.current?.getScreenCTM();
    if (!matrix) return [];
    const c = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse());
    const near = now.map(({ track, foot, scale }) => {
      const up = Math.min(TALL * scale, Math.max(0, foot[1] - c.y));
      return { track, far: Math.hypot(c.x - foot[0], c.y - (foot[1] - up)), reach: Math.max(0.9 * scale, 16 * px), scale };
    }).filter((n) => n.far <= n.reach).sort((a, b) => a.far - b.far);
    return near.filter((n) => n.far <= near[0].far + Math.max(0.25 * n.scale, 5 * px)).slice(0, 2).map((n) => n.track);
  };

  const marked = !!(first && second);
  const cast = new Map<number, string>();
  const side = colours;
  for (const n of overlay.key) cast.set(n, side(tracks.find((r) => r.track === n)?.team ?? 1));
  if (first) cast.set(first.track, side(first.team));
  if (second) cast.set(second.track, side(second.team));
  const running = marked && t >= first.t - 0.05;
  const kicked = first && place(first.x, first.y);
  const pressing = first && presser && Math.abs(t - first.t) < 0.45 ? now.find((n) => n.track.track === presser.track) : undefined;
  const flown = marked ? Math.min(1, Math.max(0, (t - first.t) / Math.max(0.2, second.t - first.t))) : 0;
  const tip = marked && flown > 0 ? place(first.x + (second.x - first.x) * flown, first.y + (second.y - first.y) * flown) : null;
  const shown = now.find((n) => n.track.track === spotlight);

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
          aria-label="Match video. Click the player on the ball, then whoever has it next."
          className="absolute inset-0 h-full w-full touch-manipulation"
          style={{ cursor: onPick ? (hover === null ? "crosshair" : "pointer") : "default" }}
          onClick={(e) => onPick?.(nearest(e))}
          onPointerMove={(e) => onPick && setHover(nearest(e)[0]?.track ?? null)}
          onPointerLeave={() => setHover(null)}
        >
          <g pointerEvents="none">
            {overlay.shapes.map((shape) => (
              <polygon key={shape.team} points={line(shape.outline)} fill={side(shape.team)} fillOpacity={0.12} stroke={side(shape.team)} strokeOpacity={0.9} strokeWidth={2 * px} strokeLinejoin="round" />
            ))}
            {overlay.shapes.map((shape) => shape.gap ? (
              <polyline key={`gap${shape.team}`} points={line([shape.gap.from, shape.gap.to])} stroke="#ffc53d" strokeWidth={4 * px} strokeDasharray={`${3 * px} ${5 * px}`} />
            ) : null)}
            {overlay.lanes.map((lane) => (
              <polyline
                key={lane.key} points={line([lane.from, lane.to])} stroke={lane.best ? ATTACK : "#ffffff"} strokeOpacity={lane.best ? 1 : lane.on ? 0.6 : 0.22}
                strokeWidth={(lane.best ? 5 : 2.5) * px} strokeDasharray={lane.on ? undefined : `${4 * px} ${8 * px}`} strokeLinecap="round"
              />
            ))}
          </g>
          {shown ? (
            <g pointerEvents="none">
              <defs>
                <linearGradient id="spot" x1="0" x2="0" y1="0" y2="1">
                  <stop offset="0" stopColor="#ffffff" stopOpacity="0" />
                  <stop offset="1" stopColor="#ffffff" stopOpacity="0.5" />
                </linearGradient>
              </defs>
              <polygon
                points={[[-0.7, -9], [0.7, -9], [1.3, 0], [-1.3, 0]].map(([x, y]) => `${shown.foot[0] + x * shown.scale},${shown.foot[1] + y * shown.scale}`).join(" ")}
                fill="url(#spot)"
              />
            </g>
          ) : null}
          <g fill="none" strokeLinecap="round" strokeLinejoin="round" pointerEvents="none">
            {overlay.trails.map((trail) => {
              const start = trail.points[0];
              return (
                <g key={trail.track}>
                  <polyline points={line(trail.points)} stroke="#000000" strokeOpacity={0.45} strokeWidth={8 * px} />
                  <polyline points={line(trail.points)} stroke={side(trail.team)} strokeOpacity={0.95} strokeWidth={4 * px} />
                  {start ? <polygon points={ring(start, 0.9)} stroke={side(trail.team)} strokeOpacity={0.7} strokeWidth={2 * px} strokeDasharray={`${4 * px} ${4 * px}`} /> : null}
                </g>
              );
            })}
            {running && kicked && tip ? (
              <line x1={kicked[0]} y1={kicked[1]} x2={tip[0]} y2={tip[1]} stroke="#ffffff" strokeOpacity={0.75} strokeWidth={2 * px} strokeDasharray={`${8 * px} ${7 * px}`} />
            ) : null}
          </g>

          {now.map(({ track, p }) => {
            const colour = cast.get(track.track);
            const over = hover === track.track && !!onPick;
            const lit = colour ?? (over ? ATTACK : "#ffffff");
            if (marked && !colour) return null;
            return (
              <polygon
                key={track.track} points={ring(p, colour ? 1 : 0.75)} pointerEvents="none"
                fill={lit} fillOpacity={colour ? 0.28 : over ? 0.35 : 0.06}
                stroke={lit} strokeOpacity={colour || over ? 1 : 0.7}
                strokeWidth={(colour || over ? 3 : 1.5) * px}
              />
            );
          })}

          {pressing && kicked ? (
            <g pointerEvents="none">
              <line x1={kicked[0]} y1={kicked[1]} x2={pressing.foot[0]} y2={pressing.foot[1]} stroke="#ffffff" strokeWidth={3 * px} />
              {tag("press", (kicked[0] + pressing.foot[0]) / 2, Math.max(kicked[1], pressing.foot[1]) + 34 * px, `${presser!.metres.toFixed(1)} m`, side(pressing.track.team))}
            </g>
          ) : null}
          {running ? speeds.map(({ track: n, top }) => {
            // Two people side by side would cover each other's number, so the defender's is lower.
            const who = now.find((q) => q.track.track === n);
            const over = t >= second!.t - 0.05;
            const v = who && (over ? top : speedAt(who.track, t, step));
            if (!who || v === null || v === undefined) return null;
            const attacks = who.track.team === first!.team;
            const y = attacks ? who.foot[1] - TALL * who.scale - 10 * px : who.foot[1] + 34 * px;
            return tag(`v${n}`, who.foot[0], y, `${over ? "Top " : ""}${Math.round(v)} km/h`, side(who.track.team));
          }) : null}
          {overlay.lanes.map((lane) => {
            const q = lane.label ? place(lane.to[0], lane.to[1]) : null;
            const s = q && place(lane.to[0] + 1, lane.to[1]);
            return q && s ? tag(`l${lane.key}`, q[0], q[1] - TALL * Math.hypot(s[0] - q[0], s[1] - q[1]) - 10 * px, lane.label!, lane.best ? ATTACK : "#ffffff") : null;
          })}
          {overlay.shapes.map((shape, k) => {
            // One team's label sits under its shape and the other's above, so they never cover each other.
            const low = shape.outline.map((p) => place(p[0], p[1])).filter((q): q is Point => !!q).sort((a, b) => (k ? a[1] - b[1] : b[1] - a[1]))[0];
            const mid = shape.gap && place((shape.gap.from[0] + shape.gap.to[0]) / 2, (shape.gap.from[1] + shape.gap.to[1]) / 2);
            return (
              <g key={`t${shape.team}`}>
                {low ? tag(`s${shape.team}`, Math.min(left + cw - 130 * px, Math.max(left + 130 * px, low[0])), k ? Math.max(top + 24 * px, low[1] - 44 * px) : Math.min(top + ch - 8 * px, low[1] + 32 * px), shape.label, side(shape.team)) : null}
                {mid ? tag(`g${shape.team}`, mid[0], mid[1] - 8 * px, `${shape.gap!.metres.toFixed(0)} m`, "#ffc53d") : null}
              </g>
            );
          })}
          {choices.map((n, k) => {
            const who = now.find((q) => q.track.track === n);
            return who ? tag(`c${n}`, who.foot[0] + (k ? 1 : -1) * 20 * px, who.foot[1] - TALL * who.scale - 10 * px, String(k + 1), "#ffc53d") : null;
          })}
          {onPick && !choices.length && hover !== null ? now.filter((n) => n.track.track === hover).map(({ track, foot, scale }) =>
            tag("hover", foot[0], foot[1] - TALL * scale - 10 * px, label(track), ATTACK)) : null}
        </svg>
      </div>
      {caption ? (
        <div className={`pointer-events-none absolute bottom-0 start-0 border-s-4 bg-black/85 px-4 py-2 text-base font-semibold text-white sm:text-xl ${tone === "danger" ? "border-brand-500" : "border-slate-300"}`}>
          {caption}
        </div>
      ) : null}
    </div>
  );
}
