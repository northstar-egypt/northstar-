"use client";

/**
 * The next opponent (apps/api/app/services/next_match.py): who the club plays, what stands out about
 * them, and how the two compare. All of it comes from the league's published results; what no source
 * publishes (shots, line-ups, how the goals came) is not on the page.
 */

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Hero } from "@/components/brand";
import { OpponentClips } from "@/components/opponent-clips";
import { Banner, Card, Empty, LinkButton, Skeleton, inputClass } from "@/components/ui";
import { getClubs, getNextOpponent, getOpponentClips } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cx, ordinal } from "@/lib/format";
import { ROLE_IDENTITY } from "@/lib/roles";
import type { ClipPhase, ClubChoices, ClubResult, NextFact, NextMatch, NextOpponentPage, NextSide, OpponentClip } from "@/lib/types";

const date = (iso: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });
const short = (iso: string) => date(iso, { day: "numeric", month: "short" });
const GROUP_NAMES = { goalkeeper: "Goalkeepers", defender: "Defenders", midfielder: "Midfielders", forward: "Forwards" };

export default function NextPage() {
  return <Suspense fallback={<Skeleton className="mt-8 h-96" />}><NextScreen /></Suspense>;
}

function NextScreen() {
  const { user } = useAuth();
  const router = useRouter();
  const wanted = useSearchParams().get("id");
  const [choices, setChoices] = useState<ClubChoices | null>(null);
  const [data, setData] = useState<NextOpponentPage | null>(null);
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
    getNextOpponent(id).then((d) => alive && setData(d)).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [id]);

  // The academy's own clips of them. The page is whole without them.
  const [clips, setClips] = useState<OpponentClip[] | null>(null);
  const [phase, setPhase] = useState<ClipPhase | null>(null);
  const opponent = user?.role === "coach" ? data?.next?.opponent.id : undefined;
  useEffect(() => {
    if (!opponent) return;
    let alive = true;
    getOpponentClips(opponent).then((c) => alive && setClips(c)).catch(() => undefined);
    return () => { alive = false; };
  }, [opponent]);

  if (error) return <div className="pt-8"><Banner title="Could not open the next match">{error}</Banner></div>;
  if (choices && !choices.clubs.length) {
    return <div className="pt-8"><Empty>The next opponent opens here for clubs in the league. Yours will appear as soon as its results are on record.</Empty></div>;
  }
  if (!data || !user) return <Skeleton className="mt-8 h-96" />;

  const n = data.next;
  const chooser = (
    <div className="mt-6 flex flex-wrap items-center gap-3">
      {choices && choices.clubs.length > 1 ? (
        <select aria-label="Choose a club" className={cx(inputClass, "max-w-xs")} value={id ?? ""} onChange={(e) => router.replace(`/club/next?id=${e.target.value}`, { scroll: false })}>
          {choices.clubs.map((c) => <option key={c.id} value={c.id}>{c.position}. {c.name}</option>)}
        </select>
      ) : null}
      <LinkButton href={`/club?id=${data.club.id}`}>About {data.club.name}</LinkButton>
    </div>
  );
  if (!n) {
    return (
      <div className="flex flex-col gap-10">
        <Hero kit={ROLE_IDENTITY[user.role].kit} title={data.club.name} meta={`${data.competition} ${data.season}`} lead="The next match appears here as soon as the league publishes it.">{chooser}</Hero>
      </div>
    );
  }
  return (
    <div className={cx("flex flex-col gap-14", data.club.id !== id && "opacity-60")}>
      <Hero kit={ROLE_IDENTITY[user.role].kit} title={n.opponent.name}
        meta={`Next for ${data.club.name}, ${n.home ? "at home" : "away"} on ${date(n.day, { weekday: "long", day: "numeric", month: "long" })}`}
        lead={summary(data, n)}
        figures={[
          { label: "in the league", value: ordinal(n.opponent.position), hint: `${data.club.name} ${ordinal(n.club.position)} of ${data.of}`, tone: "mark" },
          { label: "points", value: n.opponent.points, hint: `${data.club.name} ${n.club.points}` },
          { label: n.opponent.there.home ? "won, drawn, lost at home" : "won, drawn, lost away", value: `${n.opponent.there.wins}-${n.opponent.there.draws}-${n.opponent.there.losses}` },
          ...(n.opponent.daysRest !== null ? [{ label: "days since their last league match", value: n.opponent.daysRest, hint: n.club.daysRest !== null ? `${data.club.name} ${n.club.daysRest}` : undefined }] : []),
        ]}>
        {chooser}
      </Hero>
      {n.chances ? <Chances n={n} chances={n.chances} /> : null}
      <StandsOut n={n} clips={clips ?? []} onSee={setPhase} />
      {clips ? <OpponentClips opponent={n.opponent} clips={clips} phase={phase} onPhase={setPhase} onClips={setClips} /> : null}
      <Compare n={n} club={data.club.name} />
      <Shared n={n} club={data.club.name} />
      <Form n={n} />
      {n.squad.some((g) => g.players.length) ? <Squad n={n} /> : null}
      <p className="text-sm text-slate-400">
        Results up to {short(data.asOf)}.{n.uncounted ? ` ${n.uncounted === 1 ? "One match" : `${n.uncounted} matches`} of these two clubs since then will count once the results are updated.` : ""}
      </p>
    </div>
  );
}

