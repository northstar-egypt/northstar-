"use client";

/**
 * "Find the next pro": one academy boy far from Cairo whose game is shaped like a professional's.
 *
 * The pair is chosen by a fixed rule, not by eye (ml/figure_next_pro.py): every professional's
 * closest academy match, kept when the boy is 13 to 15, outside Greater Cairo and Alexandria, and
 * alike only in what the professional does well; the highest match wins. Whether the boy reaches
 * the professional game in the generator's answer key is shown either way. Then the measured
 * stability of the lists over five datasets (ml/README.md, "Find the next pro").
 *
 * The data is the figure's own (public/story/next-pro.sample.json, written by
 * `python -m ml.figure_next_pro`, which refuses to write if its numbers differ from the README).
 * Public: no account needed, and no real person.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

interface Row {
  key: string;
  label: string;
  pro: number;
  boy: number;
  boy90: number;
  share: boolean;
  boyPercentile: number;
}
interface NextPro {
  seed: number;
  boy: {
    name: string;
    age: number;
    position: string;
    academy: string;
    governorate: string;
    governorateAr: string;
    peers: number;
    peersAllAges: boolean;
    reachesProInAnswerKey: boolean;
  };
  pro: { name: string; position: string; age: number; family: string };
  match: {
    percent: number;
    compared: number;
    runnersUp: number[];
    alike: string[];
    alikeKeys: string[];
    differs: string | null;
  };
  style: Row[];
  pattern: { seed: number; pros: number; overlap: number; chance: number }[];
}

const POSITION: Record<string, string> = {
  CB: "centre back", LB: "left back", RB: "right back", CDM: "defensive midfielder", CM: "midfielder",
  CAM: "attacking midfielder", LW: "left winger", RW: "right winger", ST: "striker",
};
const pct = (x: number) => `${Math.round(x * 100)}%`;
const LIMIT = 3;
const clamp = (z: number) => Math.max(-LIMIT, Math.min(LIMIT, z));

export default function NextProPage() {
  const [data, setData] = useState<NextPro | null>(null);
  const [failed, setFailed] = useState(false);
  const [overlay, setOverlay] = useState(false);

  useEffect(() => {
    fetch("/story/next-pro.sample.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  if (failed) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-16 text-slate-300">
        This page&apos;s data is missing. Run <code>python -m ml.figure_next_pro</code> to write it.
      </main>
    );
  }
  if (!data) return <main className="min-h-screen bg-slate-950" />;

  const { boy, pro, match } = data;
  const firstName = boy.name.split(" ")[0];
  const position = POSITION[boy.position] ?? boy.position;
  const alike = new Set(match.alikeKeys);
  const overlaps = data.pattern.map((p) => p.overlap);
  const chances = data.pattern.map((p) => p.chance);
  const peerGroup = boy.peersAllAges ? `academy ${pro.family} of every age` : `academy ${pro.family} his age`;
  const range = (xs: number[]) => `${pct(Math.min(...xs))} to ${pct(Math.max(...xs))}`;

  return (
    <main dir="ltr" className="min-h-screen bg-slate-950 text-slate-100">
      <div className="mx-auto flex max-w-5xl flex-col gap-10 px-4 py-10 sm:py-16">
        <header className="flex items-center justify-between gap-4">
          <Link href="/" className="flex items-center gap-2 font-bold tracking-tight">
            <span className="inline-block h-2.5 w-2.5 rotate-45 bg-sky-400" aria-hidden />
            NorthStar
          </Link>
          <Link href="/login" className="text-sm text-sky-300 hover:underline">
            Sign in
          </Link>
        </header>

        <section className="max-w-3xl">
          <p className="text-sm font-medium uppercase tracking-widest text-emerald-400">Find the next pro</p>
          <h1 className="mt-3 text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
            <Ar>{firstName}</Ar> is a {Math.floor(boy.age)} year old {position} in {boy.governorate}. His game is shaped like a
            professional&apos;s.
          </h1>
          <p className="mt-4 text-lg text-slate-400">
            NorthStar asks how each academy player stands out among boys his own age, and how a professional stands out in
            his league. Not who is better: who plays the same way. Pick a professional, and it lists the academy players
            who play like him, wherever they are.
          </p>
        </section>

        {/* The pair */}
        <section className="grid items-center gap-4 md:grid-cols-[1fr_auto_1fr]">
          <Person
            tone="sky"
            kicker="Academy"
            name={boy.name}
            lines={[
              `${position}, ${boy.age.toFixed(1)}`,
              <><Ar>{boy.academy}</Ar>, {boy.governorate} (<Ar>{boy.governorateAr}</Ar>)</>,
              `compared with ${boy.peers} ${peerGroup}`,
            ]}
          />
          <div className="flex flex-col items-center px-4 py-2 text-center">
            <Ring percent={match.percent} />
            <p className="mt-2 text-sm text-slate-400">style match</p>
          </div>
          <Person
            tone="emerald"
            kicker="Professional"
            name={pro.name}
            lines={[
              `${POSITION[pro.position] ?? pro.position}, ${pro.age.toFixed(1)}`,
              "a season in the league",
              `compared with the league's other ${pro.family}`,
            ]}
          />
        </section>

        {/* The style */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/50 p-4 sm:p-6">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-xl font-semibold">How each stands out among his own peers</h2>
              <p className="mt-1 text-sm text-slate-400">
                The centre line is the average for their peers: {peerGroup} for <Ar>{firstName}</Ar>
                {boy.peersAllAges ? " (too few his own age to compare by year)" : ""}, the league&apos;s {pro.family} for
                the professional. Right of it is more than average.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOverlay((o) => !o)}
              className="rounded-full bg-emerald-500 px-5 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400"
            >
              {overlay ? "Hide the professional" : "Lay the professional over him"}
            </button>
          </div>
          <div className="flex flex-col gap-1.5" role="table" aria-label="Style, boy against professional">
            {data.style.map((r) => (
              <StyleRow key={r.key} row={r} alike={alike.has(r.key)} overlay={overlay} peers={peerGroup} />
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-4 text-xs text-slate-500">
            <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm bg-sky-400" /> <Ar>{firstName}</Ar></span>
            <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rotate-45 bg-emerald-400" /> the professional</span>
            <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm border border-emerald-400/60" /> what makes them alike</span>
          </div>
        </section>

        <section className="grid gap-4 md:grid-cols-2">
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/5 p-6">
            <p className="text-xs font-semibold uppercase tracking-widest text-emerald-300">Why they match</p>
            <ul className="mt-3 flex flex-col gap-2 text-lg">
              {match.alike.map((a) => (
                <li key={a}>Both: {a}</li>
              ))}
            </ul>
            {match.differs ? <p className="mt-3 text-slate-400">Where they differ most: {match.differs}.</p> : null}
          </div>
          <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-6">
            <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">Out of everyone</p>
            <p className="mt-3 text-lg">
              The closest of {match.compared} academy {pro.family} in the dataset. The next closest match{" "}
              {match.runnersUp.slice(0, 3).map((p) => `${p}%`).join(", ")}.
            </p>
            <p className="mt-2 text-slate-400">
              The list looks at every academy on the platform, in every governorate, not only the ones a scout
              already knows.
            </p>
          </div>
        </section>

        <section className="flex flex-col gap-6">
          <div className="max-w-3xl">
            <p className="text-sm font-medium uppercase tracking-widest text-sky-400">What a match does and does not say</p>
            <h2 className="mt-2 text-3xl font-bold tracking-tight">
              A style match is a reason to go and watch. It is not a forecast.
            </h2>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            <Stat
              big={range(overlaps)}
              tone="text-emerald-300"
              title="of the top ten stay the same"
              detail={`when the professional's season is split in two and each half finds its own ten, over ${data.pattern.length} datasets`}
            />
            <Stat
              big={range(chances)}
              tone="text-slate-200"
              title="would by chance"
              detail="two random draws of ten from the same academy position group. Above chance, far from fixed."
            />
            <Stat
              big={boy.reachesProInAnswerKey ? "Yes" : "No"}
              tone={boy.reachesProInAnswerKey ? "text-emerald-300" : "text-amber-300"}
              title={<>does <Ar>{firstName}</Ar> reach the professional game?</>}
              detail={
                boy.reachesProInAnswerKey
                  ? "In the dataset's answer key he does. One boy proves nothing either way."
                  : "Not in the dataset's answer key. Playing like a professional at 15 is not the same as becoming one."
              }
            />
          </div>
        </section>

        <footer className="flex flex-col gap-3 border-t border-slate-800 pt-6 text-sm text-slate-500">
          <p>
            <Ar>{boy.name}</Ar>, <Ar>{boy.academy}</Ar> and <Ar>{pro.name}</Ar> are not real. They come from NorthStar&apos;s synthetic dataset (seed{" "}
            {data.seed}) and its synthetic league; the professional has no club. The pair was chosen by a fixed rule, not by
            eye: every professional&apos;s closest academy match, kept when the boy is 13 to 15, outside Greater Cairo and
            Alexandria, and alike only in things the professional does better than his peers; the highest match wins. The
            last condition was added after the first rule picked a pair alike in what both did badly. The answer key was
            read only at the end. The academy record has no dribbles, headers, interceptions or
            speed, so a full back&apos;s defending is judged on tackles alone. Stability figures are from ml/README.md, &ldquo;Find the next pro&rdquo;.
          </p>
          <div className="flex flex-wrap gap-4">
            <Link href="/" className="text-sky-300 hover:underline">
              NorthStar home
            </Link>
            <Link href="/login" className="text-sky-300 hover:underline">
              Sign in to NorthStar
            </Link>
          </div>
        </footer>
      </div>
    </main>
  );
}

function Person({ tone, kicker, name, lines }: { tone: "sky" | "emerald"; kicker: string; name: string; lines: React.ReactNode[] }) {
  const border = tone === "sky" ? "border-sky-500/40" : "border-emerald-500/40";
  const text = tone === "sky" ? "text-sky-300" : "text-emerald-300";
  return (
    <div className={`rounded-2xl border ${border} bg-slate-900/60 p-6`}>
      <p className={`text-xs font-semibold uppercase tracking-widest ${text}`}>{kicker}</p>
      <p className="mt-2 text-2xl font-bold" dir="rtl" lang="ar">
        {name}
      </p>
      <ul className="mt-2 flex flex-col gap-0.5 text-slate-400">
        {lines.map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ul>
    </div>
  );
}

function Ar({ children }: { children: React.ReactNode }) {
  return <bdi lang="ar">{children}</bdi>;
}

function Ring({ percent }: { percent: number }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 128 128" className="h-32 w-32" role="img" aria-label={`${percent}% style match`}>
      <circle cx="64" cy="64" r={r} fill="none" stroke="#1e293b" strokeWidth="10" />
      <circle
        cx="64"
        cy="64"
        r={r}
        fill="none"
        stroke="#34d399"
        strokeWidth="10"
        strokeLinecap="round"
        strokeDasharray={`${(c * percent) / 100} ${c}`}
        transform="rotate(-90 64 64)"
      />
      <text x="64" y="74" textAnchor="middle" fontSize="30" fontWeight="700" fill="#f1f5f9">
        {percent}%
      </text>
    </svg>
  );
}

function StyleRow({ row, alike, overlay, peers }: { row: Row; alike: boolean; overlay: boolean; peers: string }) {
  // Position on a -3..3 axis as a share of the track's width.
  const at = (z: number) => ((clamp(z) + LIMIT) / (2 * LIMIT)) * 100;
  const left = Math.min(at(0), at(row.boy));
  const width = Math.abs(at(row.boy) - at(0));
  const value = row.share ? pct(row.boy90) : `${row.boy90.toFixed(2)} per 90`;
  return (
    <div
      role="row"
      className={`grid grid-cols-[6rem_1fr] items-center gap-3 rounded-lg px-2 py-1.5 sm:grid-cols-[9rem_1fr_13rem] ${
        alike ? "border border-emerald-400/50 bg-emerald-500/5" : "border border-transparent"
      }`}
    >
      <span role="cell" className="text-sm font-medium text-slate-200">
        {row.label}
      </span>
      <div role="cell" className="relative h-6">
        <div className="absolute inset-y-0 left-1/2 w-px bg-slate-600" />
        <div className="absolute top-1/2 h-px w-full -translate-y-1/2 bg-slate-800" />
        <div className="absolute top-1 h-4 rounded-sm bg-sky-400" style={{ left: `${left}%`, width: `${width}%` }} />
        <div
          className={`absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rotate-45 border-2 border-slate-950 bg-emerald-400 transition-opacity duration-500 ${
            overlay ? "opacity-100" : "opacity-0"
          }`}
          style={{ left: `${at(row.pro)}%` }}
          aria-hidden={!overlay}
        />
      </div>
      <span role="cell" className="col-span-2 text-xs text-slate-400 sm:col-span-1 sm:text-right">
        {value}, above {row.boyPercentile}% of {peers}
      </span>
    </div>
  );
}

function Stat({ big, tone, title, detail }: { big: string; tone: string; title: React.ReactNode; detail: string }) {
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-6">
      <p className={`text-4xl font-bold tabular-nums ${tone}`}>{big}</p>
      <p className="mt-2 text-lg font-semibold text-slate-100">{title}</p>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  );
}
