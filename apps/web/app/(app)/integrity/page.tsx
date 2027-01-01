"use client";

/**
 * Integrity board. See docs/wireframes/08-integrity-board.html.
 *
 * A work queue, not a dashboard. Every fraud, duplicate, and anomaly flag arrives here and a
 * human decides.
 *
 * This screen has a second job that is easy to miss: each decision plus its reason is a
 * labelled example, and labelled examples are what the detectors' precision and recall are
 * computed from. That is why the reason field is required, and why there are three outcomes
 * rather than two. Without "needs more information", cases that cannot be decided today get
 * dismissed to clear the queue, which quietly poisons the data the ML track is graded on.
 *
 * Confirming a duplicate merges the two records: the history moves to the record kept, and the
 * other leads to it (apps/api/app/services/merge.py). It can be undone from the kept record's
 * profile.
 *
 * Duplicate cases come from the duplicate rule and from the identity engine (ml/identity),
 * which can propose hundreds at once. So the counts come from the API rather than from the
 * cases loaded, the chips filter the queue by type, and the API puts fraud first.
 */

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  Button,
  Card,
  Chip,
  Empty,
  ErrorState,
  Label,
  SectionTitle,
  Skeleton,
  Table,
  Td,
  Th,
  inputClass,
} from "@/components/ui";
import { decideFlag, getFlagCounts, getFlags, type FlagCounts } from "@/lib/api";
import { cx } from "@/lib/format";
import type { IntegrityFlag } from "@/lib/types";

type Decision = "confirmed" | "dismissed" | "needs_info";

const TONE: Record<IntegrityFlag["type"], "bad" | "warn" | "brand"> = {
  fraud: "bad",
  duplicate: "brand",
  anomaly: "warn",
};

/** What the rule that raised a flag actually checked, so a reviewer starts from the right question. */
function flagTitle(flag: IntegrityFlag): string {
  switch (flag.detector) {
    case "fraud.age_misrepresentation":
      return "Possible age misrepresentation";
    case "fraud.impossible_metrics":
      return "Self-submitted rows that do not add up";
    case "fraud.result_contradiction":
      return "A result the opponent's own record contradicts";
  }
  if (flag.detector === "identity") return "Possibly the same person";
  if (flag.type === "duplicate") return "Possible duplicate record";
  if (flag.type === "fraud") return "Possible fraud";
  return "Measurement anomaly";
}

function measurements(n: number): string {
  return `${n} ${n === 1 ? "measurement" : "measurements"}`;
}

/** "A" or "B", whichever record has more measurements, or null on a tie. */
function richer(fields: { field: string; a: string; b: string }[]): "A" | "B" | null {
  const row = fields.find((f) => f.field === "Measurements");
  if (!row || Number(row.a) === Number(row.b)) return null;
  return Number(row.a) > Number(row.b) ? "A" : "B";
}

/** Which record has more history, read from the field-by-field rows, for the note under them. */
function moreHistory(fields: { field: string; a: string; b: string }[]): string {
  const row = fields.find((f) => f.field === "Measurements");
  if (!row) return "";
  const a = Number(row.a);
  const b = Number(row.b);
  if (a === b) {
    return `Both records hold ${measurements(a)}, so neither is the obvious one to keep.`;
  }
  const [more, many, few] = a > b ? ["A", a, b] : ["B", b, a];
  return `Record ${more} has more history (${measurements(many)} against ${few}), so it is kept unless you choose otherwise.`;
}

