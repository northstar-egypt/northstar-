"use client";

/**
 * "Where the next pros are": the scout allocation result as a map (public, no account).
 *
 * Same scouts, same days, different plans. Each governorate is shaded by the future professionals
 * a plan's scouts get to see there; NorthStar's plan (the pathway model's chances, a knapsack over
 * travel days) is drawn beside a plan the viewer picks. The slider is the season's budget of
 * scout-days.
 *
 * The data is public/story/scouting-map.sample.json, written by `python -m ml.scouting_map`: the
 * evaluation in ml/README.md "Where scouts should go", at more budgets and by governorate. That
 * script refuses to write unless its totals equal the README's, so this screen cannot drift from
 * the graded numbers. No plan is called "today": nobody has measured how Egypt's scouts actually
 * travel, so the comparisons are plans, not a claim about anyone's habits.
 */

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { EGYPT_VIEWBOX, GOVERNORATE_PATHS } from "@/components/egypt-map-data";

interface PlanAtBudget {
  seen: number;
  /** governorate: [future pros seen, academies visited], means over the seeds. */
  byGovernorate: Record<string, [number, number]>;
}
interface MapData {
  seeds: number[];
  players: number;
  academies: number;
  base: string;
  budgets: number[];
  governorates: Record<string, { name: string; academies: number; days: number; pros: number }>;
  plans: Record<string, Record<string, PlanAtBudget>>;
}

const OURS = "NorthStar";
const PERFECT = "Perfect knowledge";
const STEPS = ["#0c4a6e", "#0369a1", "#0284c7", "#0ea5e9", "#38bdf8", "#7dd3fc"];
const UNSEEN = "#1e293b";
const one = (x: number) => (Math.abs(x - Math.round(x)) < 0.05 ? Math.round(x).toString() : x.toFixed(1));

/** The middle of a governorate's outline, for the scouts' base marker. */
function middle(d: string): [number, number] {
  const nums = d.match(/-?\d+(\.\d+)?/g)?.map(Number) ?? [0, 0];
  const xs = nums.filter((_, i) => i % 2 === 0);
  const ys = nums.filter((_, i) => i % 2 === 1);
  return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
}

