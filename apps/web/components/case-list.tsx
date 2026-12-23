"use client";

/**
 * A step's worklist: the organisation's cases waiting there, the longest untouched first. The API
 * decides the step (services/cases.py), so a player moves on by being watched, checked or decided.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { PlayerLine } from "@/components/player-line";
import { Banner, Card, Chip, Skeleton } from "@/components/ui";
import { getCases } from "@/lib/api";
import { VERDICT, foundLine, lastDecision, nextLine, reportsOf } from "@/lib/cases";
import type { CaseList, CaseListItem, CaseStep } from "@/lib/types";

export function CaseWorklist({ step, title, intro, empty }: {
  step: Exclude<CaseStep, "decided">;
  title: string;
  intro: string;
  empty: string;
}) {
  const [data, setData] = useState<CaseList | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getCases()
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, []);

  const waiting = data?.cases.filter((c) => c.step === step) ?? [];
  // The newest decision first, and only on the Decide step.
  const decided = step === "decide" ? (data?.cases.filter((c) => c.step === "decided") ?? []).reverse() : [];

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <p className="text-sm text-slate-400">
          {intro}
          {data?.organization ? <> Shared by the scouts of <bdi>{data.organization}</bdi>.</> : null}
        </p>
      </div>
      {error ? <Banner tone="warn" title="Could not load the cases">{error}</Banner> : null}
      {!data && !error ? <Skeleton className="h-72" /> : null}
      {data && !data.organization ? (
        <Banner tone="info" title="No organisation">
          Cases are shared by an organisation&apos;s scouts, and your account is not attached to one.
        </Banner>
      ) : null}
      {data?.organization ? (
        <Card>
          {waiting.length === 0 ? (
            <p className="text-sm text-slate-400">
              {empty}{" "}
              <Link href="/search" className="text-sky-300 hover:underline">Find a player</Link>
            </p>
          ) : (
            <ul className="flex flex-col divide-y divide-slate-800">
              {waiting.map((c) => <CaseRow key={c.playerId} item={c} />)}
            </ul>
          )}
          {data.withheld > 0 ? (
            <p className="mt-3 text-xs text-slate-500">
              {data.withheld} {data.withheld === 1 ? "case is" : "cases are"} hidden because the player is no longer
              visible to you, for example because consent was withdrawn.
            </p>
          ) : null}
        </Card>
      ) : null}
      {decided.length ? (
        <Card>
          <h2 className="mb-3 text-lg font-semibold">Decided</h2>
          <ul className="flex flex-col divide-y divide-slate-800">
            {decided.map((c) => <CaseRow key={c.playerId} item={c} />)}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}

function CaseRow({ item }: { item: CaseListItem }) {
  const latest = reportsOf(item).at(-1);
  const decision = lastDecision(item);
  const verdict = item.step === "decided" ? decision?.verdict : null;
  return (
    <li className="grid gap-x-6 gap-y-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <PlayerLine player={item} />
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-200">
          {verdict ? <Chip tone={VERDICT[verdict].tone}>{VERDICT[verdict].action}</Chip> : null}
          {nextLine(item)}
        </p>
        <p className="mt-1 line-clamp-2 text-sm text-slate-400">
          {verdict && decision
            ? decision.body
            : latest
              ? `${latest.author ?? "A former colleague"}, ${latest.rating} out of 5: ${latest.body}`
              : foundLine(item)}
        </p>
      </div>
    </li>
  );
}
