"use client";

/**
 * The club home page (apps/api/app/services/club_home.py): where the club stands, what it lacks,
 * and who to go and watch.
 *
 * It runs on the real Egyptian league: results, tables, squad lists and the listed top scorers.
 * No free source has these players' minutes or defending, so nobody is rated. The page names the
 * league's scorers to a club short of goals, and the defenders of the clubs that concede least to
 * one that concedes too many, and leaves the judging to whoever watches them.
 *
 * A coach sees their own club, and which clubs to look at. Scouts and federation staff see every
 * club and its players; a scout can start a case from here.
 */

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Hero } from "@/components/brand";
import { NeedPitch, RankStrips } from "@/components/gap-charts";
import { Avatar, Banner, Button, Card, Empty, LinkButton, Skeleton, inputClass } from "@/components/ui";
import { getClubHome, getClubs, getShortlistIds, saveToShortlist } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cx, ordinal } from "@/lib/format";
import { ROLE_IDENTITY } from "@/lib/roles";
import type { ClubChoices, ClubHome, ClubMetric, ClubPerson, SquadGroup } from "@/lib/types";

/** Each statistic in plain words: when it is a weak spot, and as the thing to improve. */
const WORDS: Record<ClubMetric["key"], { weak: string; name: string; unit: string }> = {
  scored: { weak: "Not enough goals", name: "goals scored", unit: "goals a match" },
  conceded: { weak: "Too many goals conceded", name: "goals conceded", unit: "conceded a match" },
  home: { weak: "Points lost at home", name: "home form", unit: "points per home match" },
  away: { weak: "Points lost away", name: "away form", unit: "points per away match" },
};
const GROUPS: { key: SquadGroup; zone: string; label: string; one: string }[] = [
  { key: "defender", zone: "defenders", label: "Defenders", one: "defender" },
  { key: "midfielder", zone: "midfielders", label: "Midfielders", one: "midfielder" },
  { key: "forward", zone: "forwards", label: "Forwards", one: "forward" },
];
const WEAK_SHOWN = 3;
const NAMES_SHOWN = 5;

const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

export default function ClubPage() {
  return <Suspense fallback={<Skeleton className="mt-8 h-96" />}><ClubScreen /></Suspense>;
}

function ClubScreen() {
  const { user } = useAuth();
  const router = useRouter();
  const wanted = useSearchParams().get("id");
  const [choices, setChoices] = useState<ClubChoices | null>(null);
  const [data, setData] = useState<ClubHome | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getClubs().then((c) => alive && setChoices(c)).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, []);

  const id = wanted ?? choices?.clubs[0]?.id ?? null;
  useEffect(() => {
    if (!id) return;
    let alive = true;
    setError(null);
    getClubHome(id).then((d) => alive && setData(d)).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [id]);

  if (error) return <div className="pt-8"><Banner title="Could not open the club">{error}</Banner></div>;
  if (choices && !choices.clubs.length) {
    return <div className="pt-8"><Empty>Club pages open here for clubs in the league. Yours will appear as soon as its results are on record.</Empty></div>;
  }
  if (!data || !user) return <Skeleton className="mt-8 h-96" />;

  return (
    <div className={cx("flex flex-col gap-14", data.club.id !== id && "opacity-60")}>
      <Top data={data} kit={ROLE_IDENTITY[user.role].kit}
        chooser={choices && choices.clubs.length > 1 ? (
          <div className="mt-6 max-w-xs">
              <select id="club" aria-label="Choose a club" className={inputClass} value={id ?? ""} onChange={(e) => router.replace(`/club?id=${e.target.value}`, { scroll: false })}>
                {choices.clubs.map((c) => <option key={c.id} value={c.id}>{c.position}. {c.name}</option>)}
              </select>
          </div>
        ) : null} />
      <Lacks data={data} />
      <Who key={data.club.id} data={data} canSave={user.role === "scout"} isCoach={user.role === "coach"} />
    </div>
  );
}

function verdict(data: ClubHome): string {
  const weak = data.metrics.filter((m) => m.weak);
  if (weak.length) {
    const [first, second] = weak;
    const start = `${WORDS[first.key].weak}: ${ordinal(first.rank ?? 0)} of ${first.of} in the league.`;
    return second ? `${start} Then ${WORDS[second.key].name}.` : start;
  }
  const look = data.looks[0];
  const next = look && data.metrics.find((m) => m.key === look.metric);
  return next
    ? `No weak spot in the results so far. First to improve: ${WORDS[next.key].name}, ${ordinal(next.rank ?? 0)} of ${next.of}.`
    : "Among the league's best at both ends of the pitch.";
}

