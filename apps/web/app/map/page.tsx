"use client";

/**
 * "Where the next pros are": the scout allocation result as a map (public, no account).
 *
 * Same scouts, same days, different plans. Every academy is a dot: grey if nobody visits it, a
 * ring if a scout visits and finds no future professional there, green (sized by how many) if a
 * scout visits and sees future professionals, amber if future professionals are there and nobody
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
const SPACING = 7.5;
const one = (x: number) => (Math.abs(x - Math.round(x)) < 0.05 ? Math.round(x).toString() : x.toFixed(1));

type Ring = [number, number][];

/** A governorate's outline as rings of points (the paths are straight lines, M ... L ... Z). */
function rings(d: string): Ring[] {
  return d
    .split("M")
    .filter(Boolean)
    .map((part) => {
      const n = part.match(/-?\d+(\.\d+)?/g)?.map(Number) ?? [];
      const ring: Ring = [];
      for (let i = 0; i + 1 < n.length; i += 2) ring.push([n[i], n[i + 1]]);
      return ring;
    });
}

function inside(rs: Ring[], x: number, y: number): boolean {
  let hit = false;
  for (const r of rs) {
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const [xi, yi] = r[i];
      const [xj, yj] = r[j];
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
    }
  }
  return hit;
}

/** The same "random" numbers every time, so the dots never move between visits. */
function prng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function bounds(rs: Ring[]) {
  const xs = rs.flat().map((p) => p[0]);
  const ys = rs.flat().map((p) => p[1]);
  return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
}

