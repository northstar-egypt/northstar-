"use client";

/**
 * The Egypt simulator: the federation moves the scouting days and picks the rule, and sees how
 * many future professionals are found or missed, and where.
 *
 * Nothing is computed here. Every answer was worked out by `python -m ml.scouting_map`, the graded
 * scout allocation in ml/README.md "Where scouts should go", so the screen is instant and cannot
 * drift from the README. There is a control only for what that evaluation ran: the budget of
 * scout-days, and NorthStar's two plans.
 *
 * It opens on the stronger rule and says what is uncomfortable too. Covering every governorate first,
 * one click away, costs future professionals when days are scarce, and at some budgets it finds fewer
 * than visiting the nearest academies. Every difference comes with its range over the simulated
 * countries. People are counted in whole numbers.
 */

import { useEffect, useState } from "react";
import { FoundCurve, FoundMapByGovernorate, MissedList } from "@/components/simulator-charts";
import { Banner, Card, Chip, ErrorState, SectionTitle, Skeleton } from "@/components/ui";
import {
  FAIR, GREEDY, NEAREST, PERFECT, difference, getScoutingPlans, moreOrFewer, spreadWords, type ScoutingPlans,
} from "@/lib/scouting-plans";

const RULES = [
  { plan: GREEDY, label: "Go where the chance is highest", words: "Every day goes where the most future pros can be reached for it. Far governorates can be left out." },
  { plan: FAIR, label: "Cover every governorate first", words: "Visit as many governorates as the days allow, then go where the chance is highest." },
];

export default function SimulatorPage() {
  const [data, setData] = useState<ScoutingPlans | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let alive = true;
    setError(null);
    getScoutingPlans()
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : "The simulation could not be loaded."));
    return () => {
      alive = false;
    };
  }, [version]);

  if (error) return <ErrorState title="Could not load the simulator" onRetry={() => setVersion((v) => v + 1)}>{error}</ErrorState>;
  if (!data) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-24" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  return <Simulator data={data} />;
}