function Top({ data, kit, chooser }: { data: ClubHome; kit: "home" | "away" | "third"; chooser: React.ReactNode }) {
  const r = data.record;
  const difference = r.goalsFor - r.goalsAgainst;
  return (
    <Hero kit={kit} title={data.club.name} meta={`${data.competition} ${data.season}, up to ${day(data.asOf)}`} lead={verdict(data)}
      figures={[
        { label: "in the league", value: ordinal(data.position), hint: `of ${data.of}`, tone: "mark" },
        { label: "points", value: r.points, hint: `from ${r.matches} matches` },
        { label: "won, drawn, lost", value: `${r.wins}-${r.draws}-${r.losses}` },
        { label: "goals", value: `${r.goalsFor}:${r.goalsAgainst}`, hint: difference === 0 ? "level" : `${difference > 0 ? "+" : "−"}${Math.abs(difference)}` },
      ]}>
      {chooser}
      <div className="mt-6"><LinkButton href={`/club/next?id=${data.club.id}`}>Who we play next</LinkButton></div>
      {data.form.length ? (
        <ol aria-label="Last matches, newest first" className="mt-7 flex flex-wrap gap-2">
          {data.form.map((m) => {
            const result = m.scored > m.conceded ? "Won" : m.scored < m.conceded ? "Lost" : "Drew";
            return (
              <li key={m.date + m.opponent} className="min-w-28 bg-black/85 px-3 py-2 text-white">
                <span className={cx("block text-xs font-semibold", result === "Won" ? "text-emerald-400" : result === "Lost" ? "text-rose-300" : "text-slate-300")}>{result}, {day(m.date)}</span>
                <span className="display block text-2xl tabular-nums">{m.scored}-{m.conceded}</span>
                <span className="block text-xs text-slate-300">{m.home ? "v" : "at"} <bdi>{m.opponent}</bdi></span>
              </li>
            );
          })}
        </ol>
      ) : null}
    </Hero>
  );
}

function Lacks({ data }: { data: ClubHome }) {
  const weak = data.metrics.filter((m) => m.weak).slice(0, WEAK_SHOWN);
  const strong = data.metrics.filter((m) => m.strong);
  return (
    <section aria-labelledby="lacks">
      <h2 id="lacks" className="mb-6">What {weak.length ? "we lack" : "the results say"}</h2>
      <div className="grid gap-x-14 gap-y-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <ol className="flex flex-col gap-6">
          {weak.map((m) => (
            <li key={m.key} className="border-s-4 border-brand-500 ps-4">
              <h3 className="display text-3xl">{WORDS[m.key].weak}</h3>
              <p className="mt-1 text-slate-200">
                {m.value?.toFixed(2)} {WORDS[m.key].unit}. The league averages {m.average?.toFixed(2)}.
              </p>
              {m.lastSeason ? (
                <p className="mt-1 text-sm text-slate-400">
                  {ordinal(m.lastSeason.rank)} of {m.lastSeason.of} last season{m.lastSeason.weak ? ", so this is not new." : ", so this is new."}
                </p>
              ) : null}
            </li>
          ))}
          {!weak.length ? (
            <li className="border-s-4 border-gold ps-4">
              <h3 className="display text-3xl">No weak spot</h3>
              <p className="mt-1 text-slate-200">Nothing in the results is in the bottom third of the league.</p>
            </li>
          ) : null}
          {strong.length ? (
            <li className="text-sm text-slate-400">
              Strong at {strong.map((m) => `${WORDS[m.key].name} (${ordinal(m.rank ?? 0)})`).join(", ")}.
            </li>
          ) : null}
        </ol>
        <RankStrips clubId={data.club.id}
          profile={data.metrics.map((m) => ({ ...m, bottomUnstable: false, percent: false, noPlayerLink: null, needs: [] }))}
          league={data.clubs.map((c) => ({ id: c.id, name: c.name, strength: null, values: Object.fromEntries(data.metrics.map((m) => [m.key, m.values[c.id]])) }))} />
      </div>
    </section>
  );
}

