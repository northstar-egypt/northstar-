"use client";

/**
 * The charts of the Team gaps screen (decision 0003). They draw what the analysis sends and keep
 * its rules: every percentile is written, there is no fit score, and a bottom-third rank on a
 * statistic that does not repeat is drawn but never coloured as a weakness.
 *
 * Red is the club being looked at. Amber is a weak spot.
 */

import { useState } from "react";
import { niceTicks } from "@/components/charts";
import { cx, ordinal } from "@/lib/format";
import type { ClubGaps, GapCandidate } from "@/lib/types";

type Metric = ClubGaps["profile"][number];
type LeagueClub = ClubGaps["league"][number];

const CLUB = "#e5333d";
const WEAK = "#f59e0b";
const OTHER = "#77777f";

function show(value: number, percent: boolean): string {
  return percent ? `${value.toFixed(1)}%` : value.toFixed(2);
}

/** Each statistic as a line from the worst club in the league to the best, every club a dot. */
export function RankStrips({ profile, league, clubId }: { profile: Metric[]; league: LeagueClub[]; clubId: string }) {
  return (
    <div>
      <div className="hidden grid-cols-[15rem_1fr_7rem] gap-5 pb-2 text-xs text-slate-500 md:grid">
        <span />
        <span className="flex justify-between"><span>worst in the league</span><span>best</span></span>
        <span className="text-end">rank</span>
      </div>
      <ul className="flex flex-col">
        {profile.map((m) => <Strip key={m.key} metric={m} league={league} clubId={clubId} />)}
      </ul>
    </div>
  );
}

