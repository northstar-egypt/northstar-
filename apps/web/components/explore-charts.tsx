"use client";

/**
 * The charts of the Explore screen: every comparable player on two statistics, how the group
 * spreads on each one, and the players against the statistics as a heat table.
 *
 * Gold is for a standout only: on the plot, a player nobody in view beats on both statistics; in
 * the table, the 90th percentile and up. A picked player has one of PICK_COLOURS and a number, the
 * same everywhere on the screen.
 */

import Link from "next/link";
import { useMemo, useState } from "react";
import { niceTicks } from "@/components/charts";
import { cx, ordinal } from "@/lib/format";
import type { Scatter } from "@/lib/types";

export type ExplorePoint = Scatter["points"][number];
export type ExploreStat = Scatter["stats"][number];

/** Up to three players compared, in the order they were picked. */
export const PICK_COLOURS = ["#e5333d", "#3b8fe0", "#1f9e78"];
const GOLD = "#f0c75e";
const CROWD = "#8d8d95";

/** Players nobody in the list beats on both statistics: better on one, and at least level on the
 * other, would beat them. Not a score, so it never says which of them is best. */
export function unbeaten(points: ExplorePoint[], xHigher: boolean, yHigher: boolean): ExplorePoint[] {
  const gx = (p: ExplorePoint) => (xHigher ? p.x : -p.x);
  const gy = (p: ExplorePoint) => (yHigher ? p.y : -p.y);
  return points.filter(
    (p) => !points.some((o) => gx(o) >= gx(p) && gy(o) >= gy(p) && (gx(o) > gx(p) || gy(o) > gy(p))),
  );
}

/** Better than the group's middle on both statistics. */
export function aboveOnBoth(points: ExplorePoint[], medians: { x: number; y: number }, xHigher: boolean, yHigher: boolean) {
  return points.filter(
    (p) => (xHigher ? p.x > medians.x : p.x < medians.x) && (yHigher ? p.y > medians.y : p.y < medians.y),
  );
}

