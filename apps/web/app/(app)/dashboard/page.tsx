"use client";

/**
 * The coach's home. See docs/wireframes/02-coach-dashboard.html.
 *
 * Football first. The screen opens with what the coach's players are good at: each player's
 * strongest skill against his own age and position group, the radar's own percentile (app/
 * services/radar.py), so the dashboard and the profile never disagree. Then who the models
 * think is a late bloomer, then the squad, ranked by that strength. Height is not football
 * ability; it is kept for what it is good for, telling an early developer from a late one, and
 * measuring day sits at the bottom as the tool it is.
 *
 * There is no "improving fastest" list. Checked on the generated data (ml/README.md,
 * "Football skill"), a player's change in output between two windows of a few matches each did
 * not follow his real development, so such a list would rank noise.
 *
 * Nothing on it is computed here: strengths, flags and the plan are the API's.
 */

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  Avatar,
  Button,
  Card,
  Chip,
  Empty,
  ErrorState,
  SectionTitle,
  Skeleton,
  Stat,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { getMeasuringPlan, getSquad, logMeasurement, writeRefusal, type MeasurementWarning } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { STALE_DAYS, cx, daysLabel, flagsByType, isStale, times } from "@/lib/format";
import { ROLE_IDENTITY } from "@/lib/roles";
import type { MeasuringPlan, SquadRow } from "@/lib/types";

const coach = ROLE_IDENTITY.coach;

type Filter = "all" | "overdue" | "consent" | "flagged" | "readings";

