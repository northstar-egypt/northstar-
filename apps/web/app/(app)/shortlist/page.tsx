"use client";

/**
 * The players this scout saved, each with their own private note. What the organisation shares
 * about a player is the case (components/case-panel.tsx), not this. A saved player they can no
 * longer see is counted, never named.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { PlayerLine } from "@/components/player-line";
import { Banner, Button, Card, Skeleton, inputClass } from "@/components/ui";
import { getScoutHome, removeFromShortlist, saveToShortlist } from "@/lib/api";
import { cx } from "@/lib/format";
import type { ScoutHome } from "@/lib/types";

export default function ShortlistPage() {
  const [data, setData] = useState<ScoutHome | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let alive = true;
    getScoutHome()
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [version]);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Your shortlist</h1>
        <p className="text-sm text-slate-400">The players you saved, with your private notes. Your colleagues see the player&apos;s case, not these notes.</p>
      </div>
      {error ? <Banner tone="warn" title="Could not load your shortlist">{error}</Banner> : null}
      {!data && !error ? <Skeleton className="h-72" /> : null}
      {data ? (
        <Card>
          {data.shortlist.length === 0 ? (
            <p className="text-sm text-slate-400">
              Nothing saved yet. <Link href="/search" className="text-sky-300 hover:underline">Find a player</Link>, open
              their file and press <span className="font-semibold">Save to shortlist</span>.
            </p>
          ) : (
            <ul className="flex flex-col divide-y divide-slate-800">
              {data.shortlist.map((item) => (
                <ShortlistRow key={item.playerId} item={item} onChange={() => setVersion((v) => v + 1)} />
              ))}
            </ul>
          )}
          {data.withheld > 0 ? (
            <p className="mt-3 text-xs text-slate-500">
              {data.withheld} saved {data.withheld === 1 ? "player is" : "players are"} no longer visible to you,
              for example because consent was withdrawn, so not shown here.
            </p>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}

function ShortlistRow({ item, onChange }: { item: ScoutHome["shortlist"][number]; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState(item.note);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
      onChange();
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
      <div className="flex items-start justify-between gap-2">
        <PlayerLine player={item} />
        <span className="shrink-0 text-xs text-slate-500">saved {item.savedAt}</span>
      </div>
      {editing ? (
        <div className="flex flex-col gap-2">
          <textarea
            className={cx(inputClass, "min-h-[4rem]")}
            value={note}
            maxLength={1000}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Why this player, and what to watch for"
            aria-label={`Note on ${item.fullName}`}
          />
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="primary"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await saveToShortlist(item.playerId, note);
                  setEditing(false);
                })
              }
            >
              Save note
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setNote(item.note);
                setEditing(false);
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex items-start justify-between gap-2">
          <p className={cx("text-sm", item.note ? "text-slate-300" : "italic text-slate-500")}>
            {item.note || "No note yet."}
          </p>
          <div className="flex shrink-0 gap-1">
            <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
              {item.note ? "Edit note" : "Add note"}
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => run(() => removeFromShortlist(item.playerId))}>
              Remove
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}
