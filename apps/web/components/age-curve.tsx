"use client";

/**
 * A professional's age on his position's Premier League minutes curve (ml/pro/age_curves.py,
 * exported by `python -m ml.export_age_curves`; app/services/age_curve.py).
 *
 * Scouting context, not a forecast: the card carries the README's forecast test in its own
 * words, says when the curve comes from another league, and gives late ages as a direction
 * only. His own share is not placed on the curve, because a share of season minutes needs his
 * league's number of rounds.
 */

import { useEffect, useState } from "react";
import { getAgeCurve } from "@/lib/api";
import type { PlayerAgeCurve } from "@/lib/types";
import { Card, SectionTitle, Skeleton } from "@/components/ui";

const W = 640;
const H = 210;
const PAD = { left: 44, right: 16, top: 16, bottom: 32 };
const pct = (x: number) => `${Math.round(x * 100)}%`;
const pct1 = (x: number) => `${(x * 100).toFixed(1)}%`;
const PLURAL: Record<string, string> = {
  goalkeeper: "goalkeepers", defender: "defenders", midfielder: "midfielders", forward: "forwards",
};

export function AgeCurveCard({ playerId }: { playerId: string }) {
  const [data, setData] = useState<PlayerAgeCurve | "loading" | "failed">("loading");
  useEffect(() => {
    let alive = true;
    setData("loading");
    getAgeCurve(playerId)
      .then((d) => alive && setData(d ?? "failed"))
      .catch(() => alive && setData("failed"));
    return () => {
      alive = false;
    };
  }, [playerId]);

  if (data === "failed") return null;
  if (data === "loading") {
    return (
      <Card>
        <SectionTitle>Age curve</SectionTitle>
        <Skeleton className="h-40" />
      </Card>
    );
  }
  // No league seasons: a youth or table tennis record. Say nothing, as the league-seasons card does.
  if (data.note === "No league seasons on record.") return null;

  const group = data.group ? PLURAL[data.group] ?? data.group : null;
  const curve = data.curve;
  return (
    <Card>
      <SectionTitle>{group ? `Age curve, ${group}` : "Age curve"}</SectionTitle>
      {curve == null ? (
        <p className="text-sm text-slate-500">{data.note}</p>
      ) : (
        <div className="flex flex-col gap-3">
          <Reading data={data} group={group ?? "players"} />
          <Chart data={data} />
          <Footnotes data={data} group={group ?? "players"} />
        </div>
      )}
    </Card>
  );
}

function Reading({ data, group }: { data: PlayerAgeCurve; group: string }) {
  const curve = data.curve!;
  if (data.note || data.age == null) return <p className="text-sm text-slate-300">{data.note}</p>;
  const i = curve.ages.indexOf(data.age);
  const [first, last] = primeYears(curve);
  const phase =
    data.age < first
      ? `Still rising. In the ${data.league}, ${group} typically play a growing share of the season's minutes until about ${first}.`
      : data.age <= last
        ? `In the prime years. In the ${data.league}, ${group} play close to their largest share of the season's minutes from about ${first} to ${last}.`
        : `Past the prime years. In the ${data.league}, ${group} typically play a smaller share of the season's minutes each year after about ${last}.`;
  const next = i + 1 < curve.level.length ? curve.level[i + 1] : null;
  return (
    <div className="text-sm text-slate-300">
      <p>
        <span className="font-semibold text-slate-100">
          {data.age} in {data.season}.
        </span>{" "}
        {phase}
      </p>
      {next != null ? (
        <p className="mt-1">
          From {data.age} to {data.age + 1} the typical share goes from {pct(curve.level[i])} to {pct(next)}
          {data.age + 1 >= data.directionOnlyFrom
            ? `. After about ${data.directionOnlyFrom} how far it falls depends on how seasons are weighted, so read this as a direction, not a size.`
            : "."}
        </p>
      ) : null}
    </div>
  );
}

/**
 * The unbroken run of ages around the peak whose level is inside the peak's 80% band: the ages
 * the data cannot tell apart from the peak. Calling every age after the single highest point
 * "falling" would read noise as a decline.
 */
function primeYears(curve: NonNullable<PlayerAgeCurve["curve"]>): [number, number] {
  const peak = curve.level.indexOf(Math.max(...curve.level));
  const floor = curve.low[peak];
  let lo = peak;
  let hi = peak;
  while (lo > 0 && curve.level[lo - 1] >= floor) lo -= 1;
  while (hi < curve.level.length - 1 && curve.level[hi + 1] >= floor) hi += 1;
  return [curve.ages[lo], curve.ages[hi]];
}

