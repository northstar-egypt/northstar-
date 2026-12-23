"use client";

/**
 * Team gap analysis (decision 0003; apps/api/app/services/gaps.py, running ml/pro/gaps.py).
 *
 * Club mode: where a club ranks in its league on each team statistic, which of its bottom-third
 * ranks are stable enough to act on, and, for each, players from other clubs ranked on the
 * player statistics linked to it. National team mode: the federation names the needs, and every
 * Egypt-eligible player is ranked within their own league only.
 *
 * The rules are the analysis's: every percentile is shown, never a single fit score; a weakness
 * on a statistic that does not repeat from one half season to the next is shown and not acted
 * on; a player is ranked only with enough minutes, among enough players of their own league.
 *
 * Drawn, not tabled (components/gap-charts.tsx): the league as a map, the club among every other
 * club on each statistic, and the position groups on a pitch, where choosing one opens the squad
 * there and the best players of that position elsewhere.
 *
 * A league with basic player data only (FootyStats: goals, assists, minutes, cards) is analysed
 * on the source's position groups and on talent estimates of goals and assists per 90, the
 * profile's numbers; the page says so wherever that happens.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { CandidatePlot, LeagueMap, NeedPitch, PercentileMeter, RankHistory, RankStrips } from "@/components/gap-charts";
import { heat } from "@/components/explore-charts";
import { Banner, Button, Card, Chip, Field, SectionTitle, Skeleton, Table, Tabs, Td, Th, inputClass } from "@/components/ui";
import { getClubGaps, getGapOptions, getNationalGaps } from "@/lib/api";
import { ordinal } from "@/lib/format";
import type { ClubGaps, GapCandidate, GapNeed, GapOptions } from "@/lib/types";

type Attribute = GapOptions["attributes"][number];

function formatValue(value: number | null, percent: boolean): string {
  if (value == null) return "n/a";
  return percent ? `${(value * 100).toFixed(1)}%` : value.toFixed(2);
}

function AttributeHeader({ attribute }: { attribute: Attribute | undefined }) {
  if (!attribute) return null;
  return (
    <span title={attribute.lowReliability ? "Repeats poorly from one half season to the next: weigh it less." : undefined}>
      {attribute.label}
      {attribute.lowReliability ? " *" : ""}
    </span>
  );
}

export default function GapsPage() {
  const [options, setOptions] = useState<GapOptions | null>(null);
  const [mode, setMode] = useState<"club" | "national">("club");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getGapOptions()
      .then(setOptions)
      .catch((e) => setError(e.message));
  }, []);

  const attributes = Object.fromEntries((options?.attributes ?? []).map((a) => [a.key, a]));

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1>Team gaps</h1>
        <p className="text-sm text-slate-400">
          See where a club is weak, choose the position, and compare the best elsewhere with who plays there now.
        </p>
      </div>
      <Tabs label="Team analysis" value={mode} onChange={value => setMode(value as "club" | "national")}
        items={[{ value: "club", label: "A club", panelId: "club-analysis" }, { value: "national", label: "The national team", panelId: "national-analysis" }]} />
      <div id={mode === "club" ? "club-analysis" : "national-analysis"} role="tabpanel" aria-labelledby={`${mode === "club" ? "club-analysis" : "national-analysis"}-tab`} tabIndex={0}>
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {!options ? (
        error ? null : <Skeleton className="h-40" />
      ) : options.clubs.length === 0 ? (
        <Card>
          <p className="text-sm text-slate-500">No team seasons on record yet, so there is nothing to compare.</p>
        </Card>
      ) : mode === "club" ? (
        <ClubMode options={options} attributes={attributes} />
      ) : (
        <NationalMode options={options} attributes={attributes} />
      )}
      </div>
      <div hidden id={mode === "club" ? "national-analysis" : "club-analysis"} role="tabpanel" aria-labelledby={`${mode === "club" ? "national-analysis" : "club-analysis"}-tab`} />
      {options ? (
        <p className="text-xs text-slate-500">
          A player is ranked only with {options.minMinutes} minutes or more in the season, among at least{" "}
          {options.minCohort} players of the same position group in the same league and season. That minimum comes
          from checking how well each statistic from one half of a season agrees with the other half. Statistics
          marked * agree least, so weigh them less. In a league with basic player data only, players are ranked on
          talent estimates instead, from {options.basicMinMinutes} minutes among at least {options.basicMinPeers} players.
          A list is a starting point for a scout, not a recommendation.
        </p>
      ) : null}
    </div>
  );
}

/** The screen opens on this league when it is on record. */
const HOME_LEAGUE = "Egyptian Premier League";