export default function MapPage() {
  const [data, setData] = useState<MapData | null>(null);
  const [failed, setFailed] = useState(false);
  const [budget, setBudget] = useState(30);
  const [other, setOther] = useState("Every governorate in turn");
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

  const base = useMemo(() => (data && GOVERNORATE_PATHS[data.base] ? middle(GOVERNORATE_PATHS[data.base].d) : null), [data]);

  if (failed) {
    return (
      <main className="min-h-screen bg-slate-950 p-10 text-slate-300">
        The map&apos;s data is missing. Run <code>python -m ml.scouting_map</code>.
      </main>
    );
  }
  if (!data) return <main className="min-h-screen bg-slate-950" />;

  const ours = data.plans[OURS][String(budget)];
  const theirs = data.plans[other][String(budget)];
  const perfect = data.plans[PERFECT][String(budget)];
  const gain = ours.seen - theirs.seen;
  const reached = (p: PlanAtBudget) => Object.keys(p.byGovernorate).length;
  // One colour scale for both maps, so the same shade means the same number on either side.
  const top = Math.max(1, ...[ours, theirs].flatMap((p) => Object.values(p.byGovernorate).map((v) => v[0])));
  const comparisons = Object.keys(data.plans).filter((p) => p !== OURS && p !== PERFECT);
  const g = hover ? data.governorates[hover] : null;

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
            {data.academies} academies across all 27 governorates. A visit lets a scout see every player there; the
            further from {data.governorates[data.base]?.name ?? "the base"}, the more days it costs. NorthStar spends the
            days where its model expects future professionals to be.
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

          <div className="grid gap-6 md:grid-cols-2">
            {[
              { name: other, plan: theirs, accent: "text-slate-200" },
              { name: OURS, plan: ours, accent: "text-sky-300" },
            ].map(({ name, plan, accent }) => (
              <figure key={name} className="flex flex-col gap-2">
                <figcaption className="flex items-baseline justify-between gap-3">
                  <span className="font-semibold">{name}</span>
                  <span className="text-sm text-slate-400">
                    <span className={`text-3xl font-bold tabular-nums ${accent}`}>{one(plan.seen)}</span> future pros seen,{" "}
                    {reached(plan)} governorates
                  </span>
                </figcaption>
                <svg
                  viewBox={EGYPT_VIEWBOX}
                  className="h-auto w-full"
                  role="img"
                  aria-label={`${name}: future professionals seen by governorate with ${budget} scout-days`}
                  onMouseLeave={() => setHover(null)}
                >
                  {Object.entries(GOVERNORATE_PATHS).map(([code, shape]) => {
                    const v = plan.byGovernorate[code];
                    const fill = v ? STEPS[Math.min(STEPS.length - 1, Math.floor((v[0] / top) * (STEPS.length - 1) + 0.5))] : UNSEEN;
                    return (
                      <path
                        key={code}
                        d={shape.d}
                        fill={fill}
                        stroke={hover === code ? "#f8fafc" : "#020617"}
                        strokeWidth={hover === code ? 2 : 0.8}
                        strokeLinejoin="round"
                        onMouseEnter={() => setHover(code)}
                        style={{ transition: "fill 400ms" }}
                      >
                        <title>
                          {`${data.governorates[code]?.name ?? shape.name}: ${v ? `${one(v[0])} future pros seen, ${one(v[1])} academies visited` : "not visited"}`}
                        </title>
                      </path>
                    );
                  })}
                  {base ? (
                    <g pointerEvents="none">
                      <circle cx={base[0]} cy={base[1]} r={6} fill="#fbbf24" stroke="#020617" strokeWidth={1.5} />
                      <text x={base[0] + 10} y={base[1] + 4} fontSize="13" fill="#fde68a">
                        scouts&apos; base
                      </text>
                    </g>
                  ) : null}
                </svg>
              </figure>
            ))}
          </div>

          <p className="h-6 text-sm text-slate-300" aria-live="polite">
            {g && hover ? (
              <>
                <span className="font-semibold">{g.name}</span>
                <span className="text-slate-400">
                  {`: ${g.academies} ${g.academies === 1 ? "academy" : "academies"}, ${one(g.pros)} future pros there, ${g.days} ${
                    g.days === 1 ? "day" : "days"
                  } a visit. ${other} sees ${one(theirs.byGovernorate[hover]?.[0] ?? 0)}; NorthStar sees ${one(
                    ours.byGovernorate[hover]?.[0] ?? 0,
                  )}.`}
                </span>
              </>
            ) : (
              <span className="text-slate-500">Point at a governorate for its numbers. Darker blue is fewer, dark slate is not visited.</span>
            )}
          </p>
        </section>

        <section className="grid gap-4 md:grid-cols-3">
          <Stat big={one(ours.seen)} tone="text-sky-300" title="future pros NorthStar's scouts see" detail={`with ${budget} scout-days, mean of ${data.seeds.length} national systems`} />
          <Stat big={one(theirs.seen)} tone="text-slate-200" title={`with "${other.toLowerCase()}"`} detail={`the same ${budget} days, spent by a fixed rule`} />
          <Stat
            big={`${Math.round((100 * ours.seen) / Math.max(1, perfect.seen))}%`}
            tone="text-emerald-300"
            title="of what perfect knowledge would see"
            detail={`a plan that knew who makes it would see ${one(perfect.seen)}; nobody can, which is why it is the ceiling`}
          />
        </section>

        <footer className="flex flex-col gap-3 border-t border-slate-800 pt-6 text-sm text-slate-500">
          <p>
            Synthetic data: {data.seeds.length} national academy systems of {data.players.toLocaleString("en")} players each,
            from NorthStar&apos;s generator, averaged. Academies are spread over the governorates by population and players
            are spread over academies at random, so every governorate has talent in proportion to its people. The gain
            comes from NorthStar reading each player&apos;s matches and tests, not from any region being better. The
            plans it is compared with are fixed rules, not a description of how anyone scouts today. Who makes it is the
            generator&apos;s answer key, which a real deployment would only learn years later.
          </p>
          <p>
            Method and graded numbers: ml/README.md, &quot;Where scouts should go&quot;.
          </p>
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

function Stat({ big, tone, title, detail }: { big: string; tone: string; title: string; detail: string }) {
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-6">
      <p className={`text-5xl font-bold tabular-nums ${tone}`}>{big}</p>
      <p className="mt-2 text-lg font-semibold text-slate-100">{title}</p>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  );
}
