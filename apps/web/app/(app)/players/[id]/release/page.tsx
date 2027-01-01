"use client";

/**
 * The release check: a second opinion before an academy lets a player go
 * (apps/api/app/services/release.py). What the academy may be losing, how sure that is, what to
 * check first, then the coach's own decision with its reason. The API decides who may open it.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Banner, Button, Card, Chip, ErrorState, Field, Skeleton, inputClass } from "@/components/ui";
import { addReleaseDecision, getReleaseCheck } from "@/lib/api";
import { cx } from "@/lib/format";
import type { CaseCheck, ReleaseAnswer, ReleaseCheck, ReleaseOpinion } from "@/lib/types";

const ANSWER: Record<ReleaseAnswer, { action: string; done: string; tone: "good" | "warn" | "bad" }> = {
  keep: { action: "Keep the player", done: "Keep", tone: "good" },
  wait: { action: "Wait and look again", done: "Wait", tone: "warn" },
  release: { action: "Let the player go", done: "Let go", tone: "bad" },
};
const ANSWERS: ReleaseAnswer[] = ["keep", "wait", "release"];

const CHECK: Record<CaseCheck["state"], { label: string; tone: "good" | "warn" | "default" }> = {
  open: { label: "Check this first", tone: "warn" },
  unknown: { label: "Cannot tell yet", tone: "default" },
  ok: { label: "Nothing found", tone: "good" },
};

/** Only the two fifths it warns about. */
const FIFTH = ["top fifth", "second fifth"];

const per100 = (share: number) => Math.round(share * 100);

