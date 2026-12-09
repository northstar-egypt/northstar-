"use client";

/**
 * Match insights (apps/api/app/services/insights.py, running ml/pro/insights.py).
 *
 * For a club: short cards where it is clearly better or worse than expected, clearest first,
 * each with its numbers, how sure we are, and whether cards like it carried on in our test on
 * real Premier League seasons. Below them, the recent matches against what was expected before
 * kickoff. "Expected" is the walk-forward team rating's, from earlier matches only.
 *
 * Nothing is shown that the data cannot support: no card when the gap is inside what chance
 * gives, and a card whose kind did not carry on in the test says it describes the past only.
 */

import { useEffect, useMemo, useState } from "react";
import { Banner, Card, Chip, Field, SectionTitle, Skeleton, Table, Td, Th, inputClass } from "@/components/ui";
import { getClubInsights, getInsightOptions } from "@/lib/api";
import { cx } from "@/lib/format";
import type { ClubInsights, InsightCard, InsightOptions } from "@/lib/types";

export default function InsightsPage() {
  const [options, setOptions] = useState<InsightOptions | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getInsightOptions()
      .then(setOptions)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Match insights</h1>
        <p className="text-sm text-slate-400">
          After every match: where a team is clearly better or worse than expected, and how sure we are.
        </p>
      </div>
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {!options ? (
        error ? null : <Skeleton className="h-40" />
      ) : options.competitions.length === 0 ? (
        <Card>
          <p className="text-sm text-slate-500">No matches on record yet, so there is nothing to compare.</p>
        </Card>
      ) : (
        <Picker options={options} />
      )}
      <p className="text-xs text-slate-500">
        Expected chances (xG) come from a team rating that, before every match, knows only the matches played before it:
        the opponent&apos;s strength and who is at home. A card appears when the gap is bigger than chance alone usually
        gives (at least one spread of chance-to-chance noise, &quot;clear&quot; at two). Whether cards like it carried
        on into the following matches was measured on real Premier League seasons, and each card says so. A card is a
        reason to look closer, not a verdict.
      </p>
    </div>
  );
}

