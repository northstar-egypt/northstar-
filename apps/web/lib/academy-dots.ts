/**
 * Where to draw each synthetic academy on the map of Egypt. An academy has a governorate and no
 * address, so its place inside the governorate is drawn, not real, and every page that shows the
 * dots says so. The same input always gives the same places.
 */

import { GOVERNORATE_PATHS } from "@/components/egypt-map-data";

type Ring = [number, number][];
export type Point = [number, number];

/** A governorate's outline as rings of points (the paths are straight lines, M ... L ... Z). */
export function rings(d: string): Ring[] {
  return d
    .split("M")
    .filter(Boolean)
    .map((part) => {
      const n = part.match(/-?\d+(\.\d+)?/g)?.map(Number) ?? [];
      const ring: Ring = [];
      for (let i = 0; i + 1 < n.length; i += 2) ring.push([n[i], n[i + 1]]);
      return ring;
    });
}

function inside(rs: Ring[], x: number, y: number): boolean {
  let hit = false;
  for (const r of rs) {
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const [xi, yi] = r[i];
      const [xj, yj] = r[j];
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
    }
  }
  return hit;
}

/** The same "random" numbers every time, so the dots never move between visits. */
function prng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function bounds(rs: Ring[]) {
  const xs = rs.flat().map((p) => p[0]);
  const ys = rs.flat().map((p) => p[1]);
  return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
}

/** A place for each academy inside its governorate and the crop, spaced apart where there is room. */
export function placeAcademies(academies: { governorate: string }[], crop: { x: number; w: number }): Point[] {
  const out: [number, number][] = new Array(academies.length);
  const taken: [number, number][] = [];
  const byGov = new Map<string, number[]>();
  academies.forEach((a, i) => byGov.set(a.governorate, [...(byGov.get(a.governorate) ?? []), i]));
  [...byGov.keys()].sort().forEach((code, k) => {
    const shape = GOVERNORATE_PATHS[code];
    if (!shape) return;
    const rs = rings(shape.d);
    const b = bounds(rs);
    const x0 = Math.max(b.x0, crop.x + 4);
    const x1 = Math.min(b.x1, crop.x + crop.w - 4);
    const rnd = prng(1000 + k);
    const cx = (b.x0 + b.x1) / 2;
    const cy = (b.y0 + b.y1) / 2;
    for (const i of byGov.get(code)!) {
      let spot: [number, number] | null = null;
      for (let gap = 7.5; gap > 1 && !spot; gap *= 0.75) {
        for (let t = 0; t < 400 && !spot; t++) {
          const x = x0 + rnd() * Math.max(0, x1 - x0);
          const y = b.y0 + rnd() * (b.y1 - b.y0);
          if (inside(rs, x, y) && taken.every(([u, v]) => (u - x) ** 2 + (v - y) ** 2 >= gap * gap)) spot = [x, y];
        }
      }
      // A governorate too small to hold its dots (Luxor is a sliver at this scale): a tight cluster.
      if (!spot) {
        const n = taken.length;
        spot = [cx + Math.cos(n) * 3 * Math.sqrt(n % 7), cy + Math.sin(n) * 3 * Math.sqrt(n % 7)];
      }
      taken.push(spot);
      out[i] = spot;
    }
  });
  return out;
}

/** A real place on the map: the projection and bounds of data/pipelines/geo/egypt_map.py. */
export function project([latitude, longitude]: [number, number]): Point {
  const scale = 55.05;
  return [(longitude - 24.6883) * Math.cos((26.8 * Math.PI) / 180) * scale, (31.6567 - latitude) * scale];
}

/**
 * A place for one circle per governorate: its capital, kept inside the crop, then moved apart until
 * no two circles overlap (the Delta's capitals are closer together than their circles are wide).
 */
export function placeGovernorates(
  circles: Record<string, { radius: number; capital: [number, number] }>,
  crop: { x: number; w: number },
): Record<string, Point> {
  const spots = Object.keys(circles).sort().map((code) => {
    const { radius, capital } = circles[code];
    const [x, y] = project(capital);
    const at: Point = [Math.max(crop.x + radius + 3, Math.min(crop.x + crop.w - radius - 3, x)), y];
    return { code, r: radius, at };
  });
  for (let round = 0; round < 200; round++) {
    let moved = false;
    for (let i = 0; i < spots.length; i++) {
      for (let j = i + 1; j < spots.length; j++) {
        const [a, b] = [spots[i], spots[j]];
        const [dx, dy] = [b.at[0] - a.at[0] || 0.01, b.at[1] - a.at[1]];
        const d = Math.hypot(dx, dy);
        const push = (a.r + b.r + 1 - d) / 2;
        if (push <= 0.01) continue;
        moved = true;
        a.at = [a.at[0] - (dx / d) * push, a.at[1] - (dy / d) * push];
        b.at = [b.at[0] + (dx / d) * push, b.at[1] + (dy / d) * push];
      }
    }
    if (!moved) break;
  }
  return Object.fromEntries(spots.map((s) => [s.code, s.at]));
}