/** True on a phone, where the charts are drawn squarer so their text stays readable. */
function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 640px)");
    const update = () => setNarrow(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return narrow;
}

function ClubMode({ options, attributes }: { options: GapOptions; attributes: Record<string, Attribute> }) {
  const first = options.clubs.find((c) => c.competition === HOME_LEAGUE) ?? options.clubs[0];
  const [clubId, setClubId] = useState(first.id);
  const club = options.clubs.find((c) => c.id === clubId) ?? first;
  const [season, setSeason] = useState(club.seasons[0]);
  const [data, setData] = useState<ClubGaps | null>(null);
  const [error, setError] = useState<string | null>(null);
  const narrow = useNarrow();
  const leagues = [...new Set(options.clubs.map((c) => c.competition))].sort(
    (a, b) => Number(b === HOME_LEAGUE) - Number(a === HOME_LEAGUE) || a.localeCompare(b),
  );
  const choose = (id: string, keepSeason = false) => {
    const next = options.clubs.find((c) => c.id === id);
    if (!next) return;
    setClubId(next.id);
    setSeason((now) => (keepSeason && next.seasons.includes(now) ? now : next.seasons[0]));
  };

  useEffect(() => {
    let alive = true;
    setData(null);
    setError(null);
    getClubGaps(clubId, season)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [clubId, season]);

  return (
    <div className="flex flex-col gap-8">
      <Card>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="League">
            <select
              className={inputClass}
              value={club.competition}
              onChange={(e) => choose(options.clubs.find((c) => c.competition === e.target.value)?.id ?? clubId)}
            >
              {leagues.map((l) => <option key={l} value={l}>{l}</option>)}
            </select>
          </Field>
          <Field label="Club">
            <select className={inputClass} value={clubId} onChange={(e) => choose(e.target.value)}>
              {options.clubs.filter((c) => c.competition === club.competition).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Season">
            <select className={inputClass} value={season} onChange={(e) => setSeason(e.target.value)}>
              {club.seasons.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </Field>
        </div>
      </Card>
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {!data ? (
        error ? null : <Skeleton className="h-64" />
      ) : (
        <>
          {data.basic ? (
            <Banner tone="info" title="Basic player data">
              This league&apos;s player seasons are basic: appearances, minutes, goals, assists and cards, with no shots,
              passes or defensive actions. So players are compared on non-penalty goals and assists per 90 only, as talent
              estimates: their own record pulled towards their position group&apos;s, less as their minutes grow, the
              same numbers as on their profile. A player is ranked from {data.minMinutes} minutes, among at least{" "}
              {options.basicMinPeers} players of the same position group, league and season. Only a weakness in making
              chances proposes players; nothing in this data answers the others.
            </Banner>
          ) : null}
          <Card>
            <SectionTitle>{data.club.name} in the league</SectionTitle>
            <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_22rem]">
              <div className="min-w-0">
                <LeagueMap league={data.league} clubId={data.club.id} onSelect={(id) => choose(id, true)} narrow={narrow} />
                <p className="mt-2 text-xs text-slate-500">
                  Every club of {data.club.competition} {data.club.season}. The dashed lines are the league average. Choose
                  a club to open it.
                </p>
              </div>
              <Summary data={data} />
            </div>
          </Card>

          <Card>
            <SectionTitle>Where they rank, one statistic at a time</SectionTitle>
            <RankStrips profile={data.profile} league={data.league} clubId={data.club.id} />
            <p className="mt-3 text-xs text-slate-500">
              Each dot is a club, the large one is {data.club.name}, and the short line is the middle club. Amber is a
              bottom-third rank on a statistic steady enough to act on.
            </p>
          </Card>

          <Positions key={`${data.club.id} ${data.club.season}`} data={data} attributes={attributes} minPeers={options.basicMinPeers} />
        </>
      )}
    </div>
  );
}

/** The club in a few figures, and its rank over the seasons on record. */
function Summary({ data }: { data: ClubGaps }) {
  const weak = data.profile.filter((m) => m.weak);
  const ranked = data.profile.filter((m) => m.rank != null);
  const best = ranked.length ? ranked.reduce((a, b) => ((b.rank ?? 0) / b.of < (a.rank ?? 0) / a.of ? b : a)) : null;
  return (
    <div className="flex flex-col gap-6">
      {data.strength ? (
        <div>
          <p className="flex items-baseline gap-2">
            <span className="display text-6xl">{ordinal(data.strength.rank)}</span>
            <span className="text-slate-400">of {data.strength.of} by strength</span>
          </p>
          <p className="mt-2 text-sm text-slate-400">
            {data.strength.xgFor.toFixed(2)} xG made and {data.strength.xgAgainst.toFixed(2)} allowed a game. Ratings like
            this predicted second-half results better than base rates on real Premier League seasons, but not as well as
            the bookmakers.
          </p>
        </div>
      ) : null}
      <dl className="flex flex-col gap-3 border-t border-slate-700 pt-4 text-sm">
        <div>
          <dt className="text-slate-400">Weak spots</dt>
          <dd className={weak.length ? "font-semibold text-amber-400" : "text-white"}>
            {weak.length ? weak.map((m) => m.label).join(", ") : "None: not in the bottom third on any statistic steady enough to act on"}
          </dd>
        </div>
        {best ? (
          <div>
            <dt className="text-slate-400">Best rank</dt>
            <dd className="font-semibold text-white">{best.label}, {ordinal(best.rank ?? 0)} of {best.of}</dd>
          </div>
        ) : null}
      </dl>
      {data.history.length > 1 ? (
        <div className="border-t border-slate-700 pt-4">
          <p className="mb-1 text-sm text-slate-400">Strength rank by season, first place at the top</p>
          <RankHistory history={data.history} />
        </div>
      ) : null}
    </div>
  );
}

/** The squad by position: choose a group on the pitch to see who plays there and who is best elsewhere. */
function Positions({ data, attributes, minPeers }: { data: ClubGaps; attributes: Record<string, Attribute>; minPeers: number }) {
  const weak = data.profile.filter((m) => m.weak);
  const pointing = (group: string) => weak.filter((m) => m.needs.some((n) => n.group === group));
  const groups = data.coverage.map((g) => ({ group: g.group, label: g.label, weak: pointing(g.group).length }));
  const [selected, setSelected] = useState(() => [...groups].sort((a, b) => b.weak - a.weak)[0]?.group ?? "");
  const group = data.coverage.find((g) => g.group === selected);
  const unanswered = weak.filter((m) => m.needs.length === 0);
  if (!group) return null;
  // The club's own regular there, the line every candidate is measured against.
  const regular = group.players.find((p) => p.ranked);
  return (
    <Card>
      <SectionTitle>Where to strengthen</SectionTitle>
      <div className="grid items-start gap-8 lg:grid-cols-2">
        <div>
          <NeedPitch groups={groups} selected={selected} onSelect={setSelected} />
          <p className="mt-2 text-xs text-slate-500">
            Amber is a position a weak spot points to. Choose any position. Attacking to the right.
          </p>
          {unanswered.map((m) => (
            <p key={m.key} className="mt-2 text-sm text-slate-400">
              <span className="font-semibold text-amber-400">{m.label}:</span> {m.noPlayerLink ?? "no player statistic is linked to this."}
            </p>
          ))}
        </div>
        <div className="min-w-0">
          <h3 className="mb-1">{group.label} now</h3>
          <p className="mb-3 text-xs text-slate-500">
            Percentiles among {group.population} ranked {group.label.toLowerCase()} in the league. * repeats poorly, weigh
            it less.
          </p>
          <Squad group={group} attributes={attributes} />
        </div>
      </div>
      {pointing(selected).map((m) =>
        m.needs
          .filter((n) => n.group === selected)
          .map((need) => (
            <div key={m.key} className="mt-8 border-t border-slate-700 pt-5">
              <h3 className="mb-1">Best {need.label.toLowerCase()} elsewhere</h3>
              <p className="mb-4 text-sm text-slate-400">
                For {m.label}, {ordinal(m.rank ?? 0)} of {m.of}.{" "}
                {regular ? (
                  <>
                    The white line is <bdi>{regular.fullName}</bdi>, who plays most there now.{" "}
                    <span className="font-semibold text-white">
                      {better(need, regular.percentiles)} of these {need.candidates.length} beat them on
                      {need.attributes.length === 1 ? " it" : need.attributes.length === 2 ? " both" : " every one"}.
                    </span>
                  </>
                ) : null}
              </p>
              <NeedTable need={need} attributes={attributes} minPeers={minPeers} reference={regular?.percentiles} />
            </div>
          )),
      )}
    </Card>
  );
}

/** How many candidates are above the club's own player on every statistic of the need. */
function better(need: GapNeed, own: Record<string, number | null>): number {
  return need.candidates.filter((c) =>
    need.attributes.every((a) => own[a] != null && (c.percentiles[a] ?? 0) > (own[a] ?? 0)),
  ).length;
}

/** Who plays a group's minutes, and their percentiles as shades. */
function Squad({ group, attributes }: { group: ClubGaps["coverage"][number]; attributes: Record<string, Attribute> }) {
  if (group.players.length === 0) return <p className="text-sm text-slate-500">Nobody in this group played.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-0.5 text-sm">
        <thead>
          <tr>
            <th className="text-start text-xs font-medium text-slate-400">Share of the minutes</th>
            {group.attributes.map((a) => (
              <th key={a} className="min-w-14 px-1 pb-1 align-bottom text-xs font-medium leading-tight text-slate-400">
                <AttributeHeader attribute={attributes[a]} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {group.players.map((p) => (
            <tr key={p.playerId}>
              <td className="min-w-36 pe-3">
                <Link href={`/players/${p.playerId}`} className="block truncate text-white hover:underline"><bdi>{p.fullName}</bdi></Link>
                <span className="mt-1 flex items-center gap-2">
                  <span className="h-1.5 flex-1 bg-slate-800"><span className="block h-full bg-slate-100" style={{ width: `${p.share * 100}%` }} /></span>
                  <span className="w-20 text-xs tabular-nums text-slate-500">{Math.round(p.share * 100)}%, {p.minutes}&prime;</span>
                </span>
              </td>
              {p.ranked ? (
                group.attributes.map((a) => {
                  const value = p.percentiles[a];
                  return value == null ? (
                    <td key={a} className="text-center text-xs text-slate-500">n/a</td>
                  ) : (
                    <td key={a} className="h-10 text-center font-semibold tabular-nums" style={heat(value)}>{value}</td>
                  );
                })
              ) : (
                <td colSpan={group.attributes.length} className="text-center text-xs text-slate-500">too few minutes to rank</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function NeedTable({
  need,
  attributes,
  minPeers,
  reference,
}: {
  need: GapNeed;
  attributes: Record<string, Attribute>;
  minPeers: number;
  /** The club's own player there, drawn as a line on each bar. */
  reference?: Record<string, number | null>;
}) {
  return (
    <div>
      {need.candidates.length === 0 ? (
        <p className="text-sm text-slate-500">No player of this group could be ranked.</p>
      ) : (
        <CandidateTable candidates={need.candidates} need={need} attributes={attributes} reference={reference} ranked />
      )}
      {need.unranked.length > 0 ? (
        <div className="mt-3">
          <p className="mb-1 text-xs text-slate-400">
            {need.basic
              ? `Not ranked: their league has too few players of this group on record (${minPeers} are needed) to estimate their rates. Their seasons are on their profile.`
              : "Not ranked: their league has too few players of this group on record to place them, so their numbers are shown as they are. Do not compare them with the percentiles above."}
          </p>
          <CandidateTable candidates={need.unranked} need={need} attributes={attributes} ranked={false} />
        </div>
      ) : null}
    </div>
  );
}

function CandidateTable({
  candidates,
  need,
  attributes,
  reference,
  ranked,
}: {
  candidates: GapCandidate[];
  need: GapNeed;
  attributes: Record<string, Attribute>;
  reference?: Record<string, number | null>;
  ranked: boolean;
}) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Player</Th>
          <Th className="hidden sm:table-cell">Club and league</Th>
          <Th className="text-right">Minutes</Th>
          {need.attributes.map((a) => (
            <Th key={a}>
              <AttributeHeader attribute={attributes[a]} />
            </Th>
          ))}
          {ranked ? <Th className="text-right">Mean</Th> : null}
        </tr>
      </thead>
      <tbody>
        {candidates.map((c) => (
          <tr key={c.playerId}>
            <Td>
              <Link href={`/players/${c.playerId}`} className="text-brand-300 hover:underline">
                <bdi>{c.fullName}</bdi>
              </Link>
              {c.position ? <span className="block text-xs text-slate-500">{c.position}</span> : null}
              <span className="block text-xs text-slate-500 sm:hidden">
                {c.club ?? "club not known"}, {c.competition} {c.season}
              </span>
            </Td>
            <Td className="hidden sm:table-cell">
              {c.club ?? "not known"}
              <span className="block text-xs text-slate-500">
                {c.competition} {c.season}
                {ranked ? `, among ${c.population}` : ""}
              </span>
            </Td>
            <Td className="text-right tabular-nums">{c.minutes}</Td>
            {need.attributes.map((a) => (
              <Td key={a}>
                {ranked ? (
                  <PercentileMeter value={c.percentiles[a]} detail={formatValue(c.values[a], attributes[a]?.percent ?? false)} reference={reference?.[a]} />
                ) : (
                  <span className="tabular-nums text-slate-300">{formatValue(c.values[a], attributes[a]?.percent ?? false)}</span>
                )}
              </Td>
            ))}
            {ranked ? <Td className="text-right tabular-nums">{c.mean?.toFixed(0)}</Td> : null}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function NationalMode({ options, attributes }: { options: GapOptions; attributes: Record<string, Attribute> }) {
  const [group, setGroup] = useState(options.groups[0].key);
  const [picked, setPicked] = useState<string[]>(options.groups[0].attributes.slice(0, 2));
  // Opens on the first group, so there is something to look at before anything is chosen.
  const [needs, setNeeds] = useState<string[]>(() => [`${options.groups[0].key}:${options.groups[0].attributes.slice(0, 2).join(",")}`]);
  const narrow = useNarrow();
  const [result, setResult] = useState<GapNeed[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const spec = options.groups.find((g) => g.key === group) ?? options.groups[0];

  async function find(list: string[]) {
    setBusy(true);
    setError(null);
    try {
      setResult((await getNationalGaps(list)).needs);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void find(needs);
    // Only on opening: after that the buttons ask.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>What the national team needs</SectionTitle>
        <p className="mb-3 text-sm text-slate-400">
          A national team plays too few matches for its own statistics to say where it is weak, so name the need: a
          position group and the statistics that matter. Every Egypt-eligible player with a league season is
          considered, at home and abroad, each ranked only among players of their own league.
        </p>
        <div className="grid gap-3 sm:grid-cols-[minmax(0,14rem)_1fr]">
          <Field label="Position group">
            <select
              className={inputClass}
              value={group}
              onChange={(e) => {
                const next = options.groups.find((g) => g.key === e.target.value) ?? options.groups[0];
                setGroup(next.key);
                setPicked(next.attributes.slice(0, 2));
              }}
            >
              <optgroup label="Full player data">
                {options.groups
                  .filter((g) => !g.basic)
                  .map((g) => (
                    <option key={g.key} value={g.key}>
                      {g.label}
                    </option>
                  ))}
              </optgroup>
              {options.groups.some((g) => g.basic) ? (
                <optgroup label="Basic player data (goals and assists)">
                  {options.groups
                    .filter((g) => g.basic)
                    .map((g) => (
                      <option key={g.key} value={g.key}>
                        {g.label}
                      </option>
                    ))}
                </optgroup>
              ) : null}
            </select>
          </Field>
          <fieldset className="flex flex-col gap-1">
            <legend className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-400">Statistics</legend>
            <div className="flex flex-wrap gap-1.5">
              {spec.attributes.map((a) => (
                <Chip
                  key={a}
                  active={picked.includes(a)}
                  onClick={() => setPicked((now) => (now.includes(a) ? now.filter((x) => x !== a) : [...now, a]))}
                >
                  {attributes[a]?.label ?? a}
                  {attributes[a]?.lowReliability ? " *" : ""}
                </Chip>
              ))}
            </div>
          </fieldset>
        </div>
        {spec.basic ? (
          <p className="mt-3 text-xs text-slate-400">
            This group is for players whose league publishes basic seasons only (goals, assists, minutes, cards), as
            FootyStats, the Egyptian league&apos;s source, does. They are ranked on talent estimates, the numbers on their
            profile, from{" "}
            {options.basicMinMinutes} minutes among at least {options.basicMinPeers} players of their own league. Players
            with full data are found through the groups above.
          </p>
        ) : null}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button
            disabled={picked.length === 0 || needs.length >= 6}
            onClick={() => {
              const next = [...needs.filter((n) => !n.startsWith(`${group}:`)), `${group}:${picked.join(",")}`];
              setNeeds(next);
              void find(next);
            }}
          >
            Add this need
          </Button>
          {needs.map((n) => {
            const [g, list] = n.split(":");
            const label = options.groups.find((x) => x.key === g)?.label ?? g;
            return (
              <Chip
                key={n}
                onClick={() => {
                  const next = needs.filter((x) => x !== n);
                  setNeeds(next);
                  if (next.length) void find(next);
                  else setResult(null);
                }}
                title="Remove this need"
              >
                {label}: {list.split(",").map((a) => attributes[a]?.label ?? a).join(", ")} &times;
              </Chip>
            );
          })}
        </div>
      </Card>
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {busy ? <Skeleton className="h-40" /> : null}
      {!busy && result
        ? result.map((need) => (
            <Card key={`${need.group}-${need.attributes.join()}`}>
              <SectionTitle>{need.label}</SectionTitle>
              {need.attributes.length > 1 ? (
                <div className="mb-6 max-w-3xl">
                  <CandidatePlot
                    candidates={need.candidates}
                    x={attributes[need.attributes[0]]}
                    y={attributes[need.attributes[1]]}
                    narrow={narrow}
                  />
                </div>
              ) : null}
              <NeedTable need={need} attributes={attributes} minPeers={options.basicMinPeers} />
            </Card>
          ))
        : null}
    </div>
  );
}
