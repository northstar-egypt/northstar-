"use client";

/**
 * The explorer: every comparable player on two statistics at once, or a group's leaders.
 *
 * A scout rarely asks "how good is this one player". They ask who stands out on two things
 * together: shoots a lot and scores, passes a lot and completes them. This screen answers that
 * for any two of the statistics on the profile's radar. The Leaders tab answers the question
 * before it: with the same filters, the best players on each statistic, each with a percentile
 * among the whole group.
 *
 * Everything decided here is decided by the API (apps/api/app/services/explore.py): who is in
 * the group, who may be drawn, and whether there are enough players for median lines. The
 * screen draws what it is sent and repeats the API's note, so it never implies more than is
 * known. Opened from a profile (?focus=<id>), it takes that player's sport, gender and position
 * group and marks them.
 *
 * The Leaders list can be narrowed to the clubs of one governorate (?region=EG-AST). Only the
 * list is narrowed: each percentile is still among the whole group, across every governorate.
 */

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Shirt, kitFor, shirtText } from "@/components/brand";
import { Radar } from "@/components/charts";
import {
  HeatKey,
  HeatTable,
  PICK_COLOURS,
  PlayerPlot,
  Spread,
  aboveOnBoth,
  describe,
  unbeaten,
  type ExplorePoint,
} from "@/components/explore-charts";
import { Card, Chip, Field, SectionTitle, Skeleton, inputClass } from "@/components/ui";
import { GOVERNORATE_PATHS } from "@/components/egypt-map-data";
import { getLeaders, getScatter } from "@/lib/api";
import { cx, ordinal } from "@/lib/format";
import type { Leaders, Scatter, ScatterQuery } from "@/lib/types";

const SPORTS = [
  { value: "football", label: "Football" },
  { value: "table_tennis", label: "Table tennis" },
];
const GROUP_LABELS: Record<string, string> = {
  goalkeeper: "Goalkeepers",
  defender: "Defenders",
  midfielder: "Midfielders",
  forward: "Forwards",
};
const LIST_LENGTH = 15;
const GOVERNORATES = Object.entries(GOVERNORATE_PATHS)
  .map(([code, g]) => ({ code, name: g.name }))
  .sort((a, b) => a.name.localeCompare(b.name));

