"use client";

/**
 * The scout's home (apps/api/app/services/scout_home.py): the four steps with how many cases wait
 * at each, their own shortlist, and who is new: the players who stepped up and the overlooked.
 *
 * Both lists come from something already evaluated: the breakout detector (ml/README.md, "Pro
 * tier") and "Overlooked talent". Each reason is the detector's own sentence. A saved player the
 * scout can no longer see is counted, never named.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { PlayerLine } from "@/components/player-line";
import { Banner, Button, Card, Chip, Skeleton } from "@/components/ui";
import { getCases, getScoutHome, saveToShortlist } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cx } from "@/lib/format";
import { ROLE_IDENTITY } from "@/lib/roles";
import { SCOUT_STEPS } from "@/lib/scout-steps";
import type { CaseListItem, ScoutHome } from "@/lib/types";

const scout = ROLE_IDENTITY.scout;

/** How much of the shortlist and the breakouts the home shows. All notes are on /shortlist. */
const PREVIEW = 3;

export default function ScoutHomePage() {
  const { user } = useAuth();
  const [data, setData] = useState<ScoutHome | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [allBreakouts, setAllBreakouts] = useState(false);
  const [cases, setCases] = useState<CaseListItem[] | null>(null);

  useEffect(() => {
    let alive = true;
    // The counts on the step cards. Without them the cards still open their steps.
    getCases()
      .then((d) => alive && setCases(d.cases))
      .catch(() => alive && setCases(null));
    getScoutHome()
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [version]);

  const firstName = data?.firstName ?? user?.fullName?.split(" ")[0] ?? null;
  const saved = new Set(data?.shortlist.map((s) => s.playerId) ?? []);
  const refresh = () => setVersion((v) => v + 1);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className={cx("text-3xl font-bold tracking-tight", scout.text)}>{scout.greeting(firstName)}</h1>
        <p className="mt-1 text-slate-400">{scout.tagline}</p>
      </div>

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {SCOUT_STEPS.map((q) => (
          <Link
            key={q.href}
            href={q.href}
            className={cx(
              "rounded-lg border bg-slate-900/60 px-4 py-3 transition hover:bg-slate-900",
              scout.border,
            )}
          >
            <span className="flex items-baseline justify-between gap-2 font-semibold text-slate-100">
              {q.label}
              {q.waiting && cases ? (
                <span className={cx("text-2xl font-bold leading-none tabular-nums", scout.text)}>
                  {cases.filter((c) => c.step === q.waiting).length}
                </span>
              ) : null}
            </span>
            <span className="block text-xs text-slate-500">{q.hint}</span>
          </Link>
        ))}
      </div>

      {error ? <Banner tone="warn" title="Could not load your home">{error}</Banner> : null}
      {!data && !error ? <Skeleton className="h-72" /> : null}

      {data ? (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,4fr)]">
            <Card className={cx("self-start border-l-4", scout.border)}>
              <h2 className="mb-1 text-lg font-semibold">Overlooked talent</h2>
              <p className="mb-3 text-xs text-slate-500">
                Academy players who stand out on match statistics for their age and position, and are on nobody&apos;s
                shortlist. Height plays no part. A claim to check, not a verdict.
              </p>
              {data.overlooked.length === 0 ? (
                <p className="text-sm text-slate-400">Nobody new among the players you can see.</p>
              ) : (
                <ul className="flex flex-col gap-3">
                  {data.overlooked.map((l) => (
                    <li key={l.playerId} className="flex flex-col gap-1">
                      <div className="flex items-start justify-between gap-2">
                        <PlayerLine player={l} />
                        <div className="flex shrink-0 items-center gap-1.5">
                          {l.status === "confirmed" ? <Chip tone="good">confirmed</Chip> : null}
                          <SaveButton playerId={l.playerId} saved={saved.has(l.playerId)} onChange={refresh} />
                        </div>
                      </div>
                      <p className="text-xs text-slate-400">{l.reason}</p>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          <div className="flex flex-col gap-5">
          <Card>
            <h2 className="mb-3 flex items-baseline justify-between gap-2">
              <span className="text-lg font-semibold">Your shortlist</span>
              <span className="text-sm text-slate-500">{data.shortlist.length} saved</span>
            </h2>
            {data.shortlist.length === 0 ? (
              <p className="text-sm text-slate-400">
                Nothing saved yet. Open any player and press <span className="font-semibold">Save to shortlist</span>,
                or save a breakout from the list here.
              </p>
            ) : (
              <ul className="flex flex-col divide-y divide-slate-800">
                {data.shortlist.slice(0, PREVIEW).map((item) => (
                  <li key={item.playerId} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
                    <PlayerLine player={item} />
                    {item.note ? <p className="text-sm text-slate-300">{item.note}</p> : null}
                  </li>
                ))}
              </ul>
            )}
            {data.shortlist.length > 0 ? (
              <Link href="/shortlist" className="mt-3 inline-block text-sm text-sky-300 hover:underline">
                {data.shortlist.length > PREVIEW ? `See all ${data.shortlist.length}, with your notes` : "Open your shortlist and notes"}
              </Link>
            ) : null}
            {data.withheld > 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                {data.withheld} saved {data.withheld === 1 ? "player is" : "players are"} no longer visible to you,
                for example because consent was withdrawn, so not shown here.
              </p>
            ) : null}
          </Card>
            <Card>
              <h2 className="mb-1 text-lg font-semibold">
                Stepped up{data.breakoutSeason ? ` in ${data.breakoutSeason}` : ""}
              </h2>
              <p className="mb-3 text-xs text-slate-500">
                Players aged 18 to 23 whose share of their team&apos;s chances clearly rose on the season before. A
                claim to check, not a verdict.
              </p>
              {data.breakouts.length === 0 ? (
                <p className="text-sm text-slate-400">No breakouts this season among the players you can see.</p>
              ) : (
                <ul className="flex flex-col gap-3">
                  {data.breakouts.slice(0, allBreakouts ? undefined : PREVIEW).map((b) => (
                    <li key={b.playerId} className={cx("rounded-md border-l-2 bg-slate-900/50 py-2 pl-3 pr-2", scout.border)}>
                      <div className="flex items-start justify-between gap-2">
                        <PlayerLine player={b} />
                        <SaveButton playerId={b.playerId} saved={saved.has(b.playerId)} onChange={refresh} />
                      </div>
                      <p className="mt-1 text-xs text-slate-400">{b.reason}.</p>
                    </li>
                  ))}
                </ul>
              )}
              {data.breakouts.length > PREVIEW && !allBreakouts ? (
                <Button size="sm" variant="ghost" className="mt-3" onClick={() => setAllBreakouts(true)}>
                  Show all {data.breakouts.length}
                </Button>
              ) : null}
            </Card>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function SaveButton({ playerId, saved, onChange }: { playerId: string; saved: boolean; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  if (saved) return <span className={cx("shrink-0 text-xs", scout.text)}>On your list</span>;
  return (
    <Button
      size="sm"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          await saveToShortlist(playerId);
          onChange();
        } finally {
          setBusy(false);
        }
      }}
    >
      Save
    </Button>
  );
}
