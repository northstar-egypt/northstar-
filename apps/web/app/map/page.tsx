"use client";

/**
 * "Where the next pros are": the scout allocation result as a map (public, no account).
 *
 * Same scouts, same days, different plans. Every academy is a dot: grey if nobody visits it, a
 * ring if a scout visits and finds no future professional there, gold (sized by how many) if a
 * scout visits and sees future professionals, a red ring if future professionals are there and nobody
 * comes. NorthStar's plan (the pathway model's chances, a knapsack over travel days) is drawn
 * beside a plan the viewer picks; the slider is the season's budget of scout-days. NorthStar has
 * two plans: "every governorate first" (the default: as many governorates as the days allow, then
 * the most expected future pros) and "most future pros" (the knapsack alone, which leaves far
 * governorates out); ml/README.md "Every governorate first" gives what each costs. The map is
 * cropped to the Nile valley and the Delta, where nearly all academies are.
 *
 * The data is public/story/scouting-map.sample.json, written by `python -m ml.scouting_map`: the
 * evaluation in ml/README.md "Where scouts should go", at more budgets. That script refuses to
 * write unless its totals equal the README's, so this screen cannot drift from the graded numbers.
 * The dots are one of the five national systems (one seed), academy by academy; the headline and
 * the cards are means over all five. A dot's place inside its governorate is drawn, not real: the
 * synthetic academies have a governorate and no address. No plan is called "today": nobody has
 * measured how Egypt's scouts actually travel, so the comparisons are plans, not a claim about
 * anyone's habits.
 */

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { GOVERNORATE_PATHS } from "@/components/egypt-map-data";
import { PublicHeader } from "@/components/public-header";
import { Button, Chip } from "@/components/ui";
import { bounds, placeAcademies, rings, type Point } from "@/lib/academy-dots";

interface PlanAtBudget {
  seen: number;
  /** governorate: [future pros seen, academies visited], means over the seeds. */
  byGovernorate: Record<string, [number, number]>;
}
interface Academy {
  governorate: string;
  players: number;
  pros: number;
}
interface MapData {
  seeds: number[];
  players: number;
  academies: number;
  base: string;
  budgets: number[];
  governorates: Record<string, { name: string; academies: number; days: number; pros: number }>;
  plans: Record<string, Record<string, PlanAtBudget>>;
  dots: { seed: number; academies: Academy[]; visits: Record<string, Record<string, number[]>> };
}

/** NorthStar's two plans: cover every governorate first (the default), or chase the most pros. */
const FAIR = "NorthStar, every governorate";
const GREEDY = "NorthStar, most pros";
const PERFECT = "Perfect knowledge";
/** The crop: the Delta, the Nile valley down to Aswan, Suez and the edge of Sinai. */
const ZOOM = { x: 190, y: 0, w: 270, h: 532 };
const one = (x: number) => (Math.abs(x - Math.round(x)) < 0.05 ? Math.round(x).toString() : x.toFixed(1));