function summary(data: NextOpponentPage, n: NextMatch): string {
  const good = n.facts.find((f) => f.good);
  const bad = n.facts.find((f) => !f.good);
  return [good && says(good).title, bad && says(bad).title].filter(Boolean).map((t) => `${t}.`).join(" ")
    || `${ordinal(n.opponent.position)} against ${ordinal(n.club.position)} of ${data.of}.`;
}

/** A fact as a headline and the number behind it. */
function says(f: NextFact): { title: string; detail: string } {
  const rank = f.rank !== null && f.of !== null ? `${ordinal(f.rank)} of ${f.of} in the league` : "";
  const value = f.value?.toFixed(2) ?? "";
  switch (f.key) {
    case "home": return { title: f.good ? "They drop points at home" : "They are hard to beat at home", detail: `${value} points per home match, ${rank}.` };
    case "away": return { title: f.good ? "They struggle away" : "They travel well", detail: `${value} points per away match, ${rank}.` };
    case "conceded": return { title: f.good ? "They let goals in" : "They are hard to score against", detail: `${value} conceded a match, ${rank}.` };
    case "scored": return { title: f.good ? "They find goals hard to come by" : "They score a lot", detail: `${value} goals a match, ${rank}.` };
    case "winning": return { title: `They have won ${f.n} in a row`, detail: "Counting back from their last match." };
    case "losing": return { title: `They have lost ${f.n} in a row`, detail: "Counting back from their last match." };
    case "unbeaten": return { title: `Unbeaten in ${f.n}`, detail: "Counting back from their last match." };
    case "winless": return { title: `No win in ${f.n}`, detail: "Counting back from their last match." };
    case "no_goal": return { title: "They often fail to score", detail: `No goal in ${f.n} of their ${f.of} matches.` };
    case "clean_sheet": return { title: "They often keep a clean sheet", detail: `Nothing conceded in ${f.n} of their ${f.of} matches.` };
    case "one_scorer": return { title: "One player gets the goals", detail: `${f.n} of their ${f.of} league goals.` };
  }
}

