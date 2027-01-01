"use client";

/**
 * Comparison. See docs/wireframes/06-comparison.html.
 *
 * The toggle between comparing by birthday and comparing by maturity is the screen, not a
 * feature on it. Every academy that cuts a player in the wrong month does it because they only
 * ever saw the first view.
 *
 * The rule that matters most here: where two estimates differ by less than their uncertainty,
 * the interface reports that they are indistinguishable instead of ranking them. Drawing one as
 * better would be the exact failure this product exists to fix.
 */

import { useEffect, useMemo, useState } from "react";
import { OverlaidGrowth, RADAR_COLOURS, Radar } from "@/components/charts";
import {
  Avatar,
  Banner,
  Button,
  Card,
  Chip,
  Empty,
  SectionTitle,
  Skeleton,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { useRouter, useSearchParams } from "next/navigation";
import { PlayerLine } from "@/components/player-line";
import { getComparison, getRadar, getScoutHome, search } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cx, num, ordinal } from "@/lib/format";
import type { Comparison, ComparisonSeasons, PlayerRadar, ScoutHome, SearchResult } from "@/lib/types";

/** The API compares two to four players (routers/comparison.py, MAX_PLAYERS). */
const MAX_PLAYERS = 4;

export default function ComparePage() {
  const [basis, setBasis] = useState<"age" | "maturity">("age");
  const [data, setData] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Players come from the query string, which is what the player profile's Compare button
  // builds: /compare?players=<id>&players=<id>, or a single comma-separated value.
  const params = useSearchParams();
  const playerIds = useMemo(() => {
    const raw = params.getAll("players").flatMap((value) => value.split(","));
    return Array.from(new Set(raw.map((value) => value.trim()).filter(Boolean)));
  }, [params]);

  // Adding or removing a player rewrites the address, so a comparison can still be shared or
  // bookmarked, and the effect below loads it like any other.
  const router = useRouter();
  const setPlayers = (ids: string[]) =>
    router.replace(ids.length ? `/compare?players=${ids.map(encodeURIComponent).join(",")}` : "/compare");

  useEffect(() => {
    let alive = true;
    setData(null);
    setError(null);

    if (playerIds.length < 2) {
      setError(
        playerIds.length === 0
          ? "Add two to four players to compare: search for them below, or use Compare on a profile or in search."
          : "Comparison needs at least two players. Add another below.",
      );
      return;
    }

    getComparison(playerIds, basis)
      .then((c) => alive && setData(c))
      .catch((err) => alive && setError(err.message));
    return () => {
      alive = false;
    };
  }, [basis, playerIds]);

  // Whether any player has a measurement or a growth reading to show.
  const measured =
    !!data &&
    (data.metrics.some((m) => m.values.some((v) => v != null)) ||
      data.growth.some((g) => g.points.length > 0));

  if (error) {
    return (
      <div className="flex flex-col gap-4">
        <h1>Compare players</h1>
        <Card>
          <p className="text-sm text-slate-400">{error}</p>
        </Card>
        {playerIds.length > 0 ? (
          <Card className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className="text-slate-400">
              {playerIds.length} player{playerIds.length === 1 ? "" : "s"} chosen so far.
            </span>
            <button className="text-xs text-slate-500 hover:text-slate-300" onClick={() => setPlayers([])}>
              Start over
            </button>
          </Card>
        ) : null}
        <FromShortlist exclude={playerIds} onPick={(id) => setPlayers([...playerIds, id])} />
        <PlayerPicker exclude={playerIds} onPick={(id) => setPlayers([...playerIds, id])} />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1>
          Comparing {data ? data.players.length : ""} players
        </h1>
        <div
          className="flex gap-1.5"
          role="group"
          aria-label="Comparison basis"
        >
          <Chip onClick={() => setBasis("age")} active={basis === "age"}>
            by age
          </Chip>
          <Chip onClick={() => setBasis("maturity")} active={basis === "maturity"}>
            by maturity
          </Chip>
        </div>
      </div>

      {!data ? (
        <>
          <Skeleton className="h-16" />
          <Skeleton className="h-48" />
          <Skeleton className="h-64" />
        </>
      ) : (
        <>
          {data.caveat ? <Banner tone="warn">{data.caveat}</Banner> : null}

          <div className="grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {data.players.map((entry) => (
              <Card key={entry.player.id} className="relative flex items-center gap-3">
                <button
                  className="absolute right-2 top-2 rounded px-1.5 text-sm text-slate-500 hover:bg-slate-800 hover:text-rose-300"
                  onClick={() => setPlayers(playerIds.filter((id) => id !== entry.player.id))}
                  aria-label={`Remove ${entry.player.fullName} from the comparison`}
                  title="Remove from the comparison"
                >
                  ×
                </button>
                <Avatar size={40} name={entry.player.fullName} />
                <div className="min-w-0">
                  <p className="truncate font-semibold"><bdi>{entry.player.fullName}</bdi></p>
                  <p className="text-xs text-slate-500">
                    {entry.ageLabel} &middot; {entry.player.position}
                  </p>
                  {entry.maturityOffsetYears != null ? (
                    <p className="text-xs text-slate-500">
                      maturity {entry.maturityOffsetYears > 0 ? "+" : ""}
                      {entry.maturityOffsetYears.toFixed(1)} yr
                    </p>
                  ) : null}
                </div>
              </Card>
            ))}
            {data.players.length < MAX_PLAYERS ? (
              <PlayerPicker
                exclude={playerIds}
                onPick={(id) => setPlayers([...playerIds, id])}
                compact
              />
            ) : null}
          </div>

          {data.seasons ? <LeagueSeasons seasons={data.seasons} players={data.players} /> : null}

          {/* Professionals from a source with league seasons only have no measurements: their
              growth and measurement cards would be all "no data", so they are left out. */}
          {!data.seasons || measured ? (
            <Card>
              <SectionTitle>Growth curves, overlaid</SectionTitle>
              {data.growth.length > 0 ? (
                <OverlaidGrowth
                  series={data.growth}
                  labels={data.players.map((p) => p.player.fullName)}
                />
              ) : (
                <Empty>No growth data for these players.</Empty>
              )}
            </Card>
          ) : null}

          <CompareRadar
            players={data.players.map((p) => ({
              id: p.player.id,
              name: p.player.fullName,
              sport: p.player.primarySport,
            }))}
          />

          {!data.seasons || measured ? (
          <Card>
            <SectionTitle>Side by side</SectionTitle>
            <Table>
              <thead>
                <tr>
                  <Th>Metric</Th>
                  {data.players.map((p) => (
                    <Th key={p.player.id}><bdi>{p.player.fullName}</bdi></Th>
                  ))}
                  <Th>Difference</Th>
                </tr>
              </thead>
              <tbody>
                {data.metrics.map((m) => {
                  const values = m.values;
                  const valid = values.filter((v): v is number => v != null);
                  const best = m.higherIsBetter ? Math.max(...valid) : Math.min(...valid);
                  const diff =
                    valid.length >= 2 ? Math.abs(Math.max(...valid) - Math.min(...valid)) : null;

                  return (
                    <tr key={m.label}>
                      <Td className="whitespace-nowrap">
                        {m.label}
                        {m.unit ? <span className="text-slate-600"> ({m.unit})</span> : null}
                      </Td>
                      {values.map((v, i) => (
                        <Td
                          key={i}
                          className={cx(
                            "tabular-nums",
                            // Emphasis marks the better value per metric, which is not always
                            // the larger one. Sprint time is the obvious counterexample.
                            !m.indistinguishable && v === best && "font-semibold text-slate-100",
                          )}
                        >
                          {v == null ? "no data" : v}
                        </Td>
                      ))}
                      <Td>
                        {m.indistinguishable ? (
                          <Chip tone="warn" title={m.note}>
                            overlapping
                          </Chip>
                        ) : diff != null ? (
                          <span className="tabular-nums text-slate-400">
                            {diff.toFixed(diff < 10 ? 2 : 0)}
                          </span>
                        ) : (
                          "-"
                        )}
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>

            {data.metrics.some((m) => m.indistinguishable) ? (
              <p className="mt-3 border-s-4 border-amber-500 bg-slate-900 px-3 py-2 text-xs text-amber-200">
                {data.metrics.find((m) => m.indistinguishable)?.note} Two forecasts that differ by
                less than their uncertainty are not different, so this row is reported rather than
                ranked.
              </p>
            ) : null}
          </Card>
          ) : null}

        </>
      )}
    </div>
  );
}

/** A count, a rate per 90, or nothing: the league-season rows' formats. */
function seasonValue(value: number | null | undefined, unit: string): string {
  if (value == null) return "not shown";
  return unit === "per 90" ? value.toFixed(2) : num(value);
}

/**
 * Professionals side by side on their basic league seasons (apps/api/app/services/pro_compare.py):
 * the counts the source publishes, rates per 90 from 450 minutes, and the talent estimates with
 * their 80% range. As in the table above, overlapping ranges are reported, not ranked.
 */
function LeagueSeasons({
  seasons,
  players,
}: {
  seasons: ComparisonSeasons;
  players: Comparison["players"];
}) {
  const notes = Array.from(new Set(seasons.metrics.map((m) => m.note).filter((n): n is string => !!n)));
  return (
    <Card>
      <SectionTitle>League seasons</SectionTitle>
      <p className="mb-3 text-xs text-slate-500">
        {seasons.basis === "same season"
          ? "Compared on the same competition and season."
          : "Each player on their most recent season."}
      </p>
      {seasons.caveat ? (
        <div className="mb-3">
          <Banner tone="warn">{seasons.caveat}</Banner>
        </div>
      ) : null}
      <Table>
        <thead>
          <tr>
            <Th>Season</Th>
            {players.map((p, i) => {
              const column = seasons.players[i];
              return (
                <Th key={p.player.id}>
                  <bdi>{p.player.fullName}</bdi>
                  <span className="block text-xs font-normal text-slate-500">
                    {column?.competition
                      ? `${column.competition} ${column.season}${column.positionGroup ? `, ${column.positionGroup}` : ""}`
                      : column?.note ?? "no season"}
                  </span>
                  {column?.clubs.length ? (
                    <span className="block text-xs font-normal text-slate-600">{column.clubs.join(", ")}</span>
                  ) : null}
                </Th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {seasons.metrics.map((m) => {
            const valid = m.values.filter((v): v is number => v != null);
            const best = valid.length >= 2 ? (m.higherIsBetter ? Math.max(...valid) : Math.min(...valid)) : null;
            return (
              <tr key={m.label}>
                <Td className="whitespace-nowrap">
                  {m.label}
                  {m.indistinguishable ? (
                    <Chip tone="warn" title={m.note}>
                      overlapping
                    </Chip>
                  ) : null}
                </Td>
                {m.values.map((v, i) => (
                  <Td
                    key={i}
                    className={cx("tabular-nums", !m.indistinguishable && v != null && v === best && "font-semibold text-slate-100")}
                  >
                    {seasonValue(v, m.unit)}
                    {m.lows?.[i] != null && m.highs?.[i] != null ? (
                      <span className="block text-xs text-slate-500">
                        {m.lows[i]!.toFixed(2)} to {m.highs[i]!.toFixed(2)}
                        {m.percentiles?.[i] != null ? `, ${ordinal(Math.round(m.percentiles[i]!))} among peers` : ""}
                      </span>
                    ) : null}
                  </Td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </Table>
      {notes.length ? (
        <ul className="mt-3 flex flex-col gap-1 text-xs text-slate-500">
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

/**
 * What a shared radar draws: every statistic any shown player's role is judged on that all of them
 * have. A statistic's place is its average place in the players' own lists, so the chart is the
 * same whoever was added first.
 */
function sharedAxes(radars: PlayerRadar[]): { key: string; label: string }[] {
  const place = (key: string) => radars.reduce((sum, r) => sum + r.axes.findIndex((a) => a.key === key), 0);
  return radars[0].axes
    .filter((a) => radars.every((r) => r.axes.some((b) => b.key === a.key)))
    .filter((a) => radars.some((r) => r.axes.some((b) => b.key === a.key && b.core)))
    .sort((a, b) => place(a.key) - place(b.key) || a.key.localeCompare(b.key))
    .map((a) => ({ key: a.key, label: a.label }));
}

/**
 * The players' percentile radars on one chart (apps/api/app/services/radar.py). Each player is
 * placed among their own comparable players, and the card names each group, because two
 * players of different ages are not compared with the same population.
 */
function CompareRadar({ players }: { players: { id: string; name: string; sport: string }[] }) {
  const [radars, setRadars] = useState<(PlayerRadar | null)[] | null>(null);
  // Each player's own radar, before a shared kind was chosen: says why one is not on the chart.
  const [own, setOwn] = useState<(PlayerRadar | null)[]>([]);
  const key = players.map((p) => p.id).join(",");

  useEffect(() => {
    let alive = true;
    setRadars(null);
    const load = (basis?: "matches") => Promise.all(players.map((p) => getRadar(p.id, basis).catch(() => null)));
    const drawn = (r: (PlayerRadar | null)[]) => r.filter((x) => x && x.axes.length > 0);
    load().then(async (first) => {
      let shared = first;
      if (new Set(drawn(first).map((x) => x!.basis)).size > 1) {
        // A league season and match records share no statistic. Match records first, where the
        // professionals have any, else the professionals among themselves.
        shared = await load("matches");
        if (drawn(shared).length < 2) shared = first.map((x) => (x?.basis === "season" ? x : null));
      }
      if (alive) {
        setOwn(first);
        setRadars(shared);
      }
    });
    return () => {
      alive = false;
    };
    // `key` stands for the list of ids.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const sports = new Set(players.map((p) => p.sport));
  const drawnBases = (rs: (PlayerRadar | null)[]) => rs.filter((r) => r && r.axes.length > 0).map((r) => r!.basis);
  const bases = new Set(drawnBases(radars ?? []));
  // One player alone is not a chart, so the title names no source.
  const title = drawnBases(radars ?? []).length < 2 ? "Statistics, overlaid" : bases.has("season") ? "League seasons, overlaid" : "Match statistics, overlaid";
  /** Why a player is not on the chart. */
  const reason = (i: number) => {
    const mine = own[i];
    if (!mine) return "their statistics could not be loaded.";
    if (!mine.axes.length) return mine.note;
    return mine.basis === "season"
      ? "their statistics are a whole league season, which shares no statistic with the others' match records."
      : "their statistics are from match records, which share no statistic with a professional's league season.";
  };
  return (
    <Card>
      <SectionTitle>{title}</SectionTitle>
      {sports.size > 1 ? (
        <p className="text-sm text-slate-500">
          These players play different sports, so their statistics cannot share a radar.
        </p>
      ) : !radars ? (
        <Skeleton className="h-64" />
      ) : (
        (() => {
          const usable = players
            .map((p, i) => ({ player: p, radar: radars[i], colour: RADAR_COLOURS[i] }))
            .filter((x) => x.radar && x.radar.axes.length > 0);
          const missing = players.map((p, i) => ({ player: p, i })).filter(({ i }) => !radars[i]?.axes.length);
          const line = ({ player, i }: { player: { id: string; name: string }; i: number }) => (
            <li key={player.id}>
              <bdi className="font-semibold text-slate-200">{player.name}</bdi>: {reason(i)}
            </li>
          );
          if (usable.length < 2) {
            // Players who each have statistics, but from different sources: say it for every one of them.
            const mixed = new Set(drawnBases(own)).size > 1;
            const why = mixed ? players.map((player, i) => ({ player, i })) : missing;
            return (
              <div className="text-sm text-slate-400">
                <p>These players cannot be laid over each other.</p>
                <ul className="mt-2 flex flex-col gap-1">{why.map(line)}</ul>
              </div>
            );
          }
          const axes = sharedAxes(usable.map((u) => u.radar!));
          return (
            <div className="grid items-center gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              <Radar
                axes={axes}
                series={usable.map((u) => ({
                  name: u.player.name,
                  values: Object.fromEntries(u.radar!.axes.map((a) => [a.key, a.percentile])),
                }))}
              />
              <ul className="flex flex-col gap-2 text-xs text-slate-400">
                {usable.map((u) => (
                  <li key={u.player.id} className="flex items-start gap-2">
                    <span
                      className="mt-1 inline-block h-2.5 w-2.5 shrink-0 rounded-full"
                      style={{ background: u.colour }}
                      aria-hidden
                    />
                    <span>
                      <span className="font-semibold text-slate-200">{u.player.name}</span>, among{" "}
                      {u.radar!.population}.
                    </span>
                  </li>
                ))}
                {missing.map(line)}
                <li className="text-slate-500">
                  Each player is placed among their own comparable players; higher is better on
                  every axis.
                </li>
              </ul>
            </div>
          );
        })()
      )}
    </Card>
  );
}

/**
 * Find a player by name and add them. Uses the same search as the Search screen, so it only
 * offers players the viewer may open; a withheld result is never offered.
 */
function PlayerPicker({
  exclude,
  onPick,
  compact = false,
}: {
  exclude: string[];
  onPick: (id: string) => void;
  compact?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<SearchResult[] | null>(null);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setFound(null);
      return;
    }
    let alive = true;
    const timer = setTimeout(() => {
      search(q)
        .then((res) => alive && setFound(res.results.filter((r) => !r.withheld && !exclude.includes(r.player.id)).slice(0, 6)))
        .catch(() => alive && setFound([]));
    }, 300);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [query, exclude]);

  return (
    <Card className={cx("flex flex-col gap-2", compact && "border-dashed")}>
      <label className="text-xs uppercase tracking-[0.12em] text-slate-500" htmlFor="compare-add">
        Add a player
      </label>
      <input
        id="compare-add"
        dir="auto"
        className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 focus:border-brand-500 focus:outline-none"
        placeholder="Type a name"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {found === null ? null : found.length === 0 ? (
        <p className="text-xs text-slate-500">No players you may open match that.</p>
      ) : (
        <ul className="flex flex-col">
          {found.map((r) => (
            <li key={r.player.id}>
              <button
                className="flex w-full items-baseline justify-between gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-slate-800"
                onClick={() => {
                  onPick(r.player.id);
                  setQuery("");
                }}
              >
                <span className="truncate text-slate-100" dir="auto">
                  <bdi>{r.player.fullName}</bdi>
                </span>
                <span className="shrink-0 text-xs text-slate-500">
                  {r.player.position ?? ""} {r.ageLabel}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** A scout's saved players, to open or to add. An extra, so if it cannot load it is left out. */
function FromShortlist({ exclude, onPick }: { exclude: string[]; onPick: (id: string) => void }) {
  const { user } = useAuth();
  const isScout = user?.role === "scout";
  const [saved, setSaved] = useState<ScoutHome["shortlist"]>([]);

  useEffect(() => {
    if (!isScout) return;
    let alive = true;
    getScoutHome()
      .then((d) => alive && setSaved(d.shortlist))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [isScout]);

  const left = saved.filter((s) => !exclude.includes(s.playerId));
  if (!left.length) return null;
  return (
    <Card>
      <h2 className="mb-3">From your shortlist</h2>
      <ul className="flex flex-col divide-y divide-slate-800">
        {left.map((p) => (
          <li key={p.playerId} className="flex items-center justify-between gap-2 py-2 first:pt-0 last:pb-0">
            <PlayerLine player={p} />
            <Button size="sm" onClick={() => onPick(p.playerId)} aria-label={`Add ${p.fullName} to the comparison`}>
              Add
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