function Strip({ metric: m, league, clubId }: { metric: Metric; league: LeagueClub[]; clubId: string }) {
  const [hover, setHover] = useState<string | null>(null);
  const known = league.flatMap((c) => (c.values[m.key] == null ? [] : [{ id: c.id, name: c.name, value: c.values[m.key] as number }]));
  const values = known.map((k) => k.value);
  const [low, high] = [Math.min(...values), Math.max(...values)];
  // Best is always on the right, whichever way the statistic runs.
  const at = (v: number) => {
    const t = high === low ? 0.5 : (v - low) / (high - low);
    return (m.better === "higher" ? t : 1 - t) * 100;
  };
  const middle = [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
  const pointed = known.find((k) => k.id === hover);
  const colour = m.weak ? WEAK : CLUB;
  return (
    <li className="grid items-center gap-x-5 gap-y-2 border-t border-slate-800 py-3 md:grid-cols-[15rem_1fr_7rem]">
      <div>
        <p className="font-semibold leading-tight text-white">{m.label}</p>
        <p className="text-xs text-slate-500">
          {m.weak ? <span className="font-semibold text-amber-400">Weak spot. </span> : null}
          {m.bottomUnstable ? "Bottom third, but it barely repeats, so not treated as a weakness. " : null}
          {m.better === "lower" ? "Lower is better" : null}
        </p>
      </div>
      {known.length > 1 && m.rank != null ? (
        <div className="relative mx-2 h-9" onMouseLeave={() => setHover(null)}>
          <span className="absolute inset-x-0 top-1/2 h-px bg-slate-700" />
          <span className="absolute top-2 h-5 w-px bg-slate-400" style={{ left: `${at(middle)}%` }} />
          {[...known].sort((a, b) => Number(a.id === clubId) - Number(b.id === clubId)).map((k) => {
            const mine = k.id === clubId;
            const size = mine ? 18 : 10;
            return (
              <span
                key={k.id}
                onMouseEnter={() => setHover(k.id)}
                className="absolute rounded-full"
                style={{
                  left: `calc(${at(k.value)}% - ${size / 2}px)`,
                  top: `calc(50% - ${size / 2}px)`,
                  width: size,
                  height: size,
                  background: mine ? colour : OTHER,
                  opacity: mine || hover === k.id ? 1 : 0.6,
                  boxShadow: mine ? "0 0 0 2px #fff" : undefined,
                }}
              />
            );
          })}
          {pointed ? (
            <span
              className="pointer-events-none absolute -top-5 z-10 whitespace-nowrap bg-slate-800 px-2 py-0.5 text-xs text-white"
              style={{ left: `${at(pointed.value)}%`, transform: `translateX(${at(pointed.value) > 60 ? "-100%" : "0"})` }}
            >
              <bdi>{pointed.name}</bdi> {show(pointed.value, m.percent)}
            </span>
          ) : null}
        </div>
      ) : (
        <p className="text-xs text-slate-500">Not on record for enough clubs to rank.</p>
      )}
      <p className="flex items-baseline gap-2 tabular-nums md:flex-col md:items-end md:gap-0">
        <span className="display text-2xl">{m.rank == null ? "n/a" : ordinal(m.rank)}</span>
        <span className="text-xs text-slate-400">{[m.rank == null ? null : `of ${m.of}`, m.value == null ? null : show(m.value, m.percent)].filter(Boolean).join(", at ")}</span>
      </p>
    </li>
  );
}

/** Every club by the chances it makes and the chances it allows. Up and right is better. */
export function LeagueMap({ league, clubId, onSelect, narrow }: {
  league: LeagueClub[];
  clubId: string;
  onSelect: (id: string) => void;
  narrow: boolean;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const clubs = league.flatMap((c) => (c.strength ? [{ ...c, s: c.strength }] : []));
  if (clubs.length < 3) return null;
  const width = narrow ? 380 : 600;
  const height = narrow ? 360 : 440;
  const pad = { left: 44, right: 14, top: 14, bottom: 42 };
  const xs = clubs.map((c) => c.s.xgFor);
  const ys = clubs.map((c) => c.s.xgAgainst);
  const xt = niceTicks(Math.min(...xs) - 0.05, Math.max(...xs) + 0.05);
  const yt = niceTicks(Math.min(...ys) - 0.05, Math.max(...ys) + 0.05);
  const px = (v: number) => pad.left + ((v - xt[0]) / (xt[xt.length - 1] - xt[0])) * (width - pad.left - pad.right);
  // Fewer chances allowed is better, so the axis runs downwards.
  const py = (v: number) => pad.top + ((v - yt[0]) / (yt[yt.length - 1] - yt[0])) * (height - pad.top - pad.bottom);
  const mean = (list: number[]) => list.reduce((a, b) => a + b, 0) / list.length;
  const [mx, my] = [px(mean(xs)), py(mean(ys))];
  const corner = "font-display";

  // The club first, then as many others as fit without landing on each other.
  const names: { id: string; x: number; y: number; end: boolean; left: number; right: number }[] = [];
  for (const c of [...clubs].sort((a, b) => Number(b.id === clubId) - Number(a.id === clubId))) {
    const end = px(c.s.xgFor) > width - 120;
    const x = px(c.s.xgFor) + (end ? -11 : 11);
    const y = py(c.s.xgAgainst) + 4;
    const w = c.name.length * (c.id === clubId ? 7.6 : 6.2);
    const [left, right] = end ? [x - w, x] : [x, x + w];
    const blocked =
      names.some((n) => Math.abs(n.y - y) < 13 && left < n.right && n.left < right) ||
      clubs.some((o) => o.id !== c.id && Math.abs(py(o.s.xgAgainst) - y + 4) < 9 && px(o.s.xgFor) > left - 6 && px(o.s.xgFor) < right + 6);
    if (c.id === clubId || c.id === hover || !blocked) names.push({ id: c.id, x, y, end, left, right });
  }

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={`${clubs.length} clubs by chances made and chances allowed per game`}>
      <rect x={mx} y={pad.top} width={width - pad.right - mx} height={my - pad.top} fill="#c8102e" fillOpacity="0.16" />
      {xt.map((t) => <text key={t} x={px(t)} y={height - pad.bottom + 16} fill="#98989f" fontSize="11" textAnchor="middle">{t}</text>)}
      {yt.map((t) => <text key={t} x={pad.left - 8} y={py(t)} fill="#98989f" fontSize="11" textAnchor="end" dominantBaseline="middle">{t}</text>)}
      <rect x={pad.left} y={pad.top} width={width - pad.left - pad.right} height={height - pad.top - pad.bottom} fill="none" stroke="#2a2a2f" />
      <g stroke="#6b6b73" strokeDasharray="4 4">
        <line x1={mx} x2={mx} y1={pad.top} y2={height - pad.bottom} />
        <line x1={pad.left} x2={width - pad.right} y1={my} y2={my} />
      </g>
      <text x={(pad.left + width) / 2} y={height - 6} fill="#d9d9de" fontSize="12" textAnchor="middle">Chances made (xG per game)</text>
      <text transform={`translate(11 ${height / 2 - 14}) rotate(-90)`} fill="#d9d9de" fontSize="12" textAnchor="middle">Chances allowed, fewer is up</text>
      <g className={corner} fontStyle="italic" fontWeight="800" fontSize={narrow ? 13 : 16} fill="#ffffff" fillOpacity="0.55" pointerEvents="none">
        <text x={width - pad.right - 8} y={pad.top + 18} textAnchor="end" fillOpacity="0.95">GOOD AT BOTH ENDS</text>
        <text x={pad.left + 8} y={pad.top + 18}>TIGHT, FEW CHANCES</text>
        <text x={width - pad.right - 8} y={height - pad.bottom - 10} textAnchor="end">OPEN GAMES</text>
        <text x={pad.left + 8} y={height - pad.bottom - 10}>TROUBLE</text>
      </g>
      {[...clubs].sort((a, b) => Number(a.id === clubId) - Number(b.id === clubId)).map((c) => {
        const mine = c.id === clubId;
        return (
          <g
            key={c.id}
            role="button"
            tabIndex={0}
            aria-label={`${c.name}: ${c.s.xgFor.toFixed(2)} made, ${c.s.xgAgainst.toFixed(2)} allowed. Show this club`}
            className="cursor-pointer"
            onMouseEnter={() => setHover(c.id)}
            onMouseLeave={() => setHover(null)}
            onClick={() => onSelect(c.id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(c.id);
              }
            }}
          >
            <title>{`${c.name}: ${c.s.xgFor.toFixed(2)} made, ${c.s.xgAgainst.toFixed(2)} allowed`}</title>
            <circle cx={px(c.s.xgFor)} cy={py(c.s.xgAgainst)} r="14" fill="transparent" />
            <circle cx={px(c.s.xgFor)} cy={py(c.s.xgAgainst)} r={mine ? 9 : 5.5} fill={mine ? CLUB : hover === c.id ? "#ffffff" : OTHER} stroke={mine ? "#ffffff" : "#0a0a0b"} strokeWidth={mine ? 2 : 1} />
          </g>
        );
      })}
      {names.map((n) => (
        <text
          key={n.id}
          x={n.x}
          y={n.y}
          textAnchor={n.end ? "end" : "start"}
          fontSize={n.id === clubId ? 14 : 11}
          fontWeight={n.id === clubId ? 700 : 400}
          fill={n.id === clubId || n.id === hover ? "#ffffff" : "#b9b9be"}
          stroke="#0a0a0b"
          strokeWidth="3"
          paintOrder="stroke"
          pointerEvents="none"
        >
          {clubs.find((c) => c.id === n.id)?.name}
        </text>
      ))}
    </svg>
  );
}