function Chances({ n, chances }: { n: NextMatch; chances: { win: number; draw: number; loss: number } }) {
  // Whole numbers that still add up to 100.
  const win = Math.round(chances.win * 100);
  const loss = Math.round(chances.loss * 100);
  const parts = [
    { name: `${n.club.name} win`, value: win, colour: "bg-brand-500" },
    { name: "Draw", value: 100 - win - loss, colour: "bg-slate-500" },
    { name: `${n.opponent.name} win`, value: loss, colour: "bg-slate-200" },
  ];
  return (
    <section aria-labelledby="chances">
      <h2 id="chances" className="mb-5">How it could go</h2>
      <div className="flex gap-0.5" aria-hidden>
        {parts.map((p) => <span key={p.name} className={cx("h-4", p.colour)} style={{ width: `${p.value}%` }} />)}
      </div>
      <dl className="mt-3 flex justify-between gap-4">
        {parts.map((p) => (
          <div key={p.name} className="flex flex-col-reverse justify-end">
            <dt className="flex items-center gap-2 text-sm text-slate-300"><span aria-hidden className={cx("h-2.5 w-2.5", p.colour)} />{p.name}</dt>
            <dd className="display text-5xl tabular-nums">{p.value}%</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 max-w-prose text-sm text-slate-400">
        From both clubs&apos; goals this season and last. Tested on {n.graded.matches} matches of this league, its likeliest result came true {Math.round(n.graded.right * 100)}% of
        the time. Always picking the home side got {Math.round(n.graded.alwaysHome * 100)}%.
      </p>
    </section>
  );
}

/** The clips that show what a fact says: their goals come from how they attack, the ones they let in from how they defend. */
const SHOWN_BY: Partial<Record<NextFact["key"], ClipPhase>> = {
  scored: "attack", no_goal: "attack", one_scorer: "attack", conceded: "defence", clean_sheet: "defence",
};

function StandsOut({ n, clips, onSee }: { n: NextMatch; clips: OpponentClip[]; onSee: (phase: ClipPhase) => void }) {
  const see = (f: NextFact) => {
    const phase = SHOWN_BY[f.key];
    const count = clips.filter((c) => c.phase === phase).length;
    if (!phase || !count) return null;
    return <a href="#clips" onClick={() => onSee(phase)} className="mt-2 inline-block font-semibold text-white underline decoration-brand-500 decoration-2 underline-offset-4">Watch {count === 1 ? "the clip" : `${count} clips`}</a>;
  };
  const columns = [
    { good: true, title: "Where to go at them", edge: "border-brand-500", none: "Nothing in their results is an open door." },
    { good: false, title: "What to watch for", edge: "border-gold", none: "Nothing in their results stands out." },
  ];
  return (
    <section aria-label="What stands out" className="grid gap-x-14 gap-y-10 md:grid-cols-2">
      {columns.map((c) => {
        const facts = n.facts.filter((f) => f.good === c.good);
        return (
          <div key={c.title}>
            <h2 className="mb-6">{c.title}</h2>
            <ul className="flex flex-col gap-6">
              {facts.map((f) => (
                <li key={f.key} className={cx("border-s-4 ps-4", c.edge)}>
                  <h3 className="display text-3xl">{says(f).title}</h3>
                  <p className="mt-1 text-slate-200">
                    {f.player ? <><Player person={f.player} />: </> : null}{says(f).detail}
                  </p>
                  {see(f)}
                </li>
              ))}
              {!facts.length ? <li className="text-slate-300">{c.none}</li> : null}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

function Compare({ n, club }: { n: NextMatch; club: string }) {
  const each = (v: number, side: NextSide) => (side.there.matches ? v / side.there.matches : null);
  const where = (side: NextSide) => (side.there.home ? "at home" : "away");
  const rows = [
    ...n.compare.map((c) => ({
      key: c.key as string, name: c.key === "scored" ? "Goals scored a match" : "Goals conceded a match",
      ours: c.club, theirs: c.opponent, ourNote: c.clubRank ? ordinal(c.clubRank) : "", theirNote: c.opponentRank ? ordinal(c.opponentRank) : "", lower: c.better === "lower",
    })),
    { key: "there-scored", name: `Goals scored, ${club} ${where(n.club)} and ${n.opponent.name} ${where(n.opponent)}`, ours: each(n.club.there.scored, n.club), theirs: each(n.opponent.there.scored, n.opponent), ourNote: where(n.club), theirNote: where(n.opponent), lower: false },
    { key: "there-conceded", name: `Goals conceded, ${club} ${where(n.club)} and ${n.opponent.name} ${where(n.opponent)}`, ours: each(n.club.there.conceded, n.club), theirs: each(n.opponent.there.conceded, n.opponent), ourNote: where(n.club), theirNote: where(n.opponent), lower: true },
  ];
  const most = Math.max(0.1, ...rows.flatMap((r) => [r.ours ?? 0, r.theirs ?? 0]));
  return (
    <section aria-labelledby="compare">
      <h2 id="compare" className="mb-5">Side by side</h2>
      <Key club={club} opponent={n.opponent.name} />
      <ul className="mt-5 flex flex-col gap-7">
        {rows.map((r) => (
          <li key={r.key}>
            <h3 className="mb-2 text-base font-semibold text-slate-100">{r.name}{r.lower ? <span className="font-normal text-slate-400"> (lower is better)</span> : null}</h3>
            {[{ v: r.ours, note: r.ourNote, colour: "bg-brand-500", who: club }, { v: r.theirs, note: r.theirNote, colour: "bg-slate-200", who: n.opponent.name }].map((b) => (
              <div key={b.who} className="mt-1 flex items-center gap-3">
                <span className="h-3.5 min-w-0 flex-1"><span className={cx("block h-full", b.colour)} style={{ width: `${(100 * (b.v ?? 0)) / most}%` }} /></span>
                <span className="w-32 shrink-0 whitespace-nowrap text-end tabular-nums"><span className="sr-only">{b.who}: </span><strong className="text-lg">{b.v === null ? "No match yet" : b.v.toFixed(2)}</strong> <span className="text-sm text-slate-400">{b.note}</span></span>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Key({ club, opponent }: { club: string; opponent: string }) {
  return (
    <p className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-300">
      <span className="flex items-center gap-2"><span aria-hidden className="h-2.5 w-2.5 bg-brand-500" /><bdi>{club}</bdi></span>
      <span className="flex items-center gap-2"><span aria-hidden className="h-2.5 w-2.5 bg-slate-200" /><bdi>{opponent}</bdi></span>
    </p>
  );
}

function Shared({ n, club }: { n: NextMatch; club: string }) {
  const s = n.shared;
  if (!s.count) return null;
  return (
    <section aria-labelledby="shared">
      <h2 id="shared">Against the same teams</h2>
      <p className="mb-5 mt-2 max-w-prose text-lg text-slate-200">
        {s.count === 1 ? "One club has" : `${s.count} clubs have`} played both. {club} took {s.clubPoints} points from {s.clubMatches} {s.clubMatches === 1 ? "match" : "matches"}, {n.opponent.name} {s.opponentPoints} from {s.opponentMatches}.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full max-w-3xl text-start">
          <thead>
            <tr className="border-b border-slate-700 text-sm text-slate-400">
              <th scope="col" className="py-2 pe-4 text-start font-medium">Against</th>
              <th scope="col" className="py-2 pe-4 text-start font-medium"><bdi>{club}</bdi></th>
              <th scope="col" className="py-2 text-start font-medium"><bdi>{n.opponent.name}</bdi></th>
            </tr>
          </thead>
          <tbody>
            {s.rows.map((r) => (
              <tr key={r.id} className="border-b border-slate-800">
                <th scope="row" className="py-2.5 pe-4 text-start font-semibold text-white"><bdi>{r.name}</bdi><span className="block text-sm font-normal text-slate-400">{ordinal(r.position)}</span></th>
                <td className="py-2.5 pe-4">{r.club.map((m) => <Score key={m.date} m={m} />)}</td>
                <td className="py-2.5">{r.opponent.map((m) => <Score key={m.date} m={m} />)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {s.count > s.rows.length ? <p className="mt-2 text-sm text-slate-400">The latest {s.rows.length} are shown.</p> : null}
    </section>
  );
}

const result = (m: ClubResult) => (m.scored > m.conceded ? "Won" : m.scored < m.conceded ? "Lost" : "Drew");

function Score({ m }: { m: ClubResult }) {
  const r = result(m);
  return (
    <span className="block whitespace-nowrap">
      <span className={cx("me-2 font-semibold", r === "Won" ? "text-emerald-400" : r === "Lost" ? "text-rose-300" : "text-slate-300")}>{r}</span>
      <span className="tabular-nums text-white">{m.scored}-{m.conceded}</span>
      <span className="ms-2 text-sm text-slate-400">{m.home ? "home" : "away"}</span>
    </span>
  );
}

function Form({ n }: { n: NextMatch }) {
  return (
    <section aria-labelledby="form">
      <h2 id="form" className="mb-5">The last matches</h2>
      {n.met.length ? (
        <p className="mb-5 text-lg text-slate-200">
          Already met this season: {n.met.map((m) => `${result(m).toLowerCase()} ${m.scored}-${m.conceded} ${m.home ? "at home" : "away"} on ${short(m.date)}`).join(", ")}.
        </p>
      ) : null}
      <div className="grid gap-x-14 gap-y-8 md:grid-cols-2">
        {[n.opponent, n.club].map((side) => (
          <div key={side.id}>
            <h3 className="mb-3"><bdi>{side.name}</bdi></h3>
            <ol className="sheet">
              {side.form.map((m) => (
                <li key={m.date} className="flex items-center justify-between gap-4">
                  <span className="min-w-0"><span className="block truncate font-semibold text-white">{m.home ? "v" : "at"} <bdi>{m.opponent}</bdi></span><span className="text-sm text-slate-400">{short(m.date)}</span></span>
                  <Score m={m} />
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </section>
  );
}

function Squad({ n }: { n: NextMatch }) {
  return (
    <section aria-labelledby="squad">
      <h2 id="squad" className="mb-5">Their squad</h2>
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {n.squad.filter((g) => g.players.length).map((g) => (
          <Card key={g.group}>
            <h3 className="mb-3">{GROUP_NAMES[g.group]}</h3>
            <ul className="flex flex-col gap-1.5 text-slate-200">
              {g.players.map((p) => <li key={p.playerId}><Player person={p} />{p.goals !== null ? <span className="text-gold"> {p.goals} goals</span> : null}</li>)}
            </ul>
          </Card>
        ))}
      </div>
    </section>
  );
}

function Player({ person }: { person: { playerId: string; fullName: string; canOpen: boolean } }) {
  if (!person.canOpen) return <bdi>{person.fullName}</bdi>;
  return <Link href={`/players/${person.playerId}`} className="hover:underline hover:decoration-brand-500 hover:decoration-2 hover:underline-offset-4"><bdi>{person.fullName}</bdi></Link>;
}