export default function IntegrityPage() {
  const [flags, setFlags] = useState<IntegrityFlag[] | null>(null);
  const [filter, setFilter] = useState<IntegrityFlag["type"] | null>(null);
  const [totals, setTotals] = useState<FlagCounts | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState<Decision | null>(null);
  // Why the last decision was not saved, and the case it was about.
  const [refused, setRefused] = useState<{ id: string; why: string } | null>(null);
  // For a duplicate: which record survives the merge. Null until the reviewer picks, which
  // means the record with more history.
  const [keep, setKeep] = useState<"A" | "B" | null>(null);
  const [resolved, setResolved] = useState<Record<string, Decision>>({});
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadVersion, setLoadVersion] = useState(0);

  useEffect(() => {
    let alive = true;
    getFlagCounts().then((c) => {
      if (alive) setTotals(c);
    }).catch(error => {
      if (alive) setLoadError(error instanceof Error ? error.message : "The case counts are unavailable.");
    });
    return () => {
      alive = false;
    };
  }, [loadVersion]);

  useEffect(() => {
    let alive = true;
    setFlags(null);
    getFlags("open", filter ?? undefined).then((f) => {
      if (!alive) return;
      setFlags(f);
      setSelectedId(f[0]?.id ?? null);
    }).catch(error => {
      if (alive) setLoadError(error instanceof Error ? error.message : "The integrity queue is unavailable.");
    });
    return () => {
      alive = false;
    };
  }, [filter, loadVersion]);

  const open = useMemo(
    () => (flags ?? []).filter((f) => !resolved[f.id]),
    [flags, resolved],
  );
  const selected = useMemo(
    () => (flags ?? []).find((f) => f.id === selectedId) ?? null,
    [flags, selectedId],
  );

  // Open cases of each type: the API's counts, less the ones decided on this page.
  const counts = useMemo(() => {
    const c = { fraud: 0, duplicate: 0, anomaly: 0, ...(totals ?? {}) };
    (flags ?? []).forEach((f) => {
      if (resolved[f.id]) c[f.type] = Math.max(0, c[f.type] - 1);
    });
    return c;
  }, [totals, flags, resolved]);
  const total = totals ? counts.fraud + counts.duplicate + counts.anomaly : open.length;
  const shown = filter ? counts[filter] : total;

  async function decide(decision: Decision) {
    if (!selected || reason.trim().length < 3) return;
    setPending(decision);
    setRefused(null);
    const records = selected.records;
    // Exactly what the radio shows: the reviewer's pick, else more history, else A.
    const side = keep ?? (records ? (richer(records.fields) ?? "A") : null);
    const keepId = records && side ? (side === "A" ? records.playerId : records.otherPlayerId) : undefined;
    try {
      await decideFlag(selected.id, decision, reason.trim(), keepId);
    } catch (error) {
      setRefused({
        id: selected.id,
        why: error instanceof Error ? error.message : "The decision was not saved. Please try again.",
      });
      setPending(null);
      return;
    }
    setKeep(null);
    setResolved((r) => ({ ...r, [selected.id]: decision }));
    setReason("");
    setPending(null);
    const next = open.find((f) => f.id !== selected.id);
    setSelectedId(next?.id ?? null);
  }

  if (loadError) return <ErrorState title="Could not load the integrity board" onRetry={() => { setLoadError(null); setLoadVersion(v => v + 1); }}>{loadError}</ErrorState>;

  if (!flags) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-16" />
        <Skeleton className="h-96" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>
            {total} open {total === 1 ? "flag" : "flags"}
          </h1>
          <p className="text-sm text-slate-500">
            {open.length > 0
              ? `oldest shown has been waiting ${Math.max(...open.map((f) => f.ageDays))} days`
              : "queue is clear"}
            {open.length < shown ? ` · showing the first ${open.length} of ${shown}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show one type">
          {(["fraud", "duplicate", "anomaly"] as const).map((t) => (
            <Chip
              key={t}
              tone={TONE[t]}
              active={filter === t}
              onClick={() => setFilter(filter === t ? null : t)}
              title={filter === t ? "Show every type" : `Show only ${t} cases`}
            >
              {t} {counts[t]}
            </Chip>
          ))}
        </div>
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[20rem_1fr]">
        {/* queue */}
        <div className="flex max-h-[26rem] flex-col overflow-y-auto border-t-2 border-white lg:sticky lg:top-16 lg:max-h-[calc(100vh-6rem)]">
          {open.length === 0 ? (
            <Empty>Queue is clear.</Empty>
          ) : (
            open.map((f) => (
              <button
                key={f.id}
                type="button"
                data-flag-id={f.id}
                onClick={() => {
                  setSelectedId(f.id);
                  setReason("");
                  setKeep(null);
                }}
                className={cx(
                  "border-b border-slate-800 px-3 py-3 text-start transition-colors",
                  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400",
                  f.id === selectedId
                    ? "bg-brand-600 text-white [&_p]:text-white [&_.tabular-nums]:text-white"
                    : "hover:bg-slate-900",
                )}
              >
                <div className="mb-1 flex items-center justify-between gap-2">
                  <Chip tone={TONE[f.type]}>{f.type}</Chip>
                  <span className="text-xs tabular-nums text-slate-500">{f.ageDays}d</span>
                </div>
                <p className="text-lg font-semibold text-slate-100"><bdi>{f.playerName}</bdi></p>
                <p className="text-xs text-slate-500"><bdi>{f.organizationName ?? "self submitted"}</bdi></p>
              </button>
            ))
          )}
        </div>

        {/* detail */}
        {!selected || resolved[selected.id] ? (
          <Empty>Select a flag from the queue.</Empty>
        ) : (
          <div className="flex flex-col gap-10">
            <Card>
              <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2>
                    {flagTitle(selected)}
                  </h2>
                  <p className="text-xs text-slate-500">
                    <bdi>{selected.playerName}</bdi> &middot; raised {selected.ageDays} days ago
                  </p>
                </div>
                {selected.confidence != null ? (
                  <Chip
                    tone={TONE[selected.type]}
                    title="How sure the model is, from 0 to 1."
                  >
                    confidence {selected.confidence.toFixed(2)}
                  </Chip>
                ) : (
                  <Chip title="Raised by a rule. The reason is below.">
                    rule, no score
                  </Chip>
                )}
              </div>

              {/* Evidence before verdict. A reviewer must be able to disagree with the model,
                  which means seeing what it matched on rather than a score alone. */}
              <div className="bg-slate-900 p-3">
                <Label>Why this was raised</Label>
                <p className="mt-1 text-sm text-slate-300">{selected.reason}</p>
                <ul className="mt-2 flex list-disc flex-col gap-0.5 pl-4 text-xs text-slate-400">
                  {selected.evidence.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              </div>

              {selected.records ? (
                <div className="mt-3">
                  <SectionTitle>Field by field</SectionTitle>
                  <Table>
                    <thead>
                      <tr>
                        <Th>Field</Th>
                        {/* Each record opens in a new tab, so the reviewer keeps their place. */}
                        <Th>
                          <Link href={`/players/${selected.records.playerId}`} target="_blank" className="hover:text-brand-300">
                            Record A
                          </Link>
                        </Th>
                        <Th>
                          <Link href={`/players/${selected.records.otherPlayerId}`} target="_blank" className="hover:text-brand-300">
                            Record B
                          </Link>
                        </Th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.records.fields.map((f) => (
                        <tr key={f.field} className={f.differs ? "bg-amber-950/20" : undefined}>
                          <Td className="text-slate-500">{f.field}</Td>
                          <Td className={f.differs ? "text-amber-200" : undefined}>{f.a}</Td>
                          <Td className={f.differs ? "text-amber-200" : undefined}>{f.b}</Td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                  <p className="mt-2 text-xs text-slate-500">
                    {moreHistory(selected.records.fields)} Confirming merges them: the history
                    moves to the record kept, and the other leads to it. It can be undone from
                    the kept record&rsquo;s profile.
                  </p>
                  <div className="mt-2 flex flex-wrap gap-4 text-sm" role="radiogroup" aria-label="Record to keep">
                    {(["A", "B"] as const).map((side) => (
                      <label key={side} className="flex cursor-pointer items-center gap-1.5">
                        <input
                          type="radio"
                          name="keep"
                          className="accent-brand-500"
                          checked={(keep ?? richer(selected.records!.fields) ?? "A") === side}
                          onChange={() => setKeep(side)}
                        />
                        Keep record {side}
                      </label>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card>
              <SectionTitle>Decision</SectionTitle>
              <div className="flex flex-col gap-3">
                <div className="flex flex-col gap-1">
                  <Label>Reason, recorded with the decision</Label>
                  <input
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Rang the academy, confirmed they are two different boys."
                    className={inputClass}
                  />
                  <span className="text-xs text-slate-500">
                    Required. Your reason helps the next reviewer and improves the checks.
                  </span>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="ghost"
                    disabled={reason.trim().length < 3 || pending !== null}
                    onClick={() => decide("dismissed")}
                  >
                    {pending === "dismissed" ? "Saving" : "Not a real flag"}
                  </Button>
                  <Button
                    disabled={reason.trim().length < 3 || pending !== null}
                    onClick={() => decide("needs_info")}
                  >
                    {pending === "needs_info" ? "Saving" : "Needs more information"}
                  </Button>
                  <Button
                    variant="primary"
                    disabled={reason.trim().length < 3 || pending !== null}
                    onClick={() => decide("confirmed")}
                  >
                    {pending === "confirmed"
                      ? "Saving"
                      : selected.type === "duplicate" && selected.records
                        ? "Confirm and merge"
                        : "Confirm"}
                  </Button>
                </div>
                {refused?.id === selected.id ? (
                  <p role="alert" className="text-sm text-rose-300">
                    {refused.why}
                  </p>
                ) : null}
              </div>
            </Card>

            <Card>
              <SectionTitle>History</SectionTitle>
              <Table>
                <thead>
                  <tr>
                    <Th>When</Th>
                    <Th>Who</Th>
                    <Th>What</Th>
                  </tr>
                </thead>
                <tbody>
                  {selected.history.map((h, i) => (
                    <tr key={i}>
                      <Td className="whitespace-nowrap text-slate-500">{h.at}</Td>
                      <Td>{h.who}</Td>
                      <Td>{h.what}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <p className="mt-2 text-xs text-slate-500">
                Everyone on the review team sees the same history.
              </p>
            </Card>
          </div>
        )}
      </div>
    </div>
  );
}