/** The club's strength rank season by season; first place is at the top. */
export function RankHistory({ history }: { history: ClubGaps["history"] }) {
  if (history.length < 2) return null;
  const W = 380;
  const H = 150;
  const most = Math.max(...history.map((h) => h.of));
  const x = (i: number) => 34 + (i / (history.length - 1)) * (W - 68);
  const y = (rank: number) => 26 + ((rank - 1) / (most - 1)) * (H - 58);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={history.map((h) => `${h.season}: ${ordinal(h.rank)} of ${h.of}`).join(", ")}>
      <line x1={20} x2={W - 20} y1={y(1)} y2={y(1)} stroke="#2a2a2f" />
      <line x1={20} x2={W - 20} y1={y(most)} y2={y(most)} stroke="#2a2a2f" />
      <polyline points={history.map((h, i) => `${x(i)},${y(h.rank)}`).join(" ")} fill="none" stroke={CLUB} strokeWidth="2.5" />
      {history.map((h, i) => (
        <g key={h.season}>
          <circle cx={x(i)} cy={y(h.rank)} r="5" fill={CLUB} stroke="#0a0a0b" strokeWidth="2" />
          <text x={x(i)} y={y(h.rank) - 11} fill="#ffffff" fontSize="13" fontWeight="700" textAnchor="middle">{ordinal(h.rank)}</text>
          <text x={x(i)} y={H - 4} fill="#98989f" fontSize="11" textAnchor="middle">{h.season}</text>
        </g>
      ))}
    </svg>
  );
}

/* Where each position group is drawn, in metres on a 105 by 68 pitch, attacking right. Pulled
   apart so no two overlap: a place to click, not a map of where anyone stood. */