export default function ReleaseCheckPage() {
  const playerId = String(useParams().id ?? "");
  const [data, setData] = useState<ReleaseCheck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    setError(null);
    getReleaseCheck(playerId)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : "Not available."));
    return () => {
      alive = false;
    };
  }, [playerId, attempt]);

  if (error) {
    return <ErrorState title="Could not open the release check" onRetry={() => setAttempt((n) => n + 1)}>{error}</ErrorState>;
  }
  if (!data) return <Skeleton className="h-96" />;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/players/${playerId}`} className="text-sm text-brand-300 hover:underline">Back to the player&apos;s file</Link>
        <h1 className="mt-2">Before you let <bdi>{data.fullName}</bdi> go</h1>
        <p className="text-sm text-slate-400">A second opinion. You decide, and only the coaches of your academy see this page.</p>
      </div>

      <Opinion opinion={data.opinion} />

      <Card as="section">
        <h2 className="mb-3">Check first</h2>
        <ul className="flex flex-col gap-4">
          {data.checks.map((c) => (
            <li key={c.key}>
              <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-200">
                {c.label} <Chip tone={CHECK[c.state].tone}>{CHECK[c.state].label}</Chip>
              </p>
              <p className="text-sm text-slate-400">{c.detail}</p>
            </li>
          ))}
        </ul>
      </Card>

      <Decision playerId={playerId} data={data} onSaved={setData} />
    </div>
  );
}

function Opinion({ opinion: o }: { opinion: ReleaseOpinion }) {
  if (!o.available) return <Banner tone="info" title="No second opinion for this player">{o.reason}</Banner>;
  // No warning: what the player does best, and no place, which would read as a reason to let him go.
  if (o.rank == null || o.group == null || o.share == null) {
    return (
      <Card as="section">
        <h2>{o.headline}</h2>
        <p className="mt-3 text-sm text-slate-200">{o.strengths}</p>
        <p className="mt-1 text-sm text-slate-400">From {o.matches} matches, {o.minutes} minutes.</p>
      </Card>
    );
  }
  const range = o.rankLow === o.rankHigh ? null : `between ${o.rankLow} and ${o.rankHigh}`;
  return (
    <Card as="section">
      <h2>{o.headline}</h2>
      <div className="mt-4 grid gap-6 md:grid-cols-2">
        <div>
          <h3>What you may be losing</h3>
          <p className="display mt-2 text-4xl tabular-nums">{o.rank}<span className="text-xl text-slate-400"> of {o.pool}</span></p>
          <p className="text-sm text-slate-400">
            Place among academy outfield players, from match statistics for age and position. Height is not counted.
          </p>
          <p className="mt-3 text-sm text-slate-200">{o.strengths}</p>
          <ul className="mt-2 list-disc ps-5 text-sm text-slate-400">
            {o.points.map((p) => <li key={p}>{p}</li>)}
          </ul>
        </div>
        <div>
          <h3>How sure is this?</h3>
          <p className="mt-2 text-sm text-slate-200">
            {range
              ? `From ${o.matches} matches. With a different set of matches the place would usually be ${range}.`
              : `From ${o.matches} matches. A different set of matches would usually give the same place.`}
          </p>
          <p className="mt-3 text-sm text-slate-200">
            In our tests, about {per100(o.share)} in 100 players ranked in the {FIFTH[o.group]} became professionals
            (between {per100(o.shareLow ?? o.share)} and {per100(o.shareHigh ?? o.share)}).
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Those tests use simulated players, not real careers, so real life will be less clear. This is not this
            player&apos;s chance.
          </p>
        </div>
      </div>
    </Card>
  );
}

function Decision({ playerId, data, onSaved }: {
  playerId: string;
  data: ReleaseCheck;
  onSaved: (d: ReleaseCheck) => void;
}) {
  const [answer, setAnswer] = useState<ReleaseAnswer | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = data.checks.filter((c) => c.state === "open").length;

  async function save() {
    if (!answer) return;
    setBusy(true);
    setError(null);
    try {
      onSaved(await addReleaseDecision(playerId, answer, reason));
      setAnswer(null);
      setReason("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Not saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card as="section">
      <h2>Your decision</h2>
      <p className="text-sm text-slate-400">
        Saved with your name, the reason and what this page says today. It cannot be edited later, only followed by a new
        one. The player stays on your list.
      </p>
      <form
        className="mt-4 flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div role="group" aria-label="Decision" className="flex flex-wrap gap-2">
          {ANSWERS.map((a) => (
            <Button key={a} type="button" aria-pressed={answer === a} variant={answer === a ? "primary" : "default"} onClick={() => setAnswer(a)}>
              {ANSWER[a].action}
            </Button>
          ))}
        </div>
        {answer === "release" && open ? (
          <p className="text-sm text-amber-200">
            {open === 1 ? "One question above is still open." : `${open} questions above are still open.`}
          </p>
        ) : null}
        <Field label="Reason">
          <textarea
            required dir="auto" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)}
            className={cx(inputClass, "min-h-[5rem]")} placeholder="What the next coach should know"
          />
        </Field>
        {error ? <p role="alert" className="text-sm text-amber-200">{error}</p> : null}
        <div><Button type="submit" variant="primary" disabled={busy || !answer || !reason.trim()}>Save decision</Button></div>
      </form>

      {data.decisions.length ? (
        <div className="mt-6">
          <h3 className="mb-2">Decided before</h3>
          <ol className="flex flex-col gap-4 border-s border-slate-700 ps-4">
            {data.decisions.map((d, i) => (
              <li key={`${d.decidedOn}-${data.decisions.length - i}`}>
                <p className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                  <span>
                    {d.decidedOn}, <bdi>{d.decidedBy ?? "a former colleague"}</bdi>
                    {d.rank != null ? `, ranked ${d.rank} of ${d.pool} that day` : null}
                  </span>
                  <Chip tone={ANSWER[d.decision].tone}>{ANSWER[d.decision].done}</Chip>
                </p>
                <p dir="auto" className="whitespace-pre-wrap break-words text-sm text-slate-200">{d.reason}</p>
              </li>
            ))}
          </ol>
        </div>
      ) : null}
    </Card>
  );
}