export default function DashboardPage() {
  const { user } = useAuth();
  const [rows, setRows] = useState<SquadRow[] | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  // Bumped after a reading is saved, so the squad's numbers catch up.
  const [version, setVersion] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoadError(null);
    getSquad().then((r) => alive && setRows(r)).catch(error => {
      if (alive) setLoadError(error instanceof Error ? error.message : "The squad is unavailable.");
    });
    return () => {
      alive = false;
    };
  }, [version]);

  const counts = useMemo(() => {
    if (!rows) return { overdue: 0, consent: 0, flagged: 0, readings: 0 };
    return {
      overdue: rows.filter((r) => isStale(r.daysSinceLastLog)).length,
      consent: rows.filter((r) => !r.consentComplete).length,
      flagged: rows.filter((r) => r.flags.some((f) => f.type !== "consent")).length,
      readings: rows.filter((r) => r.heightReadingsNeeded > 0).length,
    };
  }, [rows]);

  const visible = useMemo(() => {
    if (!rows) return [];
    const filtered = rows.filter((r) => {
      if (filter === "overdue") return isStale(r.daysSinceLastLog);
      if (filter === "consent") return !r.consentComplete;
      if (filter === "flagged") return r.flags.some((f) => f.type !== "consent");
      if (filter === "readings") return r.heightReadingsNeeded > 0;
      return true;
    });
    // The measuring filters are a work queue: stalest first. Otherwise football first: the
    // strongest players at the top.
    if (filter === "overdue" || filter === "readings") {
      return [...filtered].sort((a, b) => (b.daysSinceLastLog ?? 9999) - (a.daysSinceLastLog ?? 9999));
    }
    return [...filtered].sort((a, b) => (b.strength?.percentile ?? -1) - (a.strength?.percentile ?? -1));
  }, [rows, filter]);

  if (loadError) return <ErrorState title="Could not load your squad" onRetry={() => setVersion(v => v + 1)}>{loadError}</ErrorState>;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className={cx("text-3xl font-bold tracking-tight", coach.text)}>
            {coach.greeting(user?.fullName?.split(" ")[0] ?? null)}
          </h1>
          <p className="mt-1 text-slate-400">{coach.tagline}</p>
          <p className="text-sm text-slate-500">
            {user?.organizationName}
            {rows ? `, ${rows.length} players` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/compare">
            <Button variant="ghost">Compare players</Button>
          </Link>
          <Link href="/players/import">
            <Button variant="ghost">Import from spreadsheet</Button>
          </Link>
          <Link href="/matches/tag">
            <Button variant="ghost">Tag a match</Button>
          </Link>
          <Link href="/players/new">
            <Button variant="primary">Add player</Button>
          </Link>
        </div>
      </div>

      {rows ? (
        <div className="grid gap-5 md:grid-cols-2">
          <Standouts rows={rows} />
          <Noticed rows={rows} />
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {rows ? (
          <>
            <Stat label="Squad size" value={rows.length} />
            <Stat
              label="Played in the last 90 days"
              value={rows.filter((r) => r.matchesLast90Days > 0).length}
              hint={`of ${rows.length}`}
            />
            <Stat
              label="Consent missing"
              value={counts.consent}
              tone={counts.consent > 0 ? "warn" : "good"}
            />
            {/* A coach cannot review flags; the federation does (the integrity board). */}
            <Stat label="Open flags" value={counts.flagged} hint="reviewed by the federation" />
          </>
        ) : (
          Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[5.5rem]" />)
        )}
      </div>

      {rows && (counts.overdue > 0 || counts.consent > 0 || counts.flagged > 0 || counts.readings > 0) ? (
        <Card className="border-amber-900/50 bg-amber-950/20">
          <SectionTitle>Needs you first</SectionTitle>
          <div className="flex flex-wrap gap-2">
            {counts.overdue > 0 ? (
              <Chip tone="warn" onClick={() => setFilter("overdue")} active={filter === "overdue"}>
                {counts.overdue} not measured in {STALE_DAYS} days
              </Chip>
            ) : null}
            {counts.consent > 0 ? (
              <Chip tone="warn" onClick={() => setFilter("consent")} active={filter === "consent"}>
                {counts.consent} minors without guardian consent
              </Chip>
            ) : null}
            {counts.flagged > 0 ? (
              <Chip tone="warn" onClick={() => setFilter("flagged")} active={filter === "flagged"}>
                {counts.flagged} flagged by the models
              </Chip>
            ) : null}
            {counts.readings > 0 ? (
              <Chip tone="warn" onClick={() => setFilter("readings")} active={filter === "readings"}>
                {counts.readings} {counts.readings === 1 ? "needs" : "need"} more height readings
              </Chip>
            ) : null}
            {filter !== "all" ? (
              <Chip onClick={() => setFilter("all")}>clear filter</Chip>
            ) : null}
          </div>
          {filter === "readings" ? (
            <p className="mt-3 max-w-2xl text-xs text-slate-400">
              The late-bloomer check needs a growth rate, and a growth rate needs several height
              readings. In the backtest it could not flag any late bloomer measured fewer times,
              and more than half of them were. Measure these players now and every few months.
            </p>
          ) : null}
        </Card>
      ) : null}

      <Card>
        <SectionTitle
          action={
            <span className="text-xs text-slate-500">
              {filter === "overdue" || filter === "readings"
                ? "sorted by longest since last measurement"
                : "sorted by strongest skill against their age group"}
            </span>
          }
        >
          {filter === "all" ? "All players" : `Filtered, ${visible.length} players`}
        </SectionTitle>

        {!rows ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <Empty>Nothing here. That is a good state, not a bug.</Empty>
        ) : (
          <>
          {/* Phones: one card per player, so the flags are on screen without swiping a table
              sideways. The table below is for wider screens. */}
          <ul className="flex flex-col divide-y divide-slate-800 sm:hidden">
            {visible.map((r) => (
              <li key={r.player.id} className="flex flex-col gap-1.5 py-3">
                <div className="flex items-start justify-between gap-3">
                  <Link
                    href={`/players/${r.player.id}`}
                    className="font-semibold text-slate-100 hover:text-sky-300 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-400"
                  >
                    <bdi>{r.player.fullName}</bdi>
                  </Link>
                  <StrengthBadge row={r} />
                </div>
                <p className="text-xs text-slate-400 tabular-nums">
                  {[r.player.position, r.ageLabel, `${r.matchesLast90Days} matches in 90 days`]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {r.strength ? <p className="text-xs text-slate-300">{strengthLine(r.strength)}</p> : null}
                <RowChips row={r} />
              </li>
            ))}
          </ul>
          <div className="hidden sm:block">
          <Table>
            <thead>
              <tr>
                <Th />
                <Th>Player</Th>
                <Th>Pos</Th>
                <Th>Age</Th>
                <Th>Strongest skill</Th>
                <Th>Matches, 90 days</Th>
                <Th>Flags</Th>
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.player.id} className="hover:bg-slate-900/40">
                  <Td className="w-9">
                    <Avatar size={28} name={r.player.fullName} />
                  </Td>
                  <Td>
                    <Link
                      href={`/players/${r.player.id}`}
                      className="font-semibold text-slate-100 hover:text-sky-300 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-400"
                    >
                      <bdi>{r.player.fullName}</bdi>
                    </Link>
                  </Td>
                  <Td>{r.player.position}</Td>
                  <Td className="tabular-nums">{r.ageLabel}</Td>
                  <Td>
                    {r.strength ? (
                      <span className="flex items-center gap-2">
                        <StrengthBadge row={r} />
                        <span className="text-slate-300">{r.strength.label}</span>
                      </span>
                    ) : (
                      <span className="text-xs text-slate-500">not enough matches yet</span>
                    )}
                  </Td>
                  <Td className="tabular-nums">{r.matchesLast90Days}</Td>
                  <Td>
                    <RowChips row={r} />
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
          </div>
          </>
        )}
      </Card>

      {rows ? <MeasuringDay rows={rows} onSaved={() => setVersion((v) => v + 1)} /> : null}
    </div>
  );
}

