"use client";

/**
 * The front door's picture: Egypt, every academy a dot, and a star wherever NorthStar's plan sends
 * a scout who sees a future professional. The numbers beside it are counted from the same dots,
 * which come from the graded scout allocation (public/story/scouting-map.sample.json, ml/README.md
 * "Where scouts should go"). /map is the full, explained version.
 */

import { useEffect, useMemo, useState } from "react";
import { STAR } from "@/components/brand";
import { GOVERNORATE_PATHS } from "@/components/egypt-map-data";
import { placeAcademies } from "@/lib/academy-dots";

const PLAN = "NorthStar, every governorate";
const OTHER = "Every governorate in turn";
const DAYS = "30";
const CROP = { x: 190, w: 270 };

interface Dots {
  academies: { governorate: string; pros: number }[];
  visits: Record<string, Record<string, number[]>>;
}

export function FoundMap() {
  const [dots, setDots] = useState<Dots | null>(null);
  useEffect(() => {
    let alive = true;
    fetch("/story/scouting-map.sample.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((d) => alive && setDots(d.dots))
      .catch(() => undefined); // The map still draws; without the file it makes no claim.
    return () => {
      alive = false;
    };
  }, []);
  const spots = useMemo(() => (dots ? placeAcademies(dots.academies, CROP) : []), [dots]);
  const visited = new Set(dots?.visits[PLAN]?.[DAYS] ?? []);
  const seen = (plan: string) => (dots?.visits[plan]?.[DAYS] ?? []).reduce((n, i) => n + (dots?.academies[i].pros ?? 0), 0);
  const all = dots?.academies.reduce((n, a) => n + a.pros, 0) ?? 0;

  return (
    <figure className="relative">
      <svg viewBox="-6 -6 612 520" className="h-auto w-full" role="img" aria-label="Map of Egypt with NorthStar's academies and the future professionals its scouts would see">
        {Object.entries(GOVERNORATE_PATHS).map(([code, shape]) => (
          <path key={code} d={shape.d} fill="#0a0a0b" stroke="#c8102e" strokeWidth="1.500" strokeLinejoin="round" />
        ))}
        {dots?.academies.map((a, i) => {
          const [x, y] = spots[i] ?? [0, 0];
          const found = visited.has(i) && a.pros > 0;
          return found ? (
            <g key={i} transform={`translate(${x.toFixed(1)} ${y.toFixed(1)})`}>
              <path d={STAR} transform={`scale(${(0.13 + 0.03 * Math.sqrt(a.pros)).toFixed(3)})`} fill="#f0c75e" className="rise" style={{ animationDelay: `${300 + y * 2}ms` }} />
            </g>
          ) : (
            <circle key={i} cx={x} cy={y} r="2.200" fill="#8a8a92" />
          );
        })}
      </svg>
      {dots ? (
        <figcaption className="mt-3 max-w-md text-white lg:absolute lg:bottom-[12%] lg:start-[4%] lg:mt-0 lg:max-w-[15rem]">
          <span className="display block text-7xl text-[color:#f6dc97] tabular-nums">{seen(PLAN)}</span>
          <span className="block leading-snug">
            future professionals seen in {DAYS} scout-days. Visiting every governorate in turn sees {seen(OTHER)}, out
            of {all}. One simulated country, not real players.
          </span>
        </figcaption>
      ) : null}
    </figure>
  );
}
