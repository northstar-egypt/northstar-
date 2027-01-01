"use client";

/**
 * The Egypt simulator's pictures: a circle per governorate for the future professionals found and
 * missed there, what each extra scouting day buys, and the governorates where most are missed. They
 * draw the saved results (lib/scouting-plans.ts) and compute nothing but shares and differences.
 *
 * Circles, not shaded governorates: the desert governorates are most of the map and have one academy
 * each, so shading them made a plan that misses half the country's talent look like it found it all.
 *
 * Gold is found, red is missed.
 */

import { useMemo, useState } from "react";
import { niceTicks } from "@/components/charts";
import { GOVERNORATE_PATHS } from "@/components/egypt-map-data";
import { placeGovernorates } from "@/lib/academy-dots";
import { FAIR, NEAREST, PERFECT, type PlanAtBudget, type ScoutingPlans } from "@/lib/scouting-plans";

const FOUND = "#f0c75e";
const MISSED = "#a50f26";
/** The Delta, the Nile valley down to Aswan, and the edge of Sinai, as on the public map. */
const CROP = { x: 190, y: -4, w: 270, h: 538 };
/** People are counted whole; missed is what is left, so the two always add up. */
const whole = (r: { pros: number; found: number }) => {
  const [pros, found] = [Math.round(r.pros), Math.round(r.found)];
  return { pros, found, missed: pros - found };
};
/** A circle's area is its number of future professionals. */
const size = (pros: number) => 1.9 * Math.sqrt(pros);

function outcomes(data: ScoutingPlans, at: PlanAtBudget) {
  return Object.entries(data.governorates).map(([code, g]) => {
    const found = at.byGovernorate[code]?.[0] ?? 0;
    return { code, name: g.name, pros: g.pros, found, missed: Math.max(0, g.pros - found) };
  });
}

export function FoundMapByGovernorate({ data, at }: { data: ScoutingPlans; at: PlanAtBudget }) {
  const [picked, setPicked] = useState<string | null>(null);
  const spots = useMemo(
    () => placeGovernorates(Object.fromEntries(Object.entries(data.governorates).map(([code, g]) => [code, { radius: size(g.pros), capital: g.capital }])), CROP),
    [data],
  );
  const rows = outcomes(data, at);
  const shown = rows.find((r) => r.code === picked);
  return (
    <div>
      <svg
        viewBox={`${CROP.x} ${CROP.y} ${CROP.w} ${CROP.h}`}
        className="mx-auto h-auto max-h-[46rem] w-full"
        role="img"
        aria-label="Map of Egypt with a circle per governorate, showing the future professionals found and missed there"
      >
        {Object.entries(GOVERNORATE_PATHS).map(([code, shape]) => (
          <path
            key={code}
            d={shape.d}
            fill={picked === code ? "#2c2c31" : "#151517"}
            stroke="#3a3a40"
            strokeWidth={0.7}
            strokeLinejoin="round"
            onMouseEnter={() => setPicked(code)}
            onClick={() => setPicked(code)}
          />
        ))}
        {rows.map((r) => (
          <g key={r.code} transform={`translate(${spots[r.code].map((n) => n.toFixed(1)).join(" ")})`} data-code={r.code} onMouseEnter={() => setPicked(r.code)} onClick={() => setPicked(r.code)}>
            <circle r={size(r.pros)} fill={MISSED} stroke={picked === r.code ? "#ffffff" : "#0a0a0b"} strokeWidth={picked === r.code ? 1.4 : 0.6} />
            <circle r={size(r.found)} fill={FOUND} style={{ transition: "r 300ms" }} />
          </g>
        ))}
      </svg>
      <p className="mt-2 min-h-6 text-center text-sm text-slate-300" aria-live="polite">
        {shown ? (
          <>
            <span className="font-semibold">{shown.name}</span>
            <span className="text-slate-400">{`: ${whole(shown).found} of its ${whole(shown).pros} future pros found`}</span>
          </>
        ) : (
          <span className="text-slate-500">Touch or point at a governorate for its numbers.</span>
        )}
      </p>
      <ul className="mt-2 flex flex-wrap justify-center gap-x-4 gap-y-2 text-xs text-slate-400">
        {[{ colour: FOUND, label: "found" }, { colour: MISSED, label: "missed" }].map((s) => (
          <li key={s.label} className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: s.colour }} />
            {s.label}
          </li>
        ))}
        <li>A bigger circle has more future pros. Each sits at its governorate&apos;s capital, moved apart where they would overlap; Matrouh is drawn at the map&apos;s edge.</li>
      </ul>
    </div>
  );
}