/** "Better than 92% of midfielders, boys aged 15": the population without its count. */
function strengthLine(s: NonNullable<SquadRow["strength"]>): string {
  return `${s.label}: ${s.value} ${s.unit}, better than ${s.percentile}% of ${s.population.split(":")[0]}`;
}

/** The strongest skill's percentile as a small badge, coloured by how high it is. */
function StrengthBadge({ row }: { row: SquadRow }) {
  if (!row.strength) return null;
  const p = row.strength.percentile;
  return (
    <span
      title={strengthLine(row.strength)}
      className={cx(
        "inline-flex min-w-[2.5rem] justify-center rounded-md px-1.5 py-0.5 text-xs font-semibold tabular-nums",
        p >= 90 ? "bg-emerald-500/20 text-emerald-300" : p >= 70 ? "bg-sky-500/20 text-sky-300" : "bg-slate-700/60 text-slate-300",
      )}
    >
      {p}
    </span>
  );
}

/** The marks a squad row carries, the same in the phone list and the table. */
function RowChips({ row }: { row: SquadRow }) {
  if (row.heightReadingsNeeded === 0 && row.flags.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1">
      {row.heightReadingsNeeded > 0 ? (
        <Chip tone="warn">
          {row.heightReadingsNeeded} more height{" "}
          {row.heightReadingsNeeded === 1 ? "reading" : "readings"} needed
        </Chip>
      ) : null}
      {flagsByType(row.flags).map((f) => (
        <Chip key={f.type} tone={f.type === "consent" ? "warn" : "brand"}>
          {f.label}
          {times(f.count)}
        </Chip>
      ))}
    </div>
  );
}

const today = () => new Date().toISOString().slice(0, 10);

/**
 * Measuring day: the players the measuring plan picks for today, each with why and a height
 * box. The plan is the optimiser graded in ml/README.md, "Who to measure next": for the same
 * number of readings it caught more of the late bloomers a size cut would release than
 * measuring the longest-waiting first, which is what this card used to do. The coach says how
 * many they can measure; the plan says who. The list is fixed until that number changes, so a
 * row does not jump away the moment it is saved; it shows what was saved instead.
 */
