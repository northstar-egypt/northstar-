"use client";

/** The match video a player is on, in their file: where they went, their numbers, how far to trust them. */

import Link from "next/link";
import { useEffect, useState } from "react";
import { Banner, Card, SectionTitle } from "@/components/ui";
import { TEAM_COLOURS, VideoPitch } from "@/components/video-pitch";
import { getPlayerClips } from "@/lib/api";
import type { PlayerClip } from "@/lib/types";

export function PlayerClipsCard({ playerId }: { playerId: string }) {
  const [clips, setClips] = useState<PlayerClip[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getPlayerClips(playerId)
      .then((rows) => alive && setClips(rows))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [playerId]);

  if (error) return <Banner tone="warn" title="Could not load the match video">{error}</Banner>;
  if (!clips.length) return null;
  return (
    <Card>
      <SectionTitle>On match video</SectionTitle>
      <ul className="flex flex-col gap-6">
        {clips.map((c) => <ClipRow key={`${c.videoId}-${c.player.track}`} clip={c} />)}
      </ul>
      <p className="mt-3 text-xs text-slate-500">
        A coach said which player this is. Shading is time spent in each 5 m square.
      </p>
    </Card>
  );
}

function ClipRow({ clip: c }: { clip: PlayerClip }) {
  const a = c.accuracy;
  return (
    <li className="grid gap-4 md:grid-cols-2">
      <VideoPitch
        clip={{ ...c, players: [c.player] }}
        grid={c.player.heatmap}
        tint={TEAM_COLOURS[c.player.team % 2]}
        selected={c.player.track}
        label={`Where the player went in ${c.title}`}
      />
      <div>
        <h3 className="font-semibold">
          {c.canOpen ? (
            <Link href={`/video?clip=${c.videoId}&track=${c.player.track}`} className="text-sky-300 hover:underline">
              <bdi>{c.title}</bdi>
            </Link>
          ) : (
            <bdi>{c.title}</bdi>
          )}
        </h3>
        <p className="mb-3 text-xs text-slate-400">{c.playedOn}</p>
        <dl className="grid grid-cols-2 gap-3">
          {c.fields.map((f) => (
            <div key={f.key}>
              <dt className="text-xs text-slate-400">{f.title}</dt>
              <dd className="text-lg font-semibold tabular-nums">
                {Number.isInteger(c.player.metrics[f.key]) ? c.player.metrics[f.key] : c.player.metrics[f.key]?.toFixed(1)}{" "}
                <span className="text-xs text-slate-500">{f.unit}</span>
              </dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-slate-400">
          {a
            ? `On this clip distance is typically off by ${(a.distanceErrorMedian * 100).toFixed(1)}% and top speed by ${a.topSpeedErrorMedianMs.toFixed(2)} m/s. The tracker kept to the same player ${Math.round(a.idf1 * 100)}% of the time, so part of this can be someone else.`
            : "This clip was not graded, so we cannot say how accurate these numbers are."}{" "}
          They cover only the minutes seen, not the whole match.
        </p>
      </div>
    </li>
  );
}
