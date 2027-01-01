"use client";

/**
 * The moment rebuilt in three dimensions from the tracks, to be looked at from anywhere: from the stand,
 * behind the attack, from the goal, or from where the player on the ball stood. Both teams wear the
 * colours read from the video. Drag to turn it. The drawing itself is lib/pitch-scene.ts, loaded here only
 * when it is needed; a device that cannot draw in 3D is sent to the flat pitch.
 */

import { useEffect, useRef, useState } from "react";
import { Button, Chip } from "@/components/ui";
import type { Field } from "@/lib/field";
import type { Moment, PitchScene, Tag, View } from "@/lib/pitch-scene";
import type { ReplayTrack, VideoKit } from "@/lib/types";

export function Moment3D({ kits, space, length, width, onPick, onFail, ...moment }: Moment & {
  kits: VideoKit[];
  /** Who owns the ground now, painted on the grass. */
  space: Field | null;
  length: number;
  width: number;
  onPick?: (tracks: ReplayTrack[]) => void;
  onFail: () => void;
}) {
  const [view, setView] = useState<View>("side");
  const [scene, setScene] = useState<PitchScene | null>(null);
  const [tags, setTags] = useState<{ tag: Tag; left: number; top: number }[]>([]);
  const [turned, setTurned] = useState(0);
  const canvas = useRef<HTMLCanvasElement>(null);
  const grab = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const fail = useRef(onFail);
  fail.current = onFail;

  useEffect(() => {
    let made: PitchScene | null = null;
    let left = false;
    let watch: ResizeObserver | null = null;
    import("@/lib/pitch-scene").then(({ PitchScene }) => {
      const c = canvas.current;
      if (left || !c) return;
      made = new PitchScene(c, length, width, setTags);
      watch = new ResizeObserver(() => made?.resize(c.clientWidth, c.clientHeight));
      watch.observe(c);
      made.resize(c.clientWidth, c.clientHeight);
      setScene(made);
    }).catch(() => !left && fail.current());
    return () => {
      left = true;
      watch?.disconnect();
      made?.close();
      setScene(null);
    };
  }, [length, width]);

  const { tracks, step, t, first, second, overlay, attacksRight, offsideLine, spotlight, colours } = moment;
  useEffect(() => {
    scene?.show({ tracks, step, t, first, second, overlay, attacksRight, offsideLine, spotlight, colours }, kits);
  }, [scene, kits, tracks, step, t, first, second, overlay, attacksRight, offsideLine, spotlight, colours]);
  useEffect(() => scene?.paintSpace(space, colours), [scene, space, colours]);
  useEffect(() => scene?.look(view), [scene, view]);
  // The view from the player needs a player.
  useEffect(() => {
    if (!first) setView((v) => (v === "spot" ? "side" : v));
  }, [first]);

  const views: [View, string][] = [
    ["side", "Side"],
    ["behind", attacksRight === null ? "From the left" : "Behind the attack"],
    ["goal", attacksRight === null ? "From the right" : "From the goal"],
    ...(first ? [["spot", "From the player"] as [View, string]] : []),
    ["above", "Above"],
  ];

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {views.map(([k, name]) => (
          <Chip key={k} active={view === k} onClick={() => { setView(k); scene?.look(k); }}>{name}</Chip>
        ))}
        <span className="ms-auto flex gap-2">
          <Button size="sm" aria-label="Closer" onClick={() => scene?.zoom(0.8)}>+</Button>
          <Button size="sm" aria-label="Further away" onClick={() => scene?.zoom(1.25)}>−</Button>
        </span>
      </div>
      <div className="relative aspect-square w-full overflow-hidden bg-[#0b0b0d] sm:aspect-[16/9]">
        <canvas
          ref={canvas} role="img" aria-label="The moment in 3D. Drag to turn it." data-turned={turned}
          // Sideways turns the pitch and up and down still scrolls the page on a phone.
          className="absolute inset-0 h-full w-full cursor-grab touch-pan-y select-none active:cursor-grabbing"
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            grab.current = { x: e.clientX, y: e.clientY, moved: false };
          }}
          onPointerMove={(e) => {
            const g = grab.current;
            if (!g) return;
            const [dx, dy] = [e.clientX - g.x, e.clientY - g.y];
            if (!g.moved && Math.hypot(dx, dy) < 5) return;
            grab.current = { x: e.clientX, y: e.clientY, moved: true };
            scene?.spin(-dx * 0.006, dy * 0.004);
          }}
          onPointerUp={(e) => {
            const g = grab.current;
            grab.current = null;
            if (g?.moved) return setTurned((n) => n + 1);
            const box = e.currentTarget.getBoundingClientRect();
            if (g && onPick && scene) onPick(scene.pick(e.clientX - box.left, e.clientY - box.top));
          }}
          onPointerCancel={() => { grab.current = null; }}
        />
        {tags.map(({ tag, left, top }) => (
          <span
            key={tag.key}
            className="pointer-events-none absolute whitespace-nowrap border-b-2 bg-black/80 px-2 py-0.5 text-xs font-semibold text-white sm:text-sm"
            style={{ left, top, borderColor: tag.colour, transform: "translate(-50%, -100%)" }}
          >
            {tag.text}
          </span>
        ))}
        {!scene ? <p className="absolute inset-0 grid place-items-center text-sm text-slate-400">Building the pitch</p> : null}
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Drag to turn it. Where they are, how fast they run and the colours they wear come from the video. The ball is drawn on the grass, because its height is not known.
      </p>
    </div>
  );
}