function MeasuringDay({ rows, onSaved }: { rows: SquadRow[]; onSaved: () => void }) {
  const [capacity, setCapacity] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [plan, setPlan] = useState<MeasuringPlan | null | "error">(null);
  const [measuredAt, setMeasuredAt] = useState(today);
  const [saved, setSaved] = useState<Record<string, number>>({});

  useEffect(() => {
    let alive = true;
    getMeasuringPlan(capacity ?? undefined)
      .then((p) => {
        if (!alive) return;
        setPlan(p);
        setDraft(String(p.capacity));
      })
      .catch(() => alive && setPlan("error"));
    return () => {
      alive = false;
    };
  }, [capacity]);

  const byId = useMemo(() => new Map(rows.map((r) => [r.player.id, r])), [rows]);

  if (plan === null) return <Skeleton className="h-40" />;
  if (plan === "error") {
    return (
      <Card className={cx("border-l-4", coach.border)}>
        <h2 className="text-lg font-semibold">Measuring day</h2>
        <p className="mt-1 text-sm text-slate-400">The measuring plan could not be loaded. The squad below is sorted by longest since the last reading.</p>
      </Card>
    );
  }
  const planned = plan.players.filter((p) => byId.has(p.player.id));
  const left = planned.filter((p) => saved[p.player.id] == null).length;

  function applyCapacity() {
    const value = Math.max(0, Math.min(plan === null || plan === "error" ? 0 : plan.squad, Math.round(Number(draft))));
    if (Number.isFinite(value) && value !== (plan as MeasuringPlan).capacity) setCapacity(value);
  }

  return (
    <Card className={cx("border-l-4", coach.border)}>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Measuring day</h2>
          <p className="text-sm text-slate-400">
            {planned.length === 0
              ? "Nobody to measure today."
              : left === 0
                ? "All done. Thank you."
                : `${left} of ${planned.length} still to measure. Type a height and press Save.`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-xs text-slate-400">
            Players I can measure today
            <input
              inputMode="numeric"
              value={draft}
              onChange={(e) => setDraft(e.target.value.replace(/[^0-9]/g, ""))}
              onBlur={applyCapacity}
              onKeyDown={(e) => {
                if (e.key === "Enter") applyCapacity();
              }}
              aria-label="How many players you can measure today"
              className="w-14 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-right text-sm tabular-nums text-slate-100"
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-400">
            Measured on
            <input
              type="date"
              value={measuredAt}
              max={today()}
              onChange={(e) => setMeasuredAt(e.target.value)}
              className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100"
            />
          </label>
        </div>
      </div>
      <p className="mb-2 text-xs text-slate-500">
        Chosen by NorthStar&apos;s measuring plan: young, small and under-measured players first, and
        nobody left more than six months without a reading. In the backtest it caught more late
        bloomers than measuring the longest-waiting first, for the same number of readings.{" "}
        {plan.suggested > 0 ? `${plan.suggested} a session measures everyone about every three months.` : null}
        {plan.withoutConsent > 0
          ? ` ${plan.withoutConsent} ${plan.withoutConsent === 1 ? "player is" : "players are"} not planned: analytics consent is not in effect.`
          : null}
      </p>
      <ul className="flex flex-col divide-y divide-slate-800">
        {planned.map((p) => {
          const row = byId.get(p.player.id) as SquadRow;
          return (
            <MeasureRow
              key={p.player.id}
              row={row}
              reasons={p.reasons}
              measuredAt={measuredAt}
              saved={saved[p.player.id] ?? null}
              onSaved={(value) => {
                setSaved((now) => ({ ...now, [p.player.id]: value }));
                onSaved();
              }}
            />
          );
        })}
      </ul>
    </Card>
  );
}

function MeasureRow({
  row,
  reasons,
  measuredAt,
  saved,
  onSaved,
}: {
  row: SquadRow;
  /** Why the measuring plan chose this player. */
  reasons?: string[];
  measuredAt: string;
  saved: number | null;
  onSaved: (value: number) => void;
}) {
  const [height, setHeight] = useState("");
  const [busy, setBusy] = useState(false);
  const [warnings, setWarnings] = useState<MeasurementWarning[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function save(acknowledgeWarnings: boolean) {
    const value = Number(height);
    setBusy(true);
    setProblem(null);
    try {
      await logMeasurement(row.player.id, {
        measuredAt,
        metrics: [{ metric: "height_cm", value, unit: "cm", confidence: "measured" }],
        acknowledgeWarnings,
      });
      setWarnings(null);
      onSaved(value);
    } catch (error) {
      const refusal = writeRefusal(error);
      if (refusal?.kind === "confirm") setWarnings(refusal.warnings);
      else if (refusal?.kind === "fix") setProblem(refusal.problems[0] ?? refusal.message);
      else setProblem("Not saved: the server could not be reached. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <Avatar size={36} name={row.player.fullName} />
          <div className="min-w-0">
            <Link href={`/players/${row.player.id}`} className="block truncate font-semibold text-slate-100 hover:underline">
              <bdi>{row.player.fullName}</bdi>
            </Link>
            <p className="text-xs tabular-nums text-slate-500">
              {[row.ageLabel, row.heightCm ? `last ${row.heightCm} cm` : "no height yet"].join(" · ")}
              {" · "}
              <span className={cx(isStale(row.daysSinceLastLog) && "text-amber-400")}>
                measured {daysLabel(row.daysSinceLastLog)}
              </span>
            </p>
            {reasons && reasons.length ? (
              <p className="text-xs text-slate-400">{reasons.join("; ")}</p>
            ) : null}
          </div>
        </div>
        {saved != null ? (
          <span className={cx("text-sm font-semibold tabular-nums", coach.text)}>Saved {saved} cm</span>
        ) : (
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (height) void save(false);
            }}
          >
            <input
              inputMode="decimal"
              placeholder="cm"
              value={height}
              onChange={(e) => {
                setHeight(e.target.value);
                setWarnings(null);
                setProblem(null);
              }}
              aria-label={`Height of ${row.player.fullName} in cm`}
              className="w-24 rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-right text-sm tabular-nums text-slate-100"
            />
            <Button type="submit" size="sm" variant="primary" disabled={busy || !height}>
              Save
            </Button>
          </form>
        )}
      </div>
      {warnings ? (
        <div className="rounded-md border border-amber-900/60 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
          {warnings.map((w) => (
            <p key={w.metric}>{w.message}</p>
          ))}
          <div className="mt-2 flex gap-2">
            <Button size="sm" disabled={busy} onClick={() => save(true)}>
              It is right, save it
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setWarnings(null)}>
              Let me fix it
            </Button>
          </div>
        </div>
      ) : null}
      {problem ? <p className="text-xs text-rose-300">{problem}</p> : null}
    </li>
  );
}

/**
 * What the squad is good at: each player's strongest skill against his own age and position
 * group, best first. The API gives none for a player without enough matches on record.
 */
function Standouts({ rows }: { rows: SquadRow[] }) {
  const best = rows
    .filter((r) => r.strength)
    .sort((a, b) => (b.strength?.percentile ?? 0) - (a.strength?.percentile ?? 0))
    .slice(0, 5);
  return (
    <Card>
      <h2 className="text-lg font-semibold">Standouts</h2>
      <p className="mb-3 text-xs text-slate-500">
        Each player&apos;s best skill per 90 minutes, against players of the same age and position. The same numbers as
        the profile&apos;s radar.
      </p>
      {best.length === 0 ? (
        <p className="text-sm text-slate-400">Not enough matches on record yet to compare anyone.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {best.map((r) => (
            <li key={r.player.id} className="flex items-start justify-between gap-3">
              <span className="min-w-0">
                <Link href={`/players/${r.player.id}`} className="truncate text-slate-200 hover:underline">
                  <bdi>{r.player.fullName}</bdi>
                </Link>
                <span className="block text-xs text-slate-500">{strengthLine(r.strength!)}</span>
              </span>
              <StrengthBadge row={r} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Late-bloomer flags on the coach's own players: good news, told as such. */
function Noticed({ rows }: { rows: SquadRow[] }) {
  const bloomers = rows.filter((r) => r.flags.some((f) => f.type === "late_bloomer"));
  return (
    <Card>
      <h2 className="text-lg font-semibold">What the models noticed</h2>
      <p className="mb-3 text-xs text-slate-500">
        A late bloomer is short for their age group but still growing well: behind in growth, not in ability. Worth
        patience. Federation staff review every flag.
      </p>
      {bloomers.length === 0 ? (
        <p className="text-sm text-slate-400">No late bloomers flagged in your squad.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {bloomers.map((r) => (
            <li key={r.player.id} className="flex items-center justify-between gap-3">
              <Link href={`/players/${r.player.id}`} className="min-w-0 truncate text-slate-200 hover:underline">
                <bdi>{r.player.fullName}</bdi>
                <span className="ml-2 text-xs text-slate-500">{r.ageLabel}</span>
              </Link>
              <Chip tone="good">late bloomer</Chip>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
