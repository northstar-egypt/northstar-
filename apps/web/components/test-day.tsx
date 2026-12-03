"use client";

/**
 * The academy test day (apps/api/app/services/writes.TEST_DAY): field tests a coach runs twice a
 * season with a stopwatch, cones and a phone. Skill tests (dribbling, passing) are shown apart
 * from physical ones (speed, agility, jump, endurance) because physical results rise with
 * maturity and skill results do not: a small, late-maturing player is judged on his football.
 */

import { useEffect, useState } from "react";
import { PercentileBar } from "@/components/charts";
import { Banner, Button, Card, Label, SectionTitle, inputClass } from "@/components/ui";
import { getTestDay, logMeasurement, writeRefusal, type MeasurementWarning } from "@/lib/api";
import { num, ordinal, shortDate } from "@/lib/format";
import type { TestDefinition, TestResult } from "@/lib/types";

function digits(unit: string): number {
  return unit === "s" ? 2 : unit === "cm" ? 1 : 0;
}

function Change({ r }: { r: TestResult }) {
  if (r.previous === null || r.previousAt === null) return null;
  const diff = r.value - r.previous;
  const better = r.higherIsBetter ? diff > 0 : diff < 0;
  return (
    <span className={better ? "text-emerald-400" : diff === 0 ? "text-slate-500" : "text-amber-400"}>
      {diff > 0 ? "+" : ""}
      {num(diff, digits(r.unit))} {r.unit} since {shortDate(r.previousAt)}
    </span>
  );
}

/** The share of the age group this result beats, so a bigger number is always better (a fast time too). */
function beats(r: TestResult): number | null {
  if (r.percentile === null) return null;
  return Math.round(r.higherIsBetter ? r.percentile : 100 - r.percentile);
}

function Group({ title, results }: { title: string; results: TestResult[] }) {
  if (!results.length) return null;
  return (
    <div className="flex flex-col gap-4">
      <h3 className="text-sm font-semibold text-slate-300">{title}</h3>
      {results.map((r) => (
        <div key={r.metric} className="flex flex-col gap-1.5">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-sm" title={r.how}>
              {r.label}
            </span>
            <span className="tabular-nums text-sm text-slate-400">
              {num(r.value, digits(r.unit))} {r.unit}
              {beats(r) !== null ? (
                <span className="ml-2 font-semibold text-slate-200">{ordinal(beats(r)!)}</span>
              ) : null}
            </span>
          </div>
          {beats(r) !== null ? <PercentileBar percentile={beats(r)!} higherIsBetter /> : null}
          <span className="text-[0.7rem] text-slate-500">
            {beats(r) !== null
              ? `Better than ${beats(r)}% of ${r.population}. `
              : "No age-group comparison yet. "}
            Tested {shortDate(r.measuredAt)}. <Change r={r} />
          </span>
        </div>
      ))}
    </div>
  );
}

export function TestDayCard({ results }: { results: TestResult[] }) {
  if (!results.length) return null;
  return (
    <Card>
      <SectionTitle>Test day</SectionTitle>
      <p className="mb-4 text-xs text-slate-500">
        The latest result of each test, against players of the same age and gender. Physical results rise with
        maturity, so a late-maturing player trails on them for now and catches up; skill results do not depend on
        it. Judge a small or late-maturing player on the skill tests first.
      </p>
      <div className="grid gap-6 sm:grid-cols-2">
        <Group title="Football skill" results={results.filter((r) => r.group === "skill")} />
        <Group title="Physical" results={results.filter((r) => r.group === "physical")} />
      </div>
    </Card>
  );
}

/**
 * One test day's results for one player. Each result is a measurement, checked by the server
 * like height: an unusual value comes back as a question, an impossible one is refused.
 */
export function LogTestDayCard({
  playerId,
  onCancel,
  onSaved,
}: {
  playerId: string;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const today = new Date().toISOString().slice(0, 10);
  const [tests, setTests] = useState<TestDefinition[] | null>(null);
  const [measuredAt, setMeasuredAt] = useState(today);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [warnings, setWarnings] = useState<MeasurementWarning[] | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  useEffect(() => {
    let alive = true;
    getTestDay()
      .then((t) => {
        if (alive) setTests(t);
      })
      .catch(() => {
        if (alive) setProblems(["The test list could not be loaded. Try again."]);
      });
    return () => {
      alive = false;
    };
  }, []);

  const metrics = (tests ?? [])
    .filter((t) => values[t.metric]?.trim())
    .map((t) => ({ metric: t.metric, value: Number(values[t.metric]), unit: t.unit, confidence: "measured" as const }));

  async function save(acknowledgeWarnings: boolean) {
    setBusy(true);
    setProblems([]);
    try {
      await logMeasurement(playerId, { measuredAt, metrics, acknowledgeWarnings });
      onSaved();
    } catch (error) {
      const refusal = writeRefusal(error);
      if (refusal?.kind === "confirm") setWarnings(refusal.warnings);
      else if (refusal?.kind === "fix") setProblems(refusal.problems.length ? refusal.problems : [refusal.message]);
      else setProblems(["Not saved: the server could not be reached. Try again."]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex flex-col gap-4">
      <SectionTitle>Log a test day</SectionTitle>
      <p className="text-xs text-slate-500">Fill in the tests the player did; leave the rest empty.</p>
      <label className="flex max-w-xs flex-col gap-1">
        <Label>Tested on</Label>
        <input
          type="date"
          value={measuredAt}
          max={today}
          onChange={(e) => setMeasuredAt(e.target.value)}
          className={inputClass}
        />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        {(tests ?? []).map((t) => (
          <label key={t.metric} className="flex flex-col gap-1">
            <Label>
              {t.label} ({t.unit})
            </Label>
            <input
              inputMode="decimal"
              value={values[t.metric] ?? ""}
              onChange={(e) => {
                setValues((v) => ({ ...v, [t.metric]: e.target.value }));
                setWarnings(null);
              }}
              className={inputClass}
              aria-label={`${t.label} in ${t.unit}`}
            />
            <span className="text-[0.7rem] text-slate-500">{t.how}</span>
          </label>
        ))}
      </div>
      {warnings ? (
        <Banner tone="warn" title="Check this">
          <ul className="mb-2 list-disc pl-4">
            {warnings.map((w) => (
              <li key={`${w.metric}-${w.message}`}>{w.message}</li>
            ))}
          </ul>
          <p className="mb-2">Nothing has been saved yet. If the result is right, save it anyway.</p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={() => setWarnings(null)}>
              Correct it
            </Button>
            <Button size="sm" disabled={busy} onClick={() => save(true)}>
              Save anyway
            </Button>
          </div>
        </Banner>
      ) : null}
      {problems.length ? (
        <ul className="text-sm text-rose-300">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      <div className="flex gap-2">
        <Button disabled={busy || metrics.length === 0 || warnings !== null} onClick={() => save(false)}>
          {busy ? "Saving" : "Save test day"}
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </Card>
  );
}