const ZONES: Record<string, { boxes: [number, number, number, number][]; name: string[] }> = {
  centre_backs: { boxes: [[5, 19, 21, 30]], name: ["Centre", "backs"] },
  full_backs: { boxes: [[10, 2, 38, 14], [10, 52, 38, 14]], name: ["Full backs"] },
  holding_midfielders: { boxes: [[29, 19, 20, 30]], name: ["Holding", "midfield"] },
  central_midfielders: { boxes: [[52, 19, 21, 30]], name: ["Central", "midfield"] },
  wingers: { boxes: [[57, 2, 42, 14], [57, 52, 42, 14]], name: ["Wingers"] },
  strikers: { boxes: [[77, 19, 22, 30]], name: ["Strikers"] },
  defenders: { boxes: [[5, 5, 27, 58]], name: ["Defenders"] },
  midfielders: { boxes: [[38, 5, 28, 58]], name: ["Midfielders"] },
  forwards: { boxes: [[72, 5, 27, 58]], name: ["Forwards"] },
};

/** The position groups on a pitch. A group a weak spot points to is amber; choosing one opens it. */
export function NeedPitch({ groups, selected, onSelect }: {
  groups: { group: string; label: string; weak: number }[];
  selected: string;
  onSelect: (group: string) => void;
}) {
  const line = "rgba(255,255,255,.28)";
  return (
    <svg viewBox="-1 -1 107 70" className="w-full" role="group" aria-label="Position groups on a pitch">
      <rect width="105" height="68" fill="#131315" />
      <g fill="none" stroke={line} strokeWidth="0.35">
        <rect width="105" height="68" />
        <path d="M52.500 0 V68 M0 13.840 H16.500 V54.160 H0 M105 13.840 H88.500 V54.160 H105" />
        <circle cx="52.5" cy="34" r="9.15" />
      </g>
      {groups.map((g) => {
        const zone = ZONES[g.group];
        if (!zone) return null;
        const on = g.group === selected;
        const colour = g.weak ? WEAK : "#8d8d95";
        return (
          <g
            key={g.group}
            role="button"
            tabIndex={0}
            aria-pressed={on}
            aria-label={`${g.label}${g.weak ? `, ${g.weak} weak ${g.weak === 1 ? "spot points" : "spots point"} here` : ""}`}
            className="cursor-pointer"
            onClick={() => onSelect(g.group)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(g.group);
              }
            }}
          >
            {zone.boxes.map(([x, y, w, h], i) => (
              <g key={i}>
                <rect x={x} y={y} width={w} height={h} fill={colour} fillOpacity={on ? 0.42 : g.weak ? 0.24 : 0.1} stroke={on ? "#ffffff" : colour} strokeWidth={on ? 0.9 : 0.4} />
                <text x={x + w / 2} y={y + h / 2 - (zone.name.length - 1) * 2 + (g.weak ? -1 : 1.2)} textAnchor="middle" fill="#ffffff" fontSize="4" fontWeight="700" pointerEvents="none">
                  {zone.name.map((n, k) => <tspan key={n} x={x + w / 2} dy={k ? 4.2 : 0}>{n}</tspan>)}
                </text>
                {g.weak ? (
                  <text x={x + w / 2} y={y + h / 2 + (zone.name.length - 1) * 2 + 4} textAnchor="middle" fill="#fcd34d" fontSize="3" pointerEvents="none">
                    {g.weak} weak {g.weak === 1 ? "spot" : "spots"}
                  </text>
                ) : null}
              </g>
            ))}
          </g>
        );
      })}
    </svg>
  );
}

/** A percentile as a bar from 0 to 100, with the number, and the club's own player as a line. */
export function PercentileMeter({ value, detail, reference }: {
  value: number | null;
  detail?: string;
  reference?: number | null;
}) {
  if (value == null) return <span className="text-xs text-slate-500">{detail ?? "n/a"}</span>;
  return (
    <span className="block min-w-28">
      <span className="flex items-baseline justify-between gap-2 tabular-nums">
        <span className="font-semibold text-white">{ordinal(value)}</span>
        {detail ? <span className="text-xs text-slate-500">{detail}</span> : null}
      </span>
      <span className="relative mt-1 block h-2 bg-slate-800">
        <span className={cx("block h-full", value >= 90 ? "bg-gold" : "bg-brand-500")} style={{ width: `${value}%` }} />
        {reference != null ? <span className="absolute -inset-y-1 w-0.5 bg-white" style={{ insetInlineStart: `calc(${reference}% - 1px)` }} /> : null}
      </span>
    </span>
  );
}