export function PlayerPlot({
  points,
  x,
  y,
  medians,
  picks,
  marked,
  onPick,
  narrow = false,
}: {
  points: ExplorePoint[];
  x: ExploreStat;
  y: ExploreStat;
  medians: { x: number; y: number } | null;
  /** Player ids, in picking order. */
  picks: string[];
  /** Found by name: drawn in white. */
  marked: Set<string>;
  onPick: (id: string) => void;
  narrow?: boolean;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const width = narrow ? 380 : 720;
  const height = narrow ? 400 : 520;
  // The upper quarters are named above the plot, where the best players' names cannot land on them.
  const pad = { left: narrow ? 40 : 50, right: 14, top: 34, bottom: 44 };
  const xTicks = niceTicks(Math.min(0, ...points.map((p) => p.x)), Math.max(0.01, ...points.map((p) => p.x)));
  const yTicks = niceTicks(Math.min(0, ...points.map((p) => p.y)), Math.max(0.01, ...points.map((p) => p.y)));
  const [x0, x1] = [xTicks[0], xTicks[xTicks.length - 1]];
  const [y0, y1] = [yTicks[0], yTicks[yTicks.length - 1]];
  const px = (v: number) => pad.left + ((v - x0) / (x1 - x0)) * (width - pad.left - pad.right);
  const py = (v: number) => height - pad.bottom - ((v - y0) / (y1 - y0)) * (height - pad.top - pad.bottom);

  const best = useMemo(
    () => new Set(unbeaten(points, x.higherIsBetter, y.higherIsBetter).map((p) => p.playerId)),
    [points, x, y],
  );
  const rank = (p: ExplorePoint) =>
    picks.includes(p.playerId) ? 3 : marked.has(p.playerId) ? 2 : best.has(p.playerId) ? 1 : 0;
  // The ones that matter last, so they sit on top of the crowd.
  const ordered = [...points].sort((a, b) => rank(a) - rank(b));
  const hovered = points.find((p) => p.playerId === hover);

  /** The nearest player to the pointer, so a small dot is easy to hit. */
  const nearest = (e: React.MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const mx = ((e.clientX - box.left) / box.width) * width;
    const my = ((e.clientY - box.top) / box.height) * height;
    let found: string | null = null;
    let least = 18 ** 2;
    for (const p of ordered) {
      const d = (px(p.x) - mx) ** 2 + (py(p.y) - my) ** 2;
      if (d <= least) [found, least] = [p.playerId, d];
    }
    return found;
  };

  // Names are written for picks, name searches and the unbeaten, each skipped if it would land on
  // one already written: hovering names anyone.
  const named: { p: ExplorePoint; tx: number; ty: number; end: boolean }[] = [];
  for (const p of [...ordered].reverse()) {
    if (rank(p) === 0 || (narrow && rank(p) < 2)) continue;
    const end = px(p.x) > width - 170;
    const tx = px(p.x) + (end ? -11 : 11);
    const ty = py(p.y) + 4;
    const length = p.fullName.length * 6.6;
    const left = end ? tx - length : tx;
    const clash = named.some((n) => {
      const l = n.p.fullName.length * 6.6;
      const nl = n.end ? n.tx - l : n.tx;
      return Math.abs(n.ty - ty) < 14 && left < nl + l && nl < left + length;
    });
    if (!clash) named.push({ p, tx, ty, end });
  }

  // The four quarters, each named for what its players are good at.
  const quarters = medians
    ? [
        { gx: true, gy: true, label: "Good at both" },
        { gx: false, gy: true, label: `${y.label} only` },
        { gx: true, gy: false, label: `${x.label} only` },
      ].map((q) => {
        const right = q.gx === x.higherIsBetter;
        const top = q.gy === y.higherIsBetter;
        return { ...q, right, top };
      })
    : [];

  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full cursor-pointer select-none"
        role="img"
        aria-label={`${points.length} players by ${x.label} and ${y.label}`}
        onMouseMove={(e) => setHover(nearest(e))}
        onMouseLeave={() => setHover(null)}
        onClick={(e) => {
          const id = nearest(e);
          if (id) onPick(id);
        }}
      >
        {medians
          ? quarters
              .filter((q) => q.gx && q.gy)
              .map((q) => {
                const mx = px(medians.x);
                const my = py(medians.y);
                return (
                  <rect
                    key="both"
                    x={q.right ? mx : pad.left}
                    y={q.top ? pad.top : my}
                    width={q.right ? width - pad.right - mx : mx - pad.left}
                    height={q.top ? my - pad.top : height - pad.bottom - my}
                    fill="#c8102e"
                    fillOpacity="0.16"
                  />
                );
              })
          : null}
        {xTicks.map((t) => (
          <g key={`x${t}`}>
            <line x1={px(t)} x2={px(t)} y1={pad.top} y2={height - pad.bottom} stroke="#1f1f23" />
            <text x={px(t)} y={height - pad.bottom + 16} fill="#98989f" fontSize="11" textAnchor="middle">{t}</text>
          </g>
        ))}
        {yTicks.map((t) => (
          <g key={`y${t}`}>
            <line x1={pad.left} x2={width - pad.right} y1={py(t)} y2={py(t)} stroke="#1f1f23" />
            <text x={pad.left - 7} y={py(t)} fill="#98989f" fontSize="11" textAnchor="end" dominantBaseline="middle">{t}</text>
          </g>
        ))}
        {medians ? (
          <g stroke="#6b6b73" strokeDasharray="4 4">
            <line x1={px(medians.x)} x2={px(medians.x)} y1={pad.top} y2={height - pad.bottom} />
            <line x1={pad.left} x2={width - pad.right} y1={py(medians.y)} y2={py(medians.y)} />
          </g>
        ) : null}
        <text x={(pad.left + width - pad.right) / 2} y={height - 8} fill="#d9d9de" fontSize="12" textAnchor="middle">
          {x.label} ({x.unit}){x.higherIsBetter ? "" : ", lower is better"}
        </text>
        <text
          transform={`translate(12 ${(pad.top + height - pad.bottom) / 2}) rotate(-90)`}
          fill="#d9d9de"
          fontSize="12"
          textAnchor="middle"
        >
          {y.label} ({y.unit}){y.higherIsBetter ? "" : ", lower is better"}
        </text>
        {ordered.map((p) => {
          const pick = picks.indexOf(p.playerId);
          const on = pick >= 0 || marked.has(p.playerId);
          const standout = best.has(p.playerId);
          return (
            <circle
              key={p.playerId}
              cx={px(p.x)}
              cy={py(p.y)}
              r={pick >= 0 ? 8 : on || standout ? 6 : p.playerId === hover ? 6 : 4}
              data-marked={on || undefined}
              fill={pick >= 0 ? PICK_COLOURS[pick] : on ? "#ffffff" : standout ? GOLD : CROWD}
              fillOpacity={on || standout || p.playerId === hover ? 1 : 0.55}
              stroke={pick >= 0 ? "#ffffff" : "#0a0a0b"}
              strokeWidth={pick >= 0 ? 2 : 1}
            />
          );
        })}
        {quarters.map((q) => (
          <text
            key={q.label}
            x={q.right ? width - pad.right - (q.top ? 0 : 8) : pad.left + (q.top ? 0 : 8)}
            y={q.top ? pad.top - 11 : height - pad.bottom - 10}
            textAnchor={q.right ? "end" : "start"}
            className="font-display"
            fontStyle="italic"
            fontWeight="800"
            fontSize={narrow ? 13 : 17}
            fill="#ffffff"
            fillOpacity={q.gx && q.gy ? 0.95 : 0.55}
            pointerEvents="none"
          >
            {q.label.toUpperCase()}
          </text>
        ))}
        {named.map(({ p, tx, ty, end }) => (
          <text
            key={p.playerId}
            x={tx}
            y={ty}
            fill="#ffffff"
            fontSize="12"
            fontWeight={picks.includes(p.playerId) ? 700 : 500}
            textAnchor={end ? "end" : "start"}
            stroke="#0a0a0b"
            strokeWidth="3"
            paintOrder="stroke"
            pointerEvents="none"
          >
            {p.fullName}
          </text>
        ))}
      </svg>
      {hovered ? (
        <div
          className="pointer-events-none absolute z-10 w-56 border-s-4 border-brand-500 bg-slate-900 px-3 py-2 text-sm shadow-xl"
          style={{
            left: `${(px(hovered.x) / width) * 100}%`,
            top: `${(py(hovered.y) / height) * 100}%`,
            transform: `translate(${px(hovered.x) > width / 2 ? "calc(-100% - 14px)" : "14px"}, ${py(hovered.y) > height / 2 ? "-100%" : "0"})`,
          }}
        >
          <p className="font-semibold text-white"><bdi>{hovered.fullName}</bdi></p>
          <p className="text-xs text-slate-400">{describe(hovered)}</p>
          {(x.key === y.key ? [x] : [y, x]).map((s) => (
            <p key={s.key} className="mt-1 flex justify-between gap-3 tabular-nums">
              <span className="text-slate-300">{s.label}</span>
              <span className="text-white">
                {hovered.values[s.key]}
                {hovered.percentiles[s.key] != null ? <span className="ms-2 text-slate-400">{ordinal(hovered.percentiles[s.key])}</span> : null}
              </span>
            </p>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function describe(p: ExplorePoint): string {
  return [p.position, p.ageLabel, p.club].filter(Boolean).join(", ");
}

/** One statistic's spread over the whole group, with the picked players on it. */
export function Spread({
  spread,
  stat,
  picks,
  active,
  onSelect,
}: {
  spread: Scatter["distributions"][number];
  stat: ExploreStat;
  picks: ExplorePoint[];
  /** This statistic is on the plot now. */
  active: boolean;
  onSelect: () => void;
}) {
  const W = 240;
  const H = 64;
  const max = Math.max(...spread.counts);
  const step = W / spread.counts.length;
  const at = (v: number) => Math.min(W, Math.max(0, ((v - spread.low) / (spread.high - spread.low || 1)) * W));
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      title={`Put ${stat.label.toLowerCase()} on the plot`}
      className={cx("group min-w-0 border-t-2 pt-2 text-start", active ? "border-brand-500" : "border-slate-700 hover:border-slate-400")}
    >
      <span className="flex items-baseline justify-between gap-2">
        <span className="truncate text-sm font-semibold text-white">{stat.label}</span>
        <span className="shrink-0 text-xs tabular-nums text-slate-400">middle {spread.median}</span>
      </span>
      <svg
        viewBox={`-6 -14 ${W + 12} ${H + 28}`}
        className="mt-1 w-full"
        role="img"
        aria-label={`${stat.label}: from ${spread.low} to ${spread.high}, median ${spread.median}`}
      >
        {spread.counts.map((c, i) => {
          const h = c ? Math.max(2, (c / max) * H) : 0;
          return <rect key={i} x={i * step + 1} y={H - h} width={step - 2} height={h} fill={active ? "#c8102e" : "#4a4a52"} />;
        })}
        <line x1={0} x2={W} y1={H + 0.5} y2={H + 0.5} stroke="#3f3f46" />
        <line x1={at(spread.median)} x2={at(spread.median)} y1={-2} y2={H} stroke="#ffffff" strokeDasharray="3 3" />
        {picks.map((p, i) =>
          p.values[stat.key] == null ? null : (
            <g key={p.playerId}>
              <line x1={at(p.values[stat.key])} x2={at(p.values[stat.key])} y1={-4} y2={H} stroke={PICK_COLOURS[i]} strokeWidth="2.5" />
              <circle cx={at(p.values[stat.key])} cy={-7} r="5" fill={PICK_COLOURS[i]} stroke="#ffffff" strokeWidth="1.2" />
            </g>
          ),
        )}
        <text x={0} y={H + 13} fontSize="10" fill="#98989f">{spread.low}</text>
        <text x={W} y={H + 13} fontSize="10" fill="#98989f" textAnchor="end">{spread.high}</text>
      </svg>
      <span className="block text-xs text-slate-500">{stat.unit}{stat.higherIsBetter ? "" : ", lower is better"}</span>
    </button>
  );
}

/** A percentile as a shade: dark for the bottom, the full red near the top, gold from the 90th. */
export function heat(percentile: number): { background: string; color: string } {
  if (percentile >= 90) return { background: GOLD, color: "#0a0a0b" };
  const t = percentile / 90;
  const mix = (from: number, to: number) => Math.round(from + (to - from) * t);
  return { background: `rgb(${mix(28, 200)}, ${mix(28, 16)}, ${mix(31, 46)})`, color: "#ffffff" };
}

export function HeatKey() {
  return (
    <span className="flex items-center gap-2 text-xs text-slate-400">
      worst in the group
      <span className="flex">
        {[5, 25, 45, 65, 85].map((p) => <span key={p} className="h-3 w-5" style={{ background: heat(p).background }} />)}
        <span className="ms-0.5 h-3 w-5" style={{ background: GOLD }} />
      </span>
      top ten in a hundred
    </span>
  );
}

/** Players down, statistics across, each cell the player's percentile in the group. */
export function HeatTable({
  points,
  stats,
  sort,
  onSort,
  picks,
  onPick,
}: {
  points: ExplorePoint[];
  stats: ExploreStat[];
  sort: string;
  onSort: (key: string) => void;
  picks: string[];
  onPick: (id: string) => void;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-0.5 text-sm">
        <thead>
          <tr>
            <th className="sticky start-0 z-[1] bg-[var(--canvas)] text-start text-xs font-medium text-slate-400">Player</th>
            {stats.map((s) => (
              <th key={s.key} aria-sort={sort === s.key ? "descending" : undefined} className="min-w-16 align-bottom">
                <button
                  type="button"
                  onClick={() => onSort(s.key)}
                  className={cx("w-full px-1 pb-1 text-center text-xs leading-tight", sort === s.key ? "font-semibold text-white underline decoration-brand-500 decoration-2 underline-offset-4" : "font-medium text-slate-400 hover:text-white")}
                >
                  {s.label}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {points.map((p) => {
            const pick = picks.indexOf(p.playerId);
            return (
              <tr key={p.playerId}>
                <td className="sticky start-0 z-[1] max-w-48 bg-[var(--canvas)] pe-3">
                  <span className="flex items-center gap-2">
                    <button
                      type="button"
                      aria-pressed={pick >= 0}
                      aria-label={`Compare ${p.fullName}`}
                      onClick={() => onPick(p.playerId)}
                      className="grid h-6 w-6 shrink-0 place-items-center border border-slate-600 text-xs font-bold text-white hover:border-white"
                      style={pick >= 0 ? { background: PICK_COLOURS[pick], borderColor: "#fff" } : undefined}
                    >
                      {pick >= 0 ? pick + 1 : "+"}
                    </button>
                    <span className="min-w-0">
                      <Link href={`/players/${p.playerId}`} className="block truncate text-white hover:underline"><bdi>{p.fullName}</bdi></Link>
                      <span className="block truncate text-xs text-slate-500">{describe(p)}</span>
                    </span>
                  </span>
                </td>
                {stats.map((s) => {
                  const pct = p.percentiles[s.key];
                  return pct == null ? (
                    <td key={s.key} className="text-center text-xs text-slate-500">{p.values[s.key] ?? "n/a"}</td>
                  ) : (
                    <td key={s.key} className="h-10 text-center font-semibold tabular-nums" style={heat(pct)} title={`${s.label}: ${p.values[s.key]} ${s.unit}`}>
                      {pct}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