const W = 360;
const H = 220;
const PAD = { left: 30, right: 10, top: 10, bottom: 34 };

export function FoundCurve({ data, budgets, days, plan, other }: {
  data: ScoutingPlans; budgets: number[]; days: number; plan: string; other: string;
}) {
  const [first, last] = [budgets[0], budgets[budgets.length - 1]];
  const seen = (name: string, b: number) => data.plans[name][String(b)].seen;
  const ticks = niceTicks(0, seen(PERFECT, last), 4);
  const top = ticks[ticks.length - 1];
  const x = (b: number) => PAD.left + ((b - first) / (last - first)) * (W - PAD.left - PAD.right);
  const y = (v: number) => H - PAD.bottom - (v / top) * (H - PAD.top - PAD.bottom);
  const line = (name: string) => budgets.map((b, i) => `${i ? "L" : "M"}${x(b).toFixed(1)},${y(seen(name, b)).toFixed(1)}`).join("");
  const lines = [
    { name: PERFECT, colour: "#77777f", dash: "4 3", width: 1.2, label: "perfect knowledge" },
    { name: NEAREST, colour: "#77777f", width: 1.2, label: "nearest academies first" },
    { name: other, colour: "#ffffff", width: 1.4, label: other === FAIR ? "every governorate first" : "highest chance first" },
    { name: plan, colour: "#f0c75e", width: 2.6, label: "your choice" },
  ];
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Future professionals found by scouting days. With ${days} days your choice finds ${Math.round(seen(plan, days))}.`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="#2c2c31" strokeWidth={0.7} />
            <text x={PAD.left - 5} y={y(t) + 3} fontSize="9" textAnchor="end" fill="#a3a3ab">{t}</text>
          </g>
        ))}
        {budgets.filter((b) => (b - first) % 40 === 20 || b === first).map((b) => (
          <text key={b} x={x(b)} y={H - PAD.bottom + 13} fontSize="9" textAnchor="middle" fill="#a3a3ab">{b}</text>
        ))}
        <text x={(PAD.left + W - PAD.right) / 2} y={H - 5} fontSize="9" textAnchor="middle" fill="#a3a3ab">scouting days</text>
        <line x1={x(days)} x2={x(days)} y1={PAD.top} y2={H - PAD.bottom} stroke="#ffffff" strokeWidth={0.8} strokeOpacity={0.5} />
        {lines.map((l) => (
          <path key={l.label} d={line(l.name)} fill="none" stroke={l.colour} strokeWidth={l.width} strokeDasharray={l.dash} strokeLinejoin="round" />
        ))}
        <circle cx={x(days)} cy={y(seen(plan, days))} r={4.5} fill="#f0c75e" stroke="#0a0a0b" strokeWidth={1.5} />
      </svg>
      <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-slate-400">
        {[...lines].reverse().map((l) => (
          <li key={l.label} className="flex items-center gap-1.5">
            <svg width="18" height="6" aria-hidden="true"><line x1="0" x2="18" y1="3" y2="3" stroke={l.colour} strokeWidth={l.width + 0.6} strokeDasharray={l.dash} /></svg>
            {l.label}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function MissedList({ data, at, limit = 6 }: { data: ScoutingPlans; at: PlanAtBudget; limit?: number }) {
  const rows = outcomes(data, at).filter((r) => whole(r).missed > 0).sort((a, b) => b.missed - a.missed);
  if (!rows.length) return <p className="text-slate-400">Nowhere. Every academy is visited.</p>;
  const max = Math.max(...Object.values(data.governorates).map((g) => g.pros));
  return (
    <ul className="flex flex-col gap-2.5">
      {rows.slice(0, limit).map((r) => (
        <li key={r.code} className="grid grid-cols-[6.5rem_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate text-slate-200">{r.name}</span>
          <span className="flex h-2.5 w-full bg-slate-900">
            <span className="block h-full bg-gold" style={{ width: `${(r.found / max) * 100}%` }} />
            <span className="block h-full" style={{ background: MISSED, width: `${(r.missed / max) * 100}%` }} />
          </span>
          <span className="w-24 text-end tabular-nums text-slate-400">
            <span className="font-semibold text-white">{whole(r).missed}</span> of {whole(r).pros}
          </span>
        </li>
      ))}
    </ul>
  );
}