/** Candidates on two of the chosen statistics, each a percentile in the player's own league. */
export function CandidatePlot({ candidates, x, y, narrow }: {
  candidates: GapCandidate[];
  x: { key: string; label: string };
  y: { key: string; label: string };
  narrow: boolean;
}) {
  const points = candidates.flatMap((c) => {
    const [a, b] = [c.percentiles[x.key], c.percentiles[y.key]];
    return a == null || b == null ? [] : [{ c, a, b }];
  });
  if (points.length < 2) return null;
  const width = narrow ? 380 : 640;
  const height = narrow ? 340 : 380;
  const pad = { left: 40, right: 14, top: 14, bottom: 42 };
  // Candidates are the best of their league, so the lower end is left off when nobody is in it.
  const low = Math.max(0, Math.floor((Math.min(...points.flatMap((p) => [p.a, p.b])) - 5) / 10) * 10);
  const ticks = [];
  for (let t = low; t <= 100; t += 10) ticks.push(t);
  const px = (v: number) => pad.left + ((v - low) / (100 - low)) * (width - pad.left - pad.right);
  const py = (v: number) => height - pad.bottom - ((v - low) / (100 - low)) * (height - pad.top - pad.bottom);
  const good = Math.max(low, 75);
  const names: { x: number; y: number; left: number; right: number; end: boolean; name: string; id: string }[] = [];
  for (const { c, a, b } of points) {
    // On whichever side is free of other dots and names. Never moved up or down, where it would
    // read as another dot's name: one with no room is named on hover and in the table below.
    const w = c.fullName.length * 6.4;
    const y0 = py(b) + 4;
    for (const end of px(a) > width / 2 ? [true, false] : [false, true]) {
      const tx = px(a) + (end ? -11 : 11);
      const [left, right] = end ? [tx - w, tx] : [tx, tx + w];
      const free =
        left > pad.left && right < width &&
        !names.some((n) => Math.abs(n.y - y0) < 13 && left < n.right && n.left < right) &&
        !points.some((o) => o.c !== c && Math.abs(py(o.b) + 4 - y0) < 11 && px(o.a) > left - 7 && px(o.a) < right + 7);
      if (free) {
        names.push({ x: tx, y: y0, left, right, end, name: c.fullName, id: c.playerId });
        break;
      }
    }
  }
  return (
    <figure>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label={`${points.length} candidates by ${x.label} and ${y.label}`}>
        <rect x={px(good)} y={py(100)} width={px(100) - px(good)} height={py(good) - py(100)} fill="#c8102e" fillOpacity="0.16" />
        {ticks.map((t) => (
          <g key={t}>
            <line x1={px(t)} x2={px(t)} y1={pad.top} y2={height - pad.bottom} stroke="#1f1f23" />
            <line x1={pad.left} x2={width - pad.right} y1={py(t)} y2={py(t)} stroke="#1f1f23" />
            <text x={px(t)} y={height - pad.bottom + 16} fill="#98989f" fontSize="11" textAnchor="middle">{t}</text>
            <text x={pad.left - 7} y={py(t)} fill="#98989f" fontSize="11" textAnchor="end" dominantBaseline="middle">{t}</text>
          </g>
        ))}
        <text x={(pad.left + width) / 2} y={height - 6} fill="#d9d9de" fontSize="12" textAnchor="middle">{x.label}, percentile</text>
        <text transform={`translate(11 ${height / 2 - 14}) rotate(-90)`} fill="#d9d9de" fontSize="12" textAnchor="middle">{y.label}, percentile</text>
        {points.map(({ c, a, b }) => (
          <a key={c.playerId} href={`/players/${c.playerId}`} aria-label={`${c.fullName}: ${ordinal(a)} and ${ordinal(b)}`}>
            <title>{`${c.fullName}, ${c.club ?? "club not known"}: ${ordinal(a)} and ${ordinal(b)}`}</title>
            <circle cx={px(a)} cy={py(b)} r="7" fill={c.abroad ? "#3b8fe0" : CLUB} stroke="#0a0a0b" strokeWidth="1.5" />
          </a>
        ))}
        {names.map((n) => (
          <text key={n.id} x={n.x} y={n.y} textAnchor={n.end ? "end" : "start"} fontSize="12" fill="#ffffff" stroke="#0a0a0b" strokeWidth="3" paintOrder="stroke" pointerEvents="none">{n.name}</text>
        ))}
      </svg>
      <figcaption className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-400">
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#e5333d]" />plays in Egypt</span>
        {points.some((p) => p.c.abroad) ? <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#3b8fe0]" />plays abroad</span> : null}
        <span>The shaded corner is the top quarter on both.</span>
        <span>Each percentile is in the player&apos;s own league, so it does not say one league is stronger.</span>
      </figcaption>
    </figure>
  );
}