export default function MapPage() {
  const [data, setData] = useState<MapData | null>(null);
  const [failed, setFailed] = useState(false);
  const [budget, setBudget] = useState(30);
  const [other, setOther] = useState("Every governorate in turn");
  const [ours_, setOurs] = useState(FAIR);
  const [hover, setHover] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    fetch("/story/scouting-map.sample.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((d: MapData) => setData(d))
      .catch(() => setFailed(true));
  }, []);

  // Playing steps the budget up one notch every 700 ms, from the start if it is at the end.
  useEffect(() => {
    if (!playing || !data) return;
    const budgets = data.budgets;
    setBudget((b) => (b >= budgets[budgets.length - 1] ? budgets[0] : b));
    timer.current = setInterval(() => {
      setBudget((b) => {
        const next = budgets.find((x) => x > b);
        if (next == null) {
          setPlaying(false);
          return b;
        }
        return next;
      });
    }, 700);
    return () => {
      if (timer.current) clearInterval(timer.current);
    };
  }, [playing, data]);

  const spots = useMemo(() => (data ? placeAcademies(data.dots.academies, ZOOM) : []), [data]);
  const base = useMemo(() => {
    const shape = data && GOVERNORATE_PATHS[data.base];
    if (!shape) return null;
    const b = bounds(rings(shape.d));
    return [(b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2] as Point;
  }, [data]);

  if (failed) {
    return (
      <main className="min-h-screen bg-slate-950 p-10 text-slate-300">
        The map&apos;s data is missing. Run <code>python -m ml.scouting_map</code>.
      </main>
    );
  }
  if (!data) return <main className="min-h-screen bg-slate-950" />;

  const OURS = ours_;
  const ours = data.plans[OURS][String(budget)];
  const theirs = data.plans[other][String(budget)];
  const perfect = data.plans[PERFECT][String(budget)];
  const gain = ours.seen - theirs.seen;
  const comparisons = Object.keys(data.plans).filter((p) => p !== FAIR && p !== GREEDY && p !== PERFECT);
  const academies = data.dots.academies;
  const allPros = academies.reduce((s, a) => s + a.pros, 0);
  const g = hover ? data.governorates[hover] : null;

  const panel = (name: string, accent: string) => {
    const visits = new Set(data.dots.visits[name][String(budget)]);
    const seen = academies.reduce((s, a, i) => s + (visits.has(i) ? a.pros : 0), 0);
    const reached = new Set([...visits].map((i) => academies[i].governorate)).size;
    return (
      <figure key={name} className="flex flex-col items-center gap-2">
        <figcaption className="text-center">
          <span className="block font-semibold">{name}</span>
          <span className="text-sm text-slate-400">
            <span className={`text-3xl font-bold tabular-nums ${accent}`}>{seen}</span> of {allPros} future pros seen,{" "}
            {visits.size} academies in {reached} of 27 governorates
          </span>
        </figcaption>
        <svg
          viewBox={`${ZOOM.x} ${ZOOM.y} ${ZOOM.w} ${ZOOM.h}`}
          className="h-[min(72vh,640px)] w-auto max-w-full"
          role="img"
          aria-label={`${name}: academies visited and future professionals seen with ${budget} scout-days`}
          onMouseLeave={() => setHover(null)}
        >
          <defs>
            <filter id={`glow-${name.replace(/\W/g, "")}`} x="-1" y="-1" width="3" height="3">
              <feGaussianBlur stdDeviation="2.2" result="b" />
              <feMerge>
                <feMergeNode in="b" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>
          {Object.entries(GOVERNORATE_PATHS).map(([code, shape]) => (
            <path
              key={code}
              d={shape.d}
              fill={hover === code ? "#232327" : "#151517"}
              stroke="#3a3a40"
              strokeWidth={0.7}
              strokeLinejoin="round"
              onMouseEnter={() => setHover(code)}
            >
              <title>{data.governorates[code]?.name ?? shape.name}</title>
            </path>
          ))}
          <g pointerEvents="none">
            {academies.map((a, i) => {
              const [x, y] = spots[i] ?? [0, 0];
              const visited = visits.has(i);
              if (visited && a.pros > 0) {
                return (
                  <circle
                    key={i}
                    cx={x}
                    cy={y}
                    r={2.6 + 1.3 * Math.sqrt(a.pros)}
                    fill="#f0c75e"
                    filter={`url(#glow-${name.replace(/\W/g, "")})`}
                    style={{ transition: "all 400ms" }}
                  />
                );
              }
              if (visited) return <circle key={i} cx={x} cy={y} r={2.6} fill="none" stroke="#b4b4bb" strokeWidth={1.2} />;
              if (a.pros > 0) {
                return (
                  <circle key={i} cx={x} cy={y} r={2.2 + 1.1 * Math.sqrt(a.pros)} fill="none" stroke="#ff4252" strokeWidth={1} />
                );
              }
              return <circle key={i} cx={x} cy={y} r={1.8} fill="#77777f" />;
            })}
            {base ? (
              <g>
                <path
                  d={`M${base[0]},${base[1] - 6} L${base[0] + 5},${base[1]} L${base[0]},${base[1] + 6} L${base[0] - 5},${base[1]} Z`}
                  fill="#ffffff"
                  stroke="#0a0a0b"
                  strokeWidth={1}
                />
                <text x={base[0] + 8} y={base[1] - 6} fontSize="9" fill="#ffffff">
                  scouts&apos; base
                </text>
              </g>
            ) : null}
          </g>
        </svg>
      </figure>
    );
  };

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100">
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-10 sm:py-14">
        <PublicHeader />

        <section className="max-w-3xl">
          <h1 className="mt-3">
            Same scouts, same {budget} days. NorthStar sees{" "}
            <span className={gain >= 0 ? "text-gold" : "text-amber-300"}>
              {gain >= 0 ? `${one(gain)} more` : `${one(-gain)} fewer`}
            </span>{" "}
            future professionals.
          </h1>
          <p className="mt-4 text-lg text-slate-400">
            Every dot is an academy. A visit lets a scout see every player there, and the further from{" "}
            {data.governorates[data.base]?.name ?? "the base"}, the more days it costs. NorthStar spends the days where
            its model, reading each player&apos;s matches and tests, expects future professionals to be.
          </p>
        </section>

        <section className="flex flex-col gap-5 border-t-2 border-white pt-6">
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="primary" onClick={() => setPlaying((p) => !p)}>
              {playing ? "Pause" : "Play the season"}
            </Button>
            <label className="flex flex-1 items-center gap-3 text-sm text-slate-300">
              <span className="whitespace-nowrap">Scout-days a season</span>
              <input
                type="range"
                min={data.budgets[0]}
                max={data.budgets[data.budgets.length - 1]}
                step={data.budgets[1] - data.budgets[0]}
                value={budget}
                onChange={(e) => {
                  setPlaying(false);
                  setBudget(Number(e.target.value));
                }}
                className="w-full accent-brand-400"
                aria-label="Scout-days a season"
              />
              <span className="w-10 text-right text-lg font-semibold tabular-nums">{budget}</span>
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-400">Compare NorthStar with:</span>
            {comparisons.map((p) => (
              <Chip key={p} active={p === other} onClick={() => setOther(p)}>
                {p}
              </Chip>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-400">NorthStar&apos;s plan:</span>
            {[FAIR, GREEDY].map((p) => (
              <Chip key={p} active={p === OURS} onClick={() => setOurs(p)}>
                {p === FAIR ? "Every governorate first" : "Most future pros"}
              </Chip>
            ))}
            <span className="text-slate-500">
              {OURS === FAIR
                ? "visits as many governorates as the days allow, then goes where it expects the most future pros"
                : "goes wherever future pros are cheapest to reach, even if far governorates get no visit"}
            </span>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            {panel(other, "text-slate-200")}
            {panel(OURS, "text-gold")}
          </div>

          <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs text-slate-400">
            <Legend>
              <circle cx="7" cy="7" r="5" fill="#f0c75e" />
              <span>visited, future pros seen</span>
            </Legend>
            <Legend>
              <circle cx="7" cy="7" r="4.5" fill="none" stroke="#ff4252" />
              <span>future pros nobody saw</span>
            </Legend>
            <Legend>
              <circle cx="7" cy="7" r="3.5" fill="none" stroke="#b4b4bb" strokeWidth="1.5" />
              <span>visited, none there</span>
            </Legend>
            <Legend>
              <circle cx="7" cy="7" r="2.5" fill="#77777f" />
              <span>not visited</span>
            </Legend>
          </div>

          <p className="h-6 text-center text-sm text-slate-300" aria-live="polite">
            {g && hover ? (
              <>
                <span className="font-semibold">{g.name}</span>
                <span className="text-slate-400">
                  {`: ${g.academies} ${g.academies === 1 ? "academy" : "academies"}, ${g.days} ${g.days === 1 ? "day" : "days"} a visit. Across the five systems, ${other.toLowerCase()} sees ${one(
                    theirs.byGovernorate[hover]?.[0] ?? 0,
                  )} of its ${one(g.pros)} future pros a season; NorthStar sees ${one(ours.byGovernorate[hover]?.[0] ?? 0)}.`}
                </span>
              </>
            ) : (
              <span className="text-slate-500">Point at a governorate for its numbers.</span>
            )}
          </p>
        </section>

        <section className="grid gap-x-12 gap-y-8 md:grid-cols-3">
          <Stat
            big={one(ours.seen)}
            tone="text-gold"
            title="future pros NorthStar's scouts see"
            detail={`with ${budget} scout-days, mean of ${data.seeds.length} national systems`}
          />
          <Stat big={one(theirs.seen)} tone="text-slate-200" title={`with "${other.toLowerCase()}"`} detail={`the same ${budget} days, spent by a fixed rule`} />
          <Stat
            big={`${Math.round((100 * ours.seen) / Math.max(1, perfect.seen))}%`}
            tone="text-white"
            title="of what perfect knowledge would see"
            detail={`a plan that knew who makes it would see ${one(perfect.seen)}; nobody can, which is why it is the ceiling`}
          />
        </section>

        <footer className="flex flex-col gap-3 border-t border-slate-800 pt-6 text-sm text-slate-500 [&_p]:[unicode-bidi:isolate]">
          <p>
            Synthetic data from NorthStar&apos;s generator: {data.seeds.length} national academy systems of{" "}
            {data.players.toLocaleString("en")} players each. The maps draw one of them (seed {data.dots.seed}) academy by
            academy; the headline and the cards are the mean of all five. Academies are spread over the governorates by
            population and players over academies at random, so every governorate has talent in proportion to its people,
            and a dot&apos;s place inside its governorate is drawn, not an address. The gain comes from NorthStar reading
            each player&apos;s matches and tests, not from any region being better. The plans it is compared with are fixed
            rules, not a description of how anyone scouts today. Who makes it is the generator&apos;s answer key, which a
            real deployment would only learn years later. The map shows the Nile valley and the Delta; a few academies in
            the desert governorates are drawn at the edge of their governorate.
          </p>
          <p>Method and graded numbers: ml/README.md, &quot;Where scouts should go&quot;.</p>
          <div className="flex flex-wrap gap-4">
            <Link href="/" className="text-brand-300 hover:underline">
              About NorthStar
            </Link>
            <Link href="/login" className="text-brand-300 hover:underline">
              Sign in
            </Link>
          </div>
        </footer>
      </div>
    </main>
  );
}

function Legend({ children }: { children: React.ReactNode }) {
  const [mark, label] = Array.isArray(children) ? children : [children, null];
  return (
    <span className="flex items-center gap-1.5">
      <svg width="14" height="14" aria-hidden>
        {mark}
      </svg>
      {label}
    </span>
  );
}

function Stat({ big, tone, title, detail }: { big: string; tone: string; title: string; detail: string }) {
  return (
    <div className="border-t-2 border-white pt-4">
      <p className={`display text-7xl tabular-nums ${tone}`}>{big}</p>
      <p className="mt-2 text-lg font-semibold text-slate-100">{title}</p>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  );
}