function Chart({ data }: { data: PlayerAgeCurve }) {
  const curve = data.curve!;
  const a0 = curve.ages[0];
  const a1 = curve.ages[curve.ages.length - 1];
  const top = Math.min(1, Math.ceil(Math.max(...curve.high) * 10) / 10);
  const x = (a: number) => PAD.left + ((a - a0) / (a1 - a0)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + (1 - v / top) * (H - PAD.top - PAD.bottom);
  const band = [
    ...curve.ages.map((a, i) => `${x(a)},${y(curve.high[i])}`),
    ...[...curve.ages].reverse().map((a, j) => `${x(a)},${y(curve.low[curve.ages.length - 1 - j])}`),
  ].join(" ");
  const ticks = Array.from({ length: Math.round(top * 10) + 1 }, (_, i) => i / 10).filter((t, i) => i % 2 === 0);
  const i = data.age == null ? -1 : curve.ages.indexOf(data.age);
  const lateX = x(Math.max(a0, Math.min(a1, data.directionOnlyFrom)));
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="h-auto w-full"
      role="img"
      aria-label={`Share of season minutes by age, ${data.league}, with the ${data.band} band`}
    >
      {ticks.map((t) => (
        <g key={t}>
          <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke="#1e293b" />
          <text x={PAD.left - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#64748b">
            {pct(t)}
          </text>
        </g>
      ))}
      {curve.ages.map((a) => (
        <text key={a} x={x(a)} y={H - 12} textAnchor="middle" fontSize="11" fill="#64748b">
          {a}
        </text>
      ))}
      {data.directionOnlyFrom < a1 ? (
        <rect x={lateX} y={PAD.top} width={W - PAD.right - lateX} height={H - PAD.top - PAD.bottom} fill="#0f172a" opacity="0.6" />
      ) : null}
      <polygon points={band} fill="#38bdf8" opacity="0.15" />
      <polyline
        points={curve.ages.map((a, k) => `${x(a)},${y(curve.level[k])}`).join(" ")}
        fill="none"
        stroke="#38bdf8"
        strokeWidth="2.5"
      />
      {i >= 0 ? (
        <g>
          <line x1={x(data.age!)} x2={x(data.age!)} y1={PAD.top} y2={H - PAD.bottom} stroke="#fbbf24" strokeDasharray="3 4" />
          <circle cx={x(data.age!)} cy={y(curve.level[i])} r="5" fill="#fbbf24" />
          <text
            x={x(data.age!)}
            y={PAD.top + 10}
            textAnchor={x(data.age!) > W - 120 ? "end" : "start"}
            dx={x(data.age!) > W - 120 ? -6 : 6}
            fontSize="11"
            fill="#fcd34d"
          >
            his age
          </text>
        </g>
      ) : null}
    </svg>
  );
}

function Footnotes({ data, group }: { data: PlayerAgeCurve; group: string }) {
  const curve = data.curve!;
  const f = data.forecast;
  const otherLeague = data.competition != null && !data.sameLeague;
  let forecast: string | null = null;
  if (f) {
    const [lo, hi] = f.curveMinusSame;
    forecast =
      hi < 0
        ? `As a forecast of next season it beats "the same as this season" only slightly (average error ${pct1(f.maeCurve)} against ${pct1(f.maeSame)} of a season, ${f.scored} seasons tested).`
        : lo > 0
          ? `As a forecast of next season it does worse than "the same as this season" (average error ${pct1(f.maeCurve)} against ${pct1(f.maeSame)}).`
          : `As a forecast of next season it does no better than "the same as this season" (average error ${pct1(f.maeCurve)} against ${pct1(f.maeSame)}, ${f.scored} seasons tested).`;
  }
  return (
    <ul className="flex flex-col gap-1 text-xs text-slate-500">
      <li>
        Share of season minutes by age, {data.league} {data.seasons}, {curve.players} {group} ({data.source}). The
        shaded band is the {data.band} range; the darker area from {data.directionOnlyFrom} is a direction only.
      </li>
      {otherLeague ? (
        <li>
          He plays in the {data.competition}. Whether careers there follow the same shape is not measured.
        </li>
      ) : null}
      {forecast ? <li>{forecast} It is context for his age, not a prediction for him.</li> : null}
      <li>His own share is not placed on the curve: that needs his league&apos;s number of rounds.</li>
    </ul>
  );
}