function Picker({ options }: { options: InsightOptions }) {
  const [competition, setCompetition] = useState(options.competitions[0].name);
  const league = options.competitions.find((c) => c.name === competition) ?? options.competitions[0];
  const [clubId, setClubId] = useState(league.clubs[0].id);
  const [season, setSeason] = useState<string | null>(null);
  const [data, setData] = useState<ClubInsights | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setData(null);
    setError(null);
    getClubInsights(clubId, season)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [clubId, season]);

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Competition">
            <select
              className={inputClass}
              value={competition}
              onChange={(e) => {
                const next = options.competitions.find((c) => c.name === e.target.value) ?? options.competitions[0];
                setCompetition(next.name);
                setClubId(next.clubs[0].id);
                setSeason(null);
              }}
            >
              {options.competitions.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Club">
            <select
              className={inputClass}
              value={clubId}
              onChange={(e) => {
                setClubId(e.target.value);
                setSeason(null);
              }}
            >
              {league.clubs.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Season">
            <select className={inputClass} value={data?.season ?? season ?? ""} onChange={(e) => setSeason(e.target.value)}>
              {(data?.seasons ?? (season ? [season] : [])).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {!data ? error ? null : <Skeleton className="h-64" /> : <Insights data={data} />}
    </div>
  );
}

function Insights({ data }: { data: ClubInsights }) {
  return (
    <>
      <Card>
        <SectionTitle>
          {data.club.name}, {data.competition} {data.season}: {data.matchesPlayed} matches
        </SectionTitle>
        {data.cards.length === 0 ? (
          <p className="text-sm text-slate-400">
            Nothing stands out. On every measure here, {data.club.name} are within what chance alone usually gives, so
            there is no card to show.
          </p>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {data.cards.map((card) => (
              <InsightCardView key={card.key} card={card} />
            ))}
          </div>
        )}
      </Card>
      {data.recent.length ? <Recent data={data} /> : null}
    </>
  );
}

function InsightCardView({ card }: { card: InsightCard }) {
  const better = card.verdict === "better";
  return (
    <article
      className={cx(
        "flex flex-col gap-3 rounded-xl border p-4",
        better ? "border-emerald-900 bg-emerald-950/30" : "border-rose-900 bg-rose-950/30",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Chip tone={better ? "good" : "bad"}>{better ? "Better than expected" : "Worse than expected"}</Chip>
        <Chip tone={card.sureness === "clear" ? "brand" : "default"} title={`z = ${card.z.toFixed(2)}`}>
          {card.sureness === "clear" ? "Clear" : "Worth watching"}
        </Chip>
        <span className="text-xs text-slate-500">{card.window === "season" ? "This season" : card.window}</span>
      </div>
      <h3 className="text-base font-semibold text-slate-100">{card.headline}</h3>
      <ActualExpected card={card} />
      <p className="text-sm text-slate-300">{card.body}</p>
      <p className={cx("text-xs", card.pastOnly ? "text-amber-300" : "text-slate-400")}>{card.record}</p>
    </article>
  );
}

/** Two bars on one scale: what happened and what was expected. */
function ActualExpected({ card }: { card: InsightCard }) {
  const max = Math.max(card.actual, card.expected) || 1;
  const unit = card.key === "points" ? "points" : card.key === "late_goals" || card.key === "finishing" || card.key === "goals_against" ? "goals" : "xG";
  const expectedUnit = card.key === "finishing" || card.key === "goals_against" ? "xG" : unit;
  const rows = [
    { label: "Actual", value: card.actual, unit, colour: card.verdict === "better" ? "#34d399" : "#fb7185" },
    { label: "Expected", value: card.expected, unit: expectedUnit, colour: "#64748b" },
  ];
  return (
    <svg viewBox="0 0 300 44" width="300" height="44" className="max-w-full" role="img" aria-label={`Actual ${card.actual}, expected ${card.expected}`}>
      {rows.map((r, i) => (
        <g key={r.label} transform={`translate(0 ${i * 22})`}>
          <text x="0" y="13" fill="#94a3b8" fontSize="11">
            {r.label}
          </text>
          <rect x="62" y="3" width={(r.value / max) * 170} height="13" rx="3" fill={r.colour} />
          <text x={68 + (r.value / max) * 170} y="13" fill="#e2e8f0" fontSize="11">
            {Number.isInteger(r.value) ? r.value : r.value.toFixed(1)} {r.unit}
          </text>
        </g>
      ))}
    </svg>
  );
}

function Recent({ data }: { data: ClubInsights }) {
  const scale = useMemo(
    () => Math.max(1, ...data.recent.flatMap((m) => [m.xgFor, m.xgAgainst, m.expectedFor, m.expectedAgainst])),
    [data.recent],
  );
  return (
    <Card>
      <SectionTitle>Last {data.recent.length} matches against what was expected before kickoff</SectionTitle>
      <Table>
        <thead>
          <tr>
            <Th>Date</Th>
            <Th>Opponent</Th>
            <Th className="text-right">Score</Th>
            <Th>Chances created (xG) against expected</Th>
            <Th>Chances allowed (xG) against expected</Th>
          </tr>
        </thead>
        <tbody>
          {data.recent
            .slice()
            .reverse()
            .map((m) => (
              <tr key={m.matchId}>
                <Td className="whitespace-nowrap text-slate-400">{m.date}</Td>
                <Td>
                  {m.opponent} <span className="text-xs text-slate-500">({m.atHome ? "home" : "away"})</span>
                </Td>
                <Td className="text-right tabular-nums">
                  {m.goalsFor}-{m.goalsAgainst}
                </Td>
                <Td>
                  <Gap actual={m.xgFor} expected={m.expectedFor} scale={scale} higherIsBetter />
                </Td>
                <Td>
                  <Gap actual={m.xgAgainst} expected={m.expectedAgainst} scale={scale} higherIsBetter={false} />
                </Td>
              </tr>
            ))}
        </tbody>
      </Table>
      <p className="mt-3 text-xs text-slate-500">
        The bar is what happened; the tick is what the rating expected before the match. Green is better than expected,
        red worse. One match says little on its own: chances vary a lot from match to match.
      </p>
    </Card>
  );
}

function Gap({ actual, expected, scale, higherIsBetter }: { actual: number; expected: number; scale: number; higherIsBetter: boolean }) {
  const good = higherIsBetter ? actual >= expected : actual <= expected;
  const w = 120;
  return (
    <span className="flex items-center gap-2">
      <svg width={w} height="14" aria-hidden="true">
        <rect x="0" y="3" width={w} height="8" rx="2" fill="#1e293b" />
        <rect x="0" y="3" width={(actual / scale) * w} height="8" rx="2" fill={good ? "#34d399" : "#fb7185"} />
        <rect x={(expected / scale) * w - 1} y="0" width="2" height="14" fill="#e2e8f0" />
      </svg>
      <span className="tabular-nums text-xs text-slate-300">
        {actual.toFixed(2)} <span className="text-slate-500">/ {expected.toFixed(2)}</span>
      </span>
    </span>
  );
}