/** A place for each academy inside its governorate and the crop, spaced apart where there is room. */
function place(academies: Academy[]): [number, number][] {
  const out: [number, number][] = new Array(academies.length);
  const taken: [number, number][] = [];
  const byGov = new Map<string, number[]>();
  academies.forEach((a, i) => byGov.set(a.governorate, [...(byGov.get(a.governorate) ?? []), i]));
  [...byGov.keys()].sort().forEach((code, k) => {
    const shape = GOVERNORATE_PATHS[code];
    if (!shape) return;
    const rs = rings(shape.d);
    const b = bounds(rs);
    const x0 = Math.max(b.x0, ZOOM.x + 4);
    const x1 = Math.min(b.x1, ZOOM.x + ZOOM.w - 4);
    const rnd = prng(1000 + k);
    const cx = (b.x0 + b.x1) / 2;
    const cy = (b.y0 + b.y1) / 2;
    for (const i of byGov.get(code)!) {
      let spot: [number, number] | null = null;
      for (let gap = SPACING; gap > 1 && !spot; gap *= 0.75) {
        for (let t = 0; t < 400 && !spot; t++) {
          const x = x0 + rnd() * Math.max(0, x1 - x0);
          const y = b.y0 + rnd() * (b.y1 - b.y0);
          if (inside(rs, x, y) && taken.every(([u, v]) => (u - x) ** 2 + (v - y) ** 2 >= gap * gap)) spot = [x, y];
        }
      }
      // A governorate too small to hold its dots (Luxor is a sliver at this scale): a tight cluster.
      if (!spot) {
        const n = taken.length;
        spot = [cx + Math.cos(n) * 3 * Math.sqrt(n % 7), cy + Math.sin(n) * 3 * Math.sqrt(n % 7)];
      }
      taken.push(spot);
      out[i] = spot;
    }
  });
  return out;
}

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

  const spots = useMemo(() => (data ? place(data.dots.academies) : []), [data]);
  const base = useMemo(() => {
    const shape = data && GOVERNORATE_PATHS[data.base];
    if (!shape) return null;
    const b = bounds(rings(shape.d));
    return [(b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2] as [number, number];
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
              fill={hover === code ? "#1e293b" : "#0f172a"}
              stroke="#334155"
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
                    fill="#34d399"
                    filter={`url(#glow-${name.replace(/\W/g, "")})`}
                    style={{ transition: "all 400ms" }}
                  />
                );
              }
              if (visited) return <circle key={i} cx={x} cy={y} r={2.6} fill="none" stroke="#38bdf8" strokeWidth={1.2} />;
              if (a.pros > 0) {
                return (
                  <circle key={i} cx={x} cy={y} r={2.2 + 1.1 * Math.sqrt(a.pros)} fill="#f59e0b33" stroke="#f59e0b" strokeWidth={1} />
                );
              }
              return <circle key={i} cx={x} cy={y} r={1.8} fill="#475569" />;
            })}
            {base ? (
              <g>
                <path
                  d={`M${base[0]},${base[1] - 6} L${base[0] + 5},${base[1]} L${base[0]},${base[1] + 6} L${base[0] - 5},${base[1]} Z`}
                  fill="#fbbf24"
                  stroke="#020617"
                  strokeWidth={1}
                />
                <text x={base[0] + 8} y={base[1] - 6} fontSize="9" fill="#fde68a">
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
          <p className="text-sm font-medium uppercase tracking-widest text-sky-400">Where the next pros are</p>
          <h1 className="mt-3 text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
            Same scouts, same {budget} days. NorthStar sees{" "}
            <span className={gain >= 0 ? "text-emerald-300" : "text-amber-300"}>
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

        <section className="flex flex-col gap-4 rounded-2xl border border-slate-800 bg-slate-900/50 p-4 sm:p-6">
          <div className="flex flex-wrap items-center gap-4">
            <button
              type="button"
              onClick={() => setPlaying((p) => !p)}
              className="rounded-full bg-sky-500 px-5 py-2 text-sm font-semibold text-slate-950 hover:bg-sky-400"
            >
              {playing ? "Pause" : "Play the season"}
            </button>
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
                className="w-full accent-sky-400"
                aria-label="Scout-days a season"
              />
              <span className="w-10 text-right text-lg font-semibold tabular-nums">{budget}</span>
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-400">Compare NorthStar with:</span>
            {comparisons.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setOther(p)}
                className={`rounded-full border px-3 py-1 ${
                  p === other ? "border-sky-400 bg-sky-500/15 text-sky-100" : "border-slate-700 text-slate-300 hover:bg-slate-800"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-slate-400">NorthStar&apos;s plan:</span>
            {[FAIR, GREEDY].map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setOurs(p)}
                className={`rounded-full border px-3 py-1 ${
                  p === OURS ? "border-emerald-400 bg-emerald-500/15 text-emerald-100" : "border-slate-700 text-slate-300 hover:bg-slate-800"
                }`}
              >
                {p === FAIR ? "Every governorate first" : "Most future pros"}
              </button>
            ))}
            <span className="text-slate-500">
              {OURS === FAIR
                ? "visits as many governorates as the days allow, then goes where it expects the most future pros"
                : "goes wherever future pros are cheapest to reach, even if far governorates get no visit"}
            </span>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            {panel(other, "text-slate-200")}
            {panel(OURS, "text-emerald-300")}
          </div>

          <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs text-slate-400">
            <Legend>
              <circle cx="7" cy="7" r="5" fill="#34d399" />
              <span>visited, future pros seen</span>
            </Legend>
            <Legend>
              <circle cx="7" cy="7" r="4.5" fill="#f59e0b33" stroke="#f59e0b" />
              <span>future pros nobody saw</span>
            </Legend>
            <Legend>
              <circle cx="7" cy="7" r="3.5" fill="none" stroke="#38bdf8" strokeWidth="1.5" />
              <span>visited, none there</span>
            </Legend>
            <Legend>
              <circle cx="7" cy="7" r="2.5" fill="#475569" />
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

        <section className="grid gap-4 md:grid-cols-3">
          <Stat
            big={one(ours.seen)}
            tone="text-emerald-300"
            title="future pros NorthStar's scouts see"
            detail={`with ${budget} scout-days, mean of ${data.seeds.length} national systems`}
          />
          <Stat big={one(theirs.seen)} tone="text-slate-200" title={`with "${other.toLowerCase()}"`} detail={`the same ${budget} days, spent by a fixed rule`} />
          <Stat
            big={`${Math.round((100 * ours.seen) / Math.max(1, perfect.seen))}%`}
            tone="text-sky-300"
            title="of what perfect knowledge would see"
            detail={`a plan that knew who makes it would see ${one(perfect.seen)}; nobody can, which is why it is the ceiling`}
          />
        </section>

        <footer className="flex flex-col gap-3 border-t border-slate-800 pt-6 text-sm text-slate-500">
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
            <Link href="/" className="text-sky-300 hover:underline">
              About NorthStar
            </Link>
            <Link href="/login" className="text-sky-300 hover:underline">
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
    <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-6">
      <p className={`text-5xl font-bold tabular-nums ${tone}`}>{big}</p>
      <p className="mt-2 text-lg font-semibold text-slate-100">{title}</p>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  );
}