export default function ExplorePage() {
  const params = useSearchParams();
  // A link can set any filter (the assistant's "Open in Explore" does); unset ones are left to
  // the API's defaults.
  const [query, setQuery] = useState<ScatterQuery>(() => {
    const age = (key: string) => (params.get(key) === null ? undefined : Number(params.get(key)));
    return {
      focus: params.get("focus") ?? undefined,
      sport: params.get("sport") ?? undefined,
      gender: params.get("gender") ?? undefined,
      group: params.get("group") ?? undefined,
      ageFrom: age("ageFrom"),
      ageTo: age("ageTo"),
      x: params.get("x") ?? undefined,
      y: params.get("y") ?? undefined,
    };
  });
  const [data, setData] = useState<Scatter | null>(null);
  const [view, setView] = useState<"plot" | "leaders">(() =>
    params.get("view") === "leaders" ? "leaders" : "plot",
  );
  const [leaders, setLeaders] = useState<Leaders | null>(null);
  const [region, setRegion] = useState(() => params.get("region") ?? "");
  const [error, setError] = useState<string | null>(null);
  // A phone gets a squarer, smaller drawing, so its axis text stays readable when scaled.
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 640px)");
    const update = () => setNarrow(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    let alive = true;
    setError(null);
    getScatter(query)
      .then((s) => alive && setData(s))
      .catch((err) => alive && setError(err.message));
    return () => {
      alive = false;
    };
  }, [query]);

  // The leaders follow the filters the plot's response echoed, so both tabs always describe
  // the same group.
  useEffect(() => {
    if (view !== "leaders" || !data) return;
    let alive = true;
    setLeaders(null);
    getLeaders({
      sport: data.sport,
      gender: data.gender,
      group: data.group ?? "all",
      ageFrom: data.ageFrom ?? undefined,
      ageTo: data.ageTo ?? undefined,
      focus: data.focus ?? undefined,
      ownAge: false,
      region: region || undefined,
    })
      .then((l) => alive && setLeaders(l))
      .catch((err) => alive && setError(err.message));
    return () => {
      alive = false;
    };
  }, [view, data, region]);

  // Every control sends the filters the API last echoed, plus the one change, so a focus
  // player's sport and group stay put when only a statistic is changed.
  const change = (patch: ScatterQuery) => {
    setQuery({
      sport: data?.sport,
      gender: data?.gender,
      group: data?.group ?? "all",
      ageFrom: data?.ageFrom ?? undefined,
      ageTo: data?.ageTo ?? undefined,
      x: data?.x,
      y: data?.y,
      focus: data?.focus ?? undefined,
      // The first view of a player's link opens on their own ages; from here the viewer's
      // filters are what count, including clearing the ages to "any".
      ownAge: false,
      ...patch,
    });
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Explore players</h1>
          <p className="text-sm text-slate-400">
            {view === "plot"
              ? "Find who stands out on any two statistics, then put up to three of them side by side."
              : "The best players on each match statistic, among the group you pick."}
          </p>
        </div>
        <div className="flex rounded-md border border-slate-700 p-0.5" role="tablist">
          {(["plot", "leaders"] as const).map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={cx(
                "rounded px-3 py-1 text-sm",
                view === v ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200",
              )}
            >
              {v === "plot" ? "Plot" : "Leaders"}
            </button>
          ))}
          {/* Rates read from tagged events: its own page, with its own filters. */}
          <Link
            href="/explore/finishing"
            className="rounded px-3 py-1 text-sm text-slate-400 hover:text-slate-200"
          >
            Finishing
          </Link>
        </div>
      </div>

      <Card>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-7">
          <Field label="Sport">
            <select
              className={inputClass}
              value={data?.sport ?? query.sport ?? "football"}
              onChange={(e) => {
                setQuery({ sport: e.target.value });
              }}
            >
              {SPORTS.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Gender">
            <select
              className={inputClass}
              value={data?.gender ?? ""}
              disabled={!data || data.genders.length < 2}
              onChange={(e) => change({ gender: e.target.value, focus: undefined })}
            >
              {(data?.genders ?? []).map((g) => (
                <option key={g} value={g}>
                  {g === "male" ? "Men and boys" : "Women and girls"}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Position">
            <select
              className={inputClass}
              value={data?.group ?? "all"}
              disabled={!data || data.groups.length === 0}
              onChange={(e) => change({ group: e.target.value, x: undefined, y: undefined })}
            >
              <option value="all">Every position</option>
              {(data?.groups ?? []).map((g) => (
                <option key={g} value={g}>
                  {GROUP_LABELS[g] ?? g}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Age from">
            <input
              className={inputClass}
              type="number"
              min={0}
              max={60}
              placeholder="any"
              defaultValue={data?.ageFrom ?? ""}
              key={`from-${data?.ageFrom ?? ""}`}
              onBlur={(e) => change({ ageFrom: e.target.value === "" ? undefined : Number(e.target.value) })}
            />
          </Field>
          <Field label="Age to">
            <input
              className={inputClass}
              type="number"
              min={0}
              max={60}
              placeholder="any"
              defaultValue={data?.ageTo ?? ""}
              key={`to-${data?.ageTo ?? ""}`}
              onBlur={(e) => change({ ageTo: e.target.value === "" ? undefined : Number(e.target.value) })}
            />
          </Field>
          {view === "plot" ? (
          <>
          <Field label="Across">
            <select className={inputClass} value={data?.x ?? ""} onChange={(e) => change({ x: e.target.value })}>
              {(data?.stats ?? []).map((s) => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Up">
            <select className={inputClass} value={data?.y ?? ""} onChange={(e) => change({ y: e.target.value })}>
              {(data?.stats ?? []).map((s) => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </select>
          </Field>
          </>
          ) : (
          <Field label="Clubs in">
            <select className={inputClass} value={region} onChange={(e) => setRegion(e.target.value)}>
              <option value="">Every governorate</option>
              {GOVERNORATES.map((g) => (
                <option key={g.code} value={g.code}>
                  {g.name}
                </option>
              ))}
            </select>
          </Field>
          )}
        </div>
      </Card>

      {error ? (
        <Card>
          <p className="text-sm text-amber-300">{error}</p>
        </Card>
      ) : !data ? (
        <Skeleton className="h-96" />
      ) : view === "leaders" ? (
        leaders ? <LeaderBoards leaders={leaders} /> : <Skeleton className="h-96" />
      ) : (
        <Dashboard
          key={[data.sport, data.gender, data.group, data.focus].join()}
          data={data}
          onAxis={(key) => change({ y: key })}
          onAges={(ageFrom, ageTo) => change({ ageFrom, ageTo })}
          narrow={narrow}
        />
      )}
    </div>
  );
}

const PICKS = PICK_COLOURS.length;

const AGES: { label: string; from?: number; to?: number }[] = [
  { label: "Every age" },
  { label: "Under 15", to: 14 },
  { label: "15 to 17", from: 15, to: 17 },
  { label: "18 and over", from: 18 },
];

/** How strongly two statistics go together, in words. The number is printed beside it. */
function together(r: number): string {
  const size = Math.abs(r);
  if (size < 0.2) return "Hardly related: being good at one says little about the other";
  const word = size < 0.5 ? "Loosely related" : "Closely related";
  return r > 0 ? `${word}: they rise together` : `${word}: as one rises the other falls`;
}

/** The plot, the players picked on it, and the same players across every statistic. */
function Dashboard({ data, onAxis, onAges, narrow }: {
  data: Scatter;
  onAxis: (key: string) => void;
  onAges: (from: number | undefined, to: number | undefined) => void;
  narrow: boolean;
}) {
  const [picks, setPicks] = useState<string[]>(data.focus ? [data.focus] : []);
  const [name, setName] = useState("");
  const [sort, setSort] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);

  const x = data.stats.find((s) => s.key === data.x) ?? data.stats[0];
  const y = data.stats.find((s) => s.key === data.y) ?? data.stats[0];
  const byId = useMemo(() => new Map(data.points.map((p) => [p.playerId, p])), [data]);
  // A pick the new ages leave out is not on the plot, so it is not compared either.
  const picked = picks.map((id) => byId.get(id)).filter((p): p is ExplorePoint => p !== undefined);
  const pickedIds = picked.map((p) => p.playerId);
  const toggle = (id: string) =>
    setPicks(pickedIds.includes(id) ? pickedIds.filter((p) => p !== id) : [...pickedIds, id].slice(-PICKS));

  const marked = useMemo(() => {
    const wanted = name.trim().toLowerCase();
    if (wanted.length < 2) return new Set<string>();
    return new Set(data.points.filter((p) => p.fullName.toLowerCase().includes(wanted)).map((p) => p.playerId));
  }, [data, name]);

  const best = useMemo(() => unbeaten(data.points, x.higherIsBetter, y.higherIsBetter), [data, x, y]);
  const both = data.medians ? aboveOnBoth(data.points, data.medians, x.higherIsBetter, y.higherIsBetter) : null;

  const sorted = sort ?? data.y;
  const listed = useMemo(() => {
    const stat = data.stats.find((s) => s.key === sorted);
    const value = (p: ExplorePoint) => p.values[sorted];
    return data.points
      .filter((p) => value(p) != null)
      .sort((a, b) => (stat?.higherIsBetter === false ? value(a) - value(b) : value(b) - value(a)));
  }, [data, sorted]);

  if (data.points.length === 0) {
    return (
      <Card>
        <p className="text-slate-300">No players here you may open.</p>
        <p className="mt-2 text-xs text-slate-500">{data.note}</p>
      </Card>
    );
  }

  const spreads = data.distributions;
  return (
    <div className="flex flex-col gap-12">
      <Card>
        <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <p className="max-w-2xl text-slate-300">{data.points.length} shown of {data.population}.</p>
          <div className="w-full sm:w-64">
            <Field label="Find a player on the plot">
              <input className={inputClass} value={name} placeholder="Type part of a name" onChange={(e) => setName(e.target.value)} />
            </Field>
          </div>
        </div>
        <div className="mb-5 flex flex-wrap items-center gap-2">
          {AGES.map((a) => (
            <Chip
              key={a.label}
              active={(data.ageFrom ?? undefined) === a.from && (data.ageTo ?? undefined) === a.to}
              onClick={() => onAges(a.from, a.to)}
            >
              {a.label}
            </Chip>
          ))}
          {data.ageFrom === null && data.ageTo === null ? (
            <span className="text-sm text-slate-400">
              Children and adults are mixed here, and each plays against their own age. Pick an age to compare like with
              like.
            </span>
          ) : null}
        </div>
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="min-w-0">
            <PlayerPlot points={data.points} x={x} y={y} medians={data.medians} picks={pickedIds} marked={marked} onPick={toggle} narrow={narrow} />
            <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-400">
              <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-gold" />nobody shown beats them on both</li>
              <li className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-slate-500" />everyone else</li>
              {data.medians ? <li className="flex items-center gap-1.5"><span className="w-4 border-t border-dashed border-slate-400" />the middle of the group</li> : null}
            </ul>
          </div>
          <Picked picked={picked} data={data} best={best} onToggle={toggle} />
        </div>
        <dl className="mt-8 grid gap-6 border-t border-slate-700 pt-6 sm:grid-cols-3">
          {both ? <Fact value={String(both.length)} label={`of ${data.points.length} are above the middle on both`} /> : null}
          <Fact value={String(best.length)} label={`${best.length === 1 ? "is" : "are"} beaten by nobody on both: ${nameSome(best)}`} />
          {data.relation !== null ? (
            <Fact value={data.relation.toFixed(2)} label={`${together(data.relation)} (rank correlation, from -1 to 1)`} />
          ) : null}
        </dl>
        <p className="mt-6 text-xs text-slate-500">{data.note}</p>
      </Card>

      {spreads.length ? (
        <Card>
          <SectionTitle>How the group spreads</SectionTitle>
          <p className="mb-5 max-w-2xl text-sm text-slate-400">
            Each bar is how many players are at that level, everyone in the group counted. Choose one to put it up the
            side of the plot.
          </p>
          <div className="grid grid-cols-2 gap-x-6 gap-y-7 md:grid-cols-3 xl:grid-cols-4">
            {spreads.map((d) => {
              const stat = data.stats.find((s) => s.key === d.key);
              return stat ? (
                <Spread key={d.key} spread={d} stat={stat} picks={picked} active={d.key === data.x || d.key === data.y} onSelect={() => onAxis(d.key)} />
              ) : null;
            })}
          </div>
        </Card>
      ) : null}

      <Card>
        <SectionTitle action={<HeatKey />}>Every player, every statistic</SectionTitle>
        <p className="mb-4 max-w-2xl text-sm text-slate-400">
          Percentiles in the group: 80 means better than 80 of every 100 players in it. Choose a heading to sort by it, or + to compare
          a player.
        </p>
        <HeatTable
          points={showAll ? listed : listed.slice(0, LIST_LENGTH)}
          stats={data.stats}
          sort={sorted}
          onSort={setSort}
          picks={pickedIds}
          onPick={toggle}
        />
        {listed.length > LIST_LENGTH && !showAll ? (
          <button className="mt-3 text-sm text-brand-300 hover:underline" onClick={() => setShowAll(true)}>
            Show all {listed.length}
          </button>
        ) : null}
      </Card>
    </div>
  );
}

function nameSome(points: ExplorePoint[]): string {
  const names = points.slice(0, 3).map((p) => p.fullName);
  return points.length > 3 ? `${names.join(", ")} and ${points.length - 3} more` : names.join(", ");
}

function Fact({ value, label }: { value: string; label: string }) {
  return (
    <div className="flex flex-col-reverse justify-end">
      <dt className="mt-1 text-sm text-slate-400">{label}</dt>
      <dd className="display text-5xl tabular-nums">{value}</dd>
    </div>
  );
}

/** Up to three players from the plot, side by side on every statistic. */
function Picked({ picked, data, best, onToggle }: {
  picked: ExplorePoint[];
  data: Scatter;
  best: ExplorePoint[];
  onToggle: (id: string) => void;
}) {
  // A radar needs a percentile to draw; statistics the group is too small for are left off it.
  const axes = data.stats.filter((s) => data.distributions.some((d) => d.key === s.key));
  return (
    <aside aria-label="Players compared" className="min-w-0">
      <h3 className="mb-3">Compare</h3>
      {picked.length === 0 ? (
        <>
          <p className="text-sm text-slate-400">Pick up to {PICKS} players on the plot. To start, the ones nobody beats on both:</p>
          <ul className="mt-3 flex flex-col">
            {best.slice(0, 6).map((p) => (
              <li key={p.playerId}>
                <button type="button" onClick={() => onToggle(p.playerId)} className="flex w-full items-center gap-3 border-b border-slate-800 py-2 text-start hover:bg-slate-900">
                  <Shirt size={34} kit={kitFor(p.tier)} big={shirtText(p.position, p.fullName)} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold text-white"><bdi>{p.fullName}</bdi></span>
                    <span className="block truncate text-xs text-slate-500">{describe(p)}</span>
                  </span>
                  <span aria-hidden className="text-lg text-slate-400">+</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <ul className="flex flex-col">
            {picked.map((p, i) => (
              <li key={p.playerId} className="flex items-center gap-3 border-b border-slate-800 py-2">
                <span className="grid h-6 w-6 shrink-0 place-items-center text-xs font-bold text-white" style={{ background: PICK_COLOURS[i] }}>{i + 1}</span>
                <span className="min-w-0 flex-1">
                  <Link href={`/players/${p.playerId}`} className="block truncate font-semibold text-white hover:underline"><bdi>{p.fullName}</bdi></Link>
                  <span className="block truncate text-xs text-slate-500">{describe(p)}</span>
                </span>
                <button type="button" aria-label={`Remove ${p.fullName}`} onClick={() => onToggle(p.playerId)} className="px-2 text-lg text-slate-400 hover:text-white">&times;</button>
              </li>
            ))}
          </ul>
          <div className="mt-4">
            <Radar axes={axes} series={picked.map((p) => ({ name: p.fullName, values: p.percentiles }))} size={270} labelSize={12} />
            <p className="mt-1 text-xs text-slate-500">Percentiles in this group. The edge is the best, the rings are 25, 50 and 75.</p>
          </div>
        </>
      )}
    </aside>
  );
}

/** One card per statistic: its median, its leaders, and where the focus player stands. */
function LeaderBoards({ leaders }: { leaders: Leaders }) {
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <p className="text-sm text-slate-300">
          {leaders.region
            ? `${leaders.listed} at clubs in ${GOVERNORATE_PATHS[leaders.region]?.name ?? leaders.region}, ranked among ${leaders.population}.`
            : `${leaders.shown} you may open, of ${leaders.population}.`}
        </p>
        <p className="mt-1 text-xs text-slate-500">{leaders.note}</p>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        {leaders.boards.map((b) => {
          const focusListed = b.focus && b.leaders.some((l) => l.playerId === b.focus?.playerId);
          return (
            <Card key={b.key}>
              <SectionTitle>
                {b.label} ({b.unit}){b.higherIsBetter ? "" : ", lower is better"}
              </SectionTitle>
              {b.median == null ? (
                <p className="text-sm text-slate-500">
                  No leaders: too few players have this on record, or they all have the same value.
                </p>
              ) : (
                <>
                  <p className="mb-2 text-xs text-slate-500">
                    Median {b.median} among {b.comparedWith} players, the white line on each bar.
                  </p>
                  {b.leaders.length === 0 ? (
                    <p className="text-sm text-slate-500">
                      {leaders.region
                        ? `None of them is at a club in ${GOVERNORATE_PATHS[leaders.region]?.name ?? leaders.region} and yours to open.`
                        : "None of them are players you may open."}
                    </p>
                  ) : (
                    <ol className="flex flex-col gap-3 text-sm">
                      {b.leaders.map((l, i) => (
                        <li key={l.playerId} className={cx("min-w-0", l.playerId === leaders.focus && "bg-gold/10")}>
                          <span className="flex items-baseline justify-between gap-3">
                            <span className="min-w-0 truncate">
                              <span className="me-2 inline-block w-4 text-slate-500">{i + 1}</span>
                              <Link href={`/players/${l.playerId}`} className="font-semibold text-white hover:underline">
                                <bdi>{l.fullName}</bdi>
                              </Link>
                              <span className="ms-2 text-xs text-slate-500">
                                {l.position ? `${l.position}, ` : ""}
                                {l.ageLabel}
                              </span>
                            </span>
                            <span className="shrink-0 tabular-nums">
                              <span className="font-semibold text-white">{l.value}</span>
                              <span className="ms-2 inline-block w-10 text-end text-slate-400">{ordinal(l.percentile)}</span>
                            </span>
                          </span>
                          <LeaderBar value={l.value} median={b.median ?? 0} max={Math.max(b.median ?? 0, ...b.leaders.map((o) => o.value))} />
                        </li>
                      ))}
                    </ol>
                  )}
                  {b.focus && !focusListed ? (
                    <p className="mt-2 rounded bg-amber-500/10 px-1 text-sm text-slate-300">
                      <bdi>{b.focus.fullName}</bdi> is {ordinal(b.focus.rank ?? 0)} of the players you may open:{" "}
                      {b.focus.value}, {ordinal(b.focus.percentile)} percentile.
                    </p>
                  ) : null}
                </>
              )}
            </Card>
          );
        })}
      </div>
    </div>
  );
}

function LeaderBar({ value, median, max }: { value: number; median: number; max: number }) {
  const share = (v: number) => `${max > 0 ? Math.max(0, (v / max) * 100) : 0}%`;
  return (
    <span className="relative ms-6 mt-1.5 block h-2 bg-slate-800" aria-hidden="true">
      <span className="block h-full bg-brand-500" style={{ width: share(value) }} />
      <span className="absolute -inset-y-1 w-0.5 bg-white" style={{ insetInlineStart: `calc(${share(median)} - 1px)` }} />
    </span>
  );
}
