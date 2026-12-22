"use client";

/**
 * The organisation's case on a player, at the top of the player's file: how they were found, what
 * the scouts saw, what is still open about the record, and the decision
 * (apps/api/app/services/cases.py). Shown only when the API gives the caller's role cases.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { Banner, Button, Card, Chip, Field, inputClass } from "@/components/ui";
import { addCaseDecision, addCaseReport, getPlayerCase, getPlayerClips, saveToShortlist } from "@/lib/api";
import { VERDICT, count, foundLine, nextLine, reportsOf } from "@/lib/cases";
import { cx } from "@/lib/format";
import type { CaseCheck, CaseEntry, CaseStep, CaseVerdict, PlayerCase, PlayerClip, ScoutCase } from "@/lib/types";

const ORDER: CaseStep[] = ["watch", "check", "decide", "decided"];

const CHECK: Record<CaseCheck["state"], { label: string; tone: "good" | "warn" | "default" }> = {
  ok: { label: "Nothing found", tone: "good" },
  open: { label: "Open", tone: "warn" },
  unknown: { label: "Cannot tell yet", tone: "default" },
};

/** Today as the scout's own calendar has it, not UTC's. */
function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

export function CasePanel({ playerId, version, onOpened }: {
  playerId: string;
  /** Changes when the player is saved elsewhere on the page, which opens a case. */
  version: number;
  onOpened: () => void;
}) {
  const [data, setData] = useState<PlayerCase | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [writing, setWriting] = useState<"report" | "decision" | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    getPlayerCase(playerId)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [playerId, version]);

  if (error && !data) return <Banner tone="warn" title="Could not load the case">{error}</Banner>;
  if (!data || !data.canOpen) return null;

  /** Runs a write and shows its result, or the API's reason for refusing it. */
  async function run(write: () => Promise<PlayerCase>) {
    setBusy(true);
    setError(null);
    try {
      setData(await write());
      setWriting(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Not saved.");
    } finally {
      setBusy(false);
    }
  }

  const c = data.case;
  if (!c) {
    return (
      <Card as="section" className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">Nobody at <bdi>{data.organization}</bdi> is scouting this player</h2>
          <p className="text-sm text-slate-400">Start a case to share match reports and a decision with your colleagues.</p>
          {error ? <p role="alert" className="mt-1 text-sm text-amber-200">{error}</p> : null}
        </div>
        <Button
          variant="primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              await saveToShortlist(playerId);
              onOpened();
            } catch (e) {
              setError(e instanceof Error ? e.message : "Not saved.");
            } finally {
              setBusy(false);
            }
          }}
        >
          Start scouting
        </Button>
      </Card>
    );
  }

  const reports = reportsOf(c);
  const open = c.checks.filter((k) => k.state === "open").length;
  const at = ORDER.indexOf(c.step);
  const steps = [
    { label: "Find", done: true, now: false, line: c.openedBy ? `By ${c.openedBy}` : c.openedOn },
    { label: "Watch", done: at > 0, now: at === 0, line: `${reports.length} of ${c.reportsWanted} reports` },
    { label: "Check", done: at > 1, now: at === 1, line: open ? count(open, "open question") : "No open question" },
    { label: "Decide", done: at === 3, now: at === 2, line: at === 3 ? nextDecision(c) : "Waiting" },
  ];

  return (
    <Card as="section">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">The case</h2>
          <p className="text-sm text-slate-400">
            {nextLine(c)} Shared by the scouts of <bdi>{data.organization}</bdi>.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant={c.step === "watch" ? "primary" : "default"}
            aria-expanded={writing === "report"}
            onClick={() => setWriting(writing === "report" ? null : "report")}
          >
            Add match report
          </Button>
          <Button
            variant={c.step === "decide" ? "primary" : "default"}
            aria-expanded={writing === "decision"}
            onClick={() => setWriting(writing === "decision" ? null : "decision")}
          >
            {c.step === "decided" ? "Change decision" : "Decide"}
          </Button>
        </div>
      </div>

      <ol aria-label="Steps" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {steps.map((s) => (
          <li
            key={s.label}
            aria-current={s.now ? "step" : undefined}
            className={cx(
              "border-t-2 pt-2",
              s.now ? "border-amber-400" : s.done ? "border-emerald-500" : "border-slate-700",
            )}
          >
            <span className={cx("block text-sm font-semibold", s.now ? "text-amber-200" : s.done ? "text-slate-100" : "text-slate-400")}>
              {s.label}
              {s.done ? <span className="sr-only">, done</span> : null}
            </span>
            <span className="block text-xs text-slate-400"><bdi>{s.line}</bdi></span>
          </li>
        ))}
      </ol>

      {error ? <div role="alert" className="mt-4"><Banner tone="bad" title="Not saved">{error}</Banner></div> : null}
      {writing === "report" ? (
        <ReportForm playerId={playerId} busy={busy} onCancel={() => setWriting(null)} onSave={(r) => run(() => addCaseReport(playerId, r))} />
      ) : null}
      {writing === "decision" ? (
        <DecisionForm
          busy={busy}
          open={c.checks.filter((k) => k.state !== "ok")}
          missing={Math.max(0, c.reportsWanted - reports.length)}
          onCancel={() => setWriting(null)}
          onSave={(verdict, reason) => run(() => addCaseDecision(playerId, verdict, reason))}
        />
      ) : null}

      <div className="mt-5 grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div>
          <h3 className="mb-2 text-sm font-semibold text-slate-300">What happened</h3>
          <ol className="flex flex-col gap-4 border-s border-slate-700 ps-4">
            {[...c.entries].reverse().map((e) => <Entry key={e.id} entry={e} />)}
            <li>
              <p className="text-xs text-slate-500">
                {c.openedOn}, <bdi>{c.openedBy ?? "a former colleague"}</bdi> started the case
              </p>
              <p className="text-sm text-slate-300">{foundLine(c)}</p>
            </li>
          </ol>
        </div>
        <div>
          <h3 className="mb-2 text-sm font-semibold text-slate-300">Questions about the record</h3>
          <ul className="flex flex-col gap-3">
            {c.checks.map((k) => (
              <li key={k.key}>
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-200">
                  {k.label} <Chip tone={CHECK[k.state].tone}>{CHECK[k.state].label}</Chip>
                </p>
                <p className="text-xs text-slate-400">{k.detail}</p>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Card>
  );
}

function nextDecision(c: ScoutCase): string {
  const verdict = c.entries.filter((e) => e.kind === "decision").at(-1)?.verdict;
  return verdict ? VERDICT[verdict].action : "";
}

function Entry({ entry: e }: { entry: CaseEntry }) {
  const who = e.mine ? "you" : (e.author ?? "a former colleague");
  return (
    <li>
      <p className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span>
          {e.kind === "report"
            ? <>{e.watchedOn}{e.matchLabel ? <>, <bdi>{e.matchLabel}</bdi></> : null}, watched by <bdi>{who}</bdi></>
            : <>{e.writtenOn}, decided by <bdi>{who}</bdi></>}
        </span>
        {e.kind === "report" ? <Chip>{e.rating} out of 5</Chip> : null}
        {e.verdict ? <Chip tone={VERDICT[e.verdict].tone}>{VERDICT[e.verdict].action}</Chip> : null}
      </p>
      <p dir="auto" className="whitespace-pre-wrap break-words text-sm text-slate-200">{e.body}</p>
    </li>
  );
}

const RATINGS = [
  { value: 1, label: "1, well below the level" },
  { value: 2, label: "2, below the level" },
  { value: 3, label: "3, at the level" },
  { value: 4, label: "4, above the level" },
  { value: 5, label: "5, stood out" },
];

function ReportForm({ playerId, busy, onSave, onCancel }: {
  playerId: string;
  busy: boolean;
  onSave: (r: { watchedOn: string; matchLabel: string | null; rating: number; body: string }) => void;
  onCancel: () => void;
}) {
  const [watchedOn, setWatchedOn] = useState(today);
  const [matchLabel, setMatchLabel] = useState("");
  const [rating, setRating] = useState("");
  const [body, setBody] = useState("");
  const [clips, setClips] = useState<PlayerClip[]>([]);

  // The clips only save typing, so a report can still be written when they do not load.
  useEffect(() => {
    let alive = true;
    getPlayerClips(playerId).then((rows) => alive && setClips(rows)).catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [playerId]);

  return (
    <form
      className="mt-4 flex flex-col gap-3 rounded-lg border border-slate-700 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ watchedOn, matchLabel: matchLabel.trim() || null, rating: Number(rating), body });
      }}
    >
      {clips.length ? (
        <div>
          <p className="mb-1 text-sm text-slate-300">They were tracked on video in this match. See where they went and how they ran.</p>
          <ul className="flex flex-col gap-2">
            {clips.map((k) => (
              <li key={`${k.videoId}-${k.player.track}`} className="flex flex-wrap items-center gap-3 text-sm">
                <Link href={`/video?clip=${k.videoId}&track=${k.player.track}`} target="_blank" className="text-sky-300 hover:underline">
                  <bdi>{k.title}</bdi>, {k.playedOn}<span className="sr-only"> (opens in a new tab)</span>
                </Link>
                <Button
                  type="button"
                  onClick={() => {
                    setWatchedOn(k.playedOn);
                    setMatchLabel(k.title.slice(0, 200));
                  }}
                >
                  Use this match
                </Button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Day of the match">
          <input type="date" required max={today()} value={watchedOn} onChange={(e) => setWatchedOn(e.target.value)} className={inputClass} />
        </Field>
        <Field label="Match (optional)">
          <input value={matchLabel} maxLength={200} onChange={(e) => setMatchLabel(e.target.value)} placeholder="vs their opponent" className={inputClass} />
        </Field>
        <Field label="How they played">
          <select required value={rating} onChange={(e) => setRating(e.target.value)} className={inputClass}>
            <option value="" disabled>Choose</option>
            {RATINGS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
        </Field>
      </div>
      <Field label="What you saw">
        <textarea
          required dir="auto" maxLength={2000} value={body} onChange={(e) => setBody(e.target.value)}
          className={cx(inputClass, "min-h-[6rem]")}
          placeholder="What they did well, what they did not, and what to look for next time"
        />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy}>Save report</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

function DecisionForm({ busy, open, missing, onSave, onCancel }: {
  busy: boolean;
  open: CaseCheck[];
  missing: number;
  onSave: (verdict: CaseVerdict, reason: string) => void;
  onCancel: () => void;
}) {
  const [verdict, setVerdict] = useState<CaseVerdict | null>(null);
  const [reason, setReason] = useState("");
  return (
    <form
      className="mt-4 flex flex-col gap-3 rounded-lg border border-slate-700 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (verdict) onSave(verdict, reason);
      }}
    >
      {missing || open.length ? (
        <p className="text-sm text-amber-200">
          Before you decide:{" "}
          {[missing ? `${count(missing, "match report")} short of the usual number` : null,
            ...open.map((k) => `"${k.label}" is ${k.state === "open" ? "still open" : "not answered"}`)]
            .filter(Boolean).join("; ")}.
        </p>
      ) : null}
      <fieldset className="flex flex-wrap gap-2">
        <legend className="mb-1 text-sm text-slate-300">Your decision</legend>
        {(Object.keys(VERDICT) as CaseVerdict[]).map((v) => (
          <label
            key={v}
            className={cx(
              "flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border px-4 text-sm font-semibold",
              "focus-within:outline focus-within:outline-2 focus-within:outline-sky-400",
              verdict === v ? "border-sky-300 bg-sky-300/10 text-slate-100" : "border-slate-700 text-slate-300 hover:bg-slate-800",
            )}
          >
            <input type="radio" name="verdict" required checked={verdict === v} onChange={() => setVerdict(v)} />
            {VERDICT[v].action}
          </label>
        ))}
      </fieldset>
      <Field label="Reason">
        <textarea
          required dir="auto" maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)}
          className={cx(inputClass, "min-h-[5rem]")}
          placeholder="Why, in words the next scout can use"
        />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy || !verdict}>Save decision</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