function Simulator({ data }: { data: ScoutingPlans }) {
  const [days, setDays] = useState(60);
  const [plan, setPlan] = useState(GREEDY);

  const all = Math.round(Object.values(data.governorates).reduce((sum, g) => sum + g.pros, 0));
  // The slider ends at the first budget that pays for every academy: after it nothing changes.
  const enough = data.budgets.find((b) => data.plans[plan][String(b)].visits >= data.academies) ?? data.budgets[data.budgets.length - 1];
  const budgets = data.budgets.filter((b) => b <= enough);
  const step = budgets[1] - budgets[0];

  const now = data.plans[plan][String(days)];
  const other = RULES.find((r) => r.plan !== plan) ?? RULES[0];
  const otherNow = data.plans[other.plan][String(days)];
  const nearest = data.plans[NEAREST][String(days)];
  const perfect = data.plans[PERFECT][String(days)];
  const next = data.plans[plan][String(days + step)];
  const countries = data.seeds.length;
  const found = Math.round(now.seen);
  const swap = difference(otherNow, now);
  const reach = Math.round(otherNow.governorates) - Math.round(now.governorates);
  const lead = difference(now, nearest);
  const everyone = days >= enough;

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <div>
          <h1>Egypt simulator</h1>
          <p className="mt-2 max-w-2xl text-lg text-slate-400">
            Decide how many days scouts travel and how those days are spent. See how many future professionals are found, and how many are missed.
          </p>
        </div>
        <Banner tone="info" title="Simulated">
          These are made-up players in a made-up set of academies, not Egypt&apos;s real ones. It shows how the choices compare, not how many players Egypt will find.
        </Banner>
      </div>

      <section aria-label="Your choices" className="grid gap-8 border-t-2 border-white pt-6 lg:grid-cols-2">
        <div>
          <div className="flex items-baseline justify-between gap-4">
            <label htmlFor="scout-days" className="text-lg font-semibold text-white">Scouting days in a season</label>
            <output htmlFor="scout-days" className="display text-5xl tabular-nums text-white">{days}</output>
          </div>
          <input
            id="scout-days"
            type="range"
            min={budgets[0]}
            max={enough}
            step={step}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            aria-valuetext={`${days} days`}
            className="mt-3 h-11 w-full"
          />
          <p className="flex justify-between text-sm text-slate-500">
            <span>{budgets[0]}</span>
            <bdi>{`${enough}, enough to visit every academy`}</bdi>
          </p>
        </div>
        <div>
          <p className="mb-3 text-lg font-semibold text-white">How the days are spent</p>
          <div role="group" aria-label="How the days are spent" className="flex flex-wrap gap-2">
            {RULES.map((r) => (
              <Chip key={r.plan} active={plan === r.plan} onClick={() => setPlan(r.plan)}>{r.label}</Chip>
            ))}
          </div>
          <p className="mt-3 text-sm text-slate-400">{RULES.find((r) => r.plan === plan)?.words}</p>
        </div>
      </section>

      <section aria-label="What happens" className="flex flex-col gap-6">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-6 lg:grid-cols-4">
          <Figure value={found} label={`future pros found, of ${all}`} tone="text-gold" />
          <Figure value={all - found} label="future pros missed" />
          <Figure value={Math.round(now.governorates)} label={`of ${Object.keys(data.governorates).length} governorates visited`} />
          <Figure value={Math.round(now.visits)} label={`of ${data.academies} academies visited`} />
        </dl>
        <ul className="flex max-w-3xl flex-col gap-2 text-slate-300 [&_li]:[unicode-bidi:plaintext]" aria-live="polite">
          {everyone ? (
            <li>Every academy gets a visit, so nobody is missed and the rule no longer matters. More days would find nobody new.</li>
          ) : (
            <>
              <li>
                {`That is ${moreOrFewer(lead.mean)} ${lead.mean ? "than" : "as"} visiting the nearest academies first, for the same days. ${spreadWords(lead, countries)}`}
              </li>
              <li>
                {`"${other.label}" would find ${moreOrFewer(swap.mean)}`}
                {reach === 0 ? " and visit as many governorates. " : `, and visit ${moreOrFewer(reach)} governorates. `}
                {spreadWords(swap, countries)}
              </li>
              <li>{`Adding ${step} more days would find ${Math.round(next.seen) - found} more.`}</li>
            </>
          )}
        </ul>
      </section>

      <div className="grid gap-x-12 gap-y-10 lg:grid-cols-2">
        <Card>
          <SectionTitle>Where they are found</SectionTitle>
          <FoundMapByGovernorate data={data} at={now} />
        </Card>
        <div className="flex flex-col gap-10">
          <Card>
            <SectionTitle>What each day buys</SectionTitle>
            <FoundCurve data={data} budgets={budgets} days={days} plan={plan} other={other.plan} />
            <p className="mt-3 text-sm text-slate-400">
              {`With ${days} days the best possible plan, one that already knew who turns professional, finds ${Math.round(perfect.seen)}.`}
            </p>
          </Card>
          <Card>
            <SectionTitle>Where most are missed</SectionTitle>
            <p className="-mt-2 mb-4 text-sm text-slate-400">Future pros missed, of all a governorate has.</p>
            <MissedList data={data} at={now} />
          </Card>
        </div>
      </div>

      <p className="max-w-3xl text-sm text-slate-500">
        Every number is the mean of {countries} simulated countries, each with {data.players.toLocaleString("en")} academy players in {data.academies} academies
        spread over the governorates by population. Scouts travel from Cairo, a visit sees every player at an academy, and a far academy costs more days.
        Talent is spread evenly in the simulation, so no governorate is really better than another. The plans are NorthStar&apos;s model choosing visits; nobody has
        measured how scouts travel in Egypt today.
      </p>
    </div>
  );
}

function Figure({ value, label, tone = "text-white" }: { value: number; label: string; tone?: string }) {
  return (
    <div className="flex flex-col-reverse justify-end border-t-2 border-slate-700 pt-3">
      <dt className="mt-1 text-sm text-slate-400">{label}</dt>
      <dd className={`display text-6xl tabular-nums ${tone}`}>{value}</dd>
    </div>
  );
}