function Who({ data, canSave, isCoach }: { data: ClubHome; canSave: boolean; isCoach: boolean }) {
  const [group, setGroup] = useState<SquadGroup>(data.looks[0]?.group ?? "forward");
  const [saved, setSaved] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (!canSave) return;
    let alive = true;
    getShortlistIds().then((ids) => alive && setSaved(new Set(ids ?? []))).catch(() => undefined);
    return () => { alive = false; };
  }, [canSave]);

  const words = GROUPS.find((g) => g.key === group) ?? GROUPS[0];
  const look = data.looks.find((l) => l.group === group);
  const listed = (g: SquadGroup) => data.squad.find((s) => s.group === g)?.players ?? [];
  const own = group === "defender" ? [...listed("goalkeeper"), ...listed("defender")] : listed(group);
  const save = canSave ? { saved, onSaved: (id: string) => setSaved((s) => new Set(s).add(id)) } : undefined;

  return (
    <section aria-labelledby="who">
      <h2 id="who">Who to go and watch</h2>
      <p className="mb-6 mt-2 max-w-prose text-slate-400">{data.metrics.some((m) => m.weak && m.group) ? "Choose a position. The marked one is where a new player would help most." : "Choose a position to see who plays there now."}</p>
      <div className="grid gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <div className="flex flex-col gap-8">
          <NeedPitch selected={words.zone} onSelect={(zone) => setGroup(GROUPS.find((g) => g.zone === zone)?.key ?? group)}
            groups={GROUPS.map((g) => ({
              group: g.zone, label: g.label,
              weak: data.metrics.filter((m) => m.weak && m.group === g.key).length,
            }))} />
          <div>
            <h3 className="mb-3">There now</h3>
            {own.length ? (
              <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-slate-200">
                {own.map((p) => <li key={p.playerId}><Name person={p} />{p.goals != null ? <span className="text-gold"> {p.goals} goals</span> : null}</li>)}
              </ul>
            ) : <p className="text-slate-400">The squad list appears here once the club&apos;s is published.</p>}
          </div>
        </div>
        <div className="flex flex-col gap-9">
          {!look ? (
            <Card>
              <p className="text-slate-300">The results do not point to the {words.label.toLowerCase()}. Choose another position, or search every {words.one}.</p>
              {isCoach ? null : <LinkButton href="/search" className="mt-4">Open search</LinkButton>}
            </Card>
          ) : (
            <>
              {look.scorers.length ? (
                <div>
                  <h3 className="mb-1">The league&apos;s top scorers</h3>
                  <p className="mb-3 text-sm text-slate-400">At other clubs, by league goals this season.</p>
                  <ul className="sheet">
                    {look.scorers.map((p) => (
                      <li key={p.playerId} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                        <Person person={p} detail={[p.club, p.age ? `${p.age} years old` : null]} />
                        <span className="flex shrink-0 items-center gap-4">
                          <span className="display text-3xl tabular-nums">{p.goals}<span className="ms-1 text-base text-slate-400">goals</span></span>
                          {save ? <Save id={p.playerId} {...save} /> : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <div>
                <h3 className="mb-1">{look.metric === "conceded" ? "Defences that hold" : "Clubs that score"}</h3>
                <p className="mb-3 text-sm text-slate-400">
                  {look.metric === "conceded" ? "The clubs that concede least" : "The clubs that score most"}
                  {data.position > 3 ? " outside the top three" : ""}. {isCoach ? "Ask your scouts to watch them." : `Open one for its ${words.label.toLowerCase()}, then go and see who makes the difference.`}
                </p>
                <ul className="sheet">
                  {look.clubs.map((c) => (
                    <li key={c.id}>
                      <details className="group">
                        <summary className={cx("flex list-none items-center justify-between gap-4", c.players.length ? "cursor-pointer" : "pointer-events-none")}>
                          <span>
                            <span className="block text-lg font-semibold text-white"><bdi>{c.name}</bdi></span>
                            <span className="text-sm text-slate-400">{ordinal(c.position)} in the league{c.players.length ? `, ${c.players.length} ${c.players.length === 1 ? words.one : words.label.toLowerCase()}` : ""}</span>
                          </span>
                          <span className="display text-3xl tabular-nums">{c.value.toFixed(2)}<span className="ms-1 text-base text-slate-400">a match</span></span>
                        </summary>
                        <People people={c.players} save={save} />
                      </details>
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

type Saving = { saved: Set<string>; onSaved: (id: string) => void };

function People({ people, save }: { people: ClubPerson[]; save?: Saving }) {
  const [all, setAll] = useState(false);
  return (
    <>
      <ul className="mt-3 flex flex-col gap-3 border-s-2 border-slate-700 ps-4">
        {people.slice(0, all ? undefined : NAMES_SHOWN).map((p) => (
          <li key={p.playerId} className="flex items-center justify-between gap-3">
            <Person person={p} detail={[p.age ? `${p.age} years old` : null, p.goals != null ? `${p.goals} goals` : null]} />
            {save ? <Save id={p.playerId} {...save} /> : null}
          </li>
        ))}
      </ul>
      {people.length > NAMES_SHOWN && !all ? <Button size="sm" variant="ghost" className="mt-3" onClick={() => setAll(true)}>Show all {people.length}</Button> : null}
    </>
  );
}

function Name({ person }: { person: ClubPerson }) {
  if (!person.canOpen) return <bdi>{person.fullName}</bdi>;
  return <Link href={`/players/${person.playerId}`} className="hover:underline hover:decoration-brand-500 hover:decoration-2 hover:underline-offset-4"><bdi>{person.fullName}</bdi></Link>;
}

function Person({ person, detail }: { person: ClubPerson; detail: (string | null)[] }) {
  return (
    <span className="flex min-w-0 items-center gap-3.5">
      <Avatar size={42} name={person.fullName} tier="pro" />
      <span className="min-w-0">
        <span className="block font-semibold leading-tight text-white"><Name person={person} /></span>
        <span className="block text-sm text-slate-400">{detail.filter(Boolean).join(", ")}</span>
      </span>
    </span>
  );
}

/** Saves the player to the scout's list, which opens the organisation's case on them. */
function Save({ id, saved, onSaved }: { id: string } & Saving) {
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  if (saved.has(id)) return <span className="shrink-0 text-sm text-gold">On your list</span>;
  return (
    <Button size="sm" disabled={state === "busy"} onClick={async () => {
      setState("busy");
      try {
        await saveToShortlist(id);
        onSaved(id);
      } catch {
        setState("failed");
      }
    }}>{state === "failed" ? "Try again" : "Start scouting"}</Button>
  );
}
