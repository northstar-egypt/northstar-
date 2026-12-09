"use client";

/**
 * Match video (apps/api/app/routers/video.py, numbers from ml/vision).
 *
 * What one fixed camera measured over a stretch of a match: where each team stood, how its shape
 * moved, and how far and fast each tracked player ran. A tracked player is a track, not a named
 * person, because identity can switch when two players cross. Every clip says how accurate the
 * numbers were against hand-drawn boxes, or that it was not graded. Names and units of every
 * number come from the sport module (packages/shared/sports/football.json, videoPeriods).
 */

import { useEffect, useMemo, useState } from "react";
import { Banner, Card, Chip, Field, SectionTitle, Skeleton, Stat, Table, Td, Th, inputClass } from "@/components/ui";
import { getVideo, getVideos } from "@/lib/api";
import { cx } from "@/lib/format";
import type { VideoDetail, VideoField, VideoListItem, VideoPlayer, VideoTeam } from "@/lib/types";

/** Neutral team colours: the report knows which players belong together, not the kit colours. */
const TEAM_COLOURS = ["#38bdf8", "#f59e0b"];
const teamName = (team: number) => `Team ${String.fromCharCode(65 + team)}`;

export default function VideoPage() {
  const [list, setList] = useState<VideoListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);

  useEffect(() => {
    getVideos()
      .then((rows) => {
        setList(rows);
        if (rows.length) setChosen(rows[0].id);
      })
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Match video</h1>
        <p className="text-sm text-slate-400">
          From one fixed camera: where each team stood, how its shape moved, and how far and fast every player ran.
        </p>
      </div>
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {!list ? (
        error ? null : <Skeleton className="h-40" />
      ) : list.length === 0 ? (
        <Card>
          <p className="text-sm text-slate-500">
            No match video has been analysed yet. data/pipelines/video/README.md says how to load one.
          </p>
        </Card>
      ) : (
        <>
          <Field label="Clip">
            <select className={inputClass} value={chosen ?? ""} onChange={(e) => setChosen(e.target.value)}>
              {list.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.title}
                </option>
              ))}
            </select>
          </Field>
          {chosen ? <Clip id={chosen} /> : null}
        </>
      )}
    </div>
  );
}

function Clip({ id }: { id: string }) {
  const [clip, setClip] = useState<VideoDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setClip(null);
    setError(null);
    getVideo(id)
      .then(setClip)
      .catch((e) => setError(e.message));
  }, [id]);

  if (error) return <Banner tone="warn" title="Could not load this clip">{error}</Banner>;
  if (!clip) return <Skeleton className="h-96" />;
  return <ClipView clip={clip} />;
}

function ClipView({ clip }: { clip: VideoDetail }) {
  // What the pitch shows: a team's heatmap, or one player's.
  const [focus, setFocus] = useState<{ kind: "team"; team: number } | { kind: "player"; track: number }>({
    kind: "team",
    team: clip.teams[0]?.team ?? 0,
  });
  const player = focus.kind === "player" ? clip.players.find((p) => p.track === focus.track) : undefined;
  const team = focus.kind === "team" ? clip.teams.find((t) => t.team === focus.team) : undefined;
  const grid = player?.heatmap ?? team?.heatmap ?? [];
  const tint = TEAM_COLOURS[(player?.team ?? team?.team ?? 0) % TEAM_COLOURS.length];
  const minutes = clip.durationSeconds / 60;

  return (
    <div className="flex flex-col gap-5">
      <Accuracy clip={clip} />

      <Card>
        <SectionTitle
          action={
            <div className="flex flex-wrap gap-2">
              {clip.teams.map((t) => (
                <Chip
                  key={t.team}
                  active={focus.kind === "team" && focus.team === t.team}
                  onClick={() => setFocus({ kind: "team", team: t.team })}
                >
                  <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: TEAM_COLOURS[t.team % 2] }} />
                  {teamName(t.team)}
                </Chip>
              ))}
            </div>
          }
        >
          {player
            ? `Where player ${player.track} (${teamName(player.team)}) went`
            : `Where ${teamName(focus.kind === "team" ? focus.team : 0)} played`}
        </SectionTitle>
        <VideoPitch
          clip={clip}
          grid={grid}
          tint={tint}
          selected={player?.track}
          onPick={(track) => setFocus({ kind: "player", track })}
        />
        <p className="mt-2 text-xs text-slate-500">
          Shading is time spent in each 5 m square{player ? " by this player" : " by the team's outfield players"}. Dots
          are average positions; a ringed dot is a goalkeeper. Click a dot to see that player. Each team&apos;s own goal
          is the end its goalkeeper stood at.
        </p>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        {clip.teams.map((t) => (
          <TeamShape key={t.team} team={t} fields={clip.teamFields} />
        ))}
      </div>

      <Card>
        <SectionTitle>Physical numbers, {minutes < 1.5 ? `${Math.round(clip.durationSeconds)} seconds` : `${minutes.toFixed(0)} minutes`}</SectionTitle>
        <PhysicalTable
          players={clip.players}
          fields={clip.playerFields}
          selected={player?.track}
          onPick={(track) => setFocus({ kind: "player", track })}
        />
        <p className="mt-2 text-xs text-slate-500">
          Only players followed for at least 30 seconds are listed. Speeds are smoothed over 2 seconds; a sprint is at
          least 1 second above 7 m/s (25 km/h). Over one minute these are a sample, not a match total.
        </p>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ accuracy */

function Accuracy({ clip }: { clip: VideoDetail }) {
  const a = clip.accuracy;
  if (!a) {
    return (
      <Banner tone="warn" title="Not graded">
        Nobody has drawn the players by hand on this clip, so we cannot say how accurate these numbers are.
      </Banner>
    );
  }
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Stat label="Players found" value={pct(a.recall)} hint={`of hand-drawn players; ${pct(a.precision)} of what we found was real`} />
      <Stat label="Same player kept" value={pct(a.idf1)} hint="IDF1: how often a track stays on one person" />
      <Stat label="Distance error" value={`${(a.distanceErrorMedian * 100).toFixed(1)}%`} hint="median, per player, against the hand-drawn path" />
      <Stat label="Top speed error" value={`${a.topSpeedErrorMedianMs.toFixed(2)} m/s`} hint={`median; defensive line off by ${a.lineHeightErrorMedianM.toFixed(2)} m`} />
    </div>
  );
}

/* ------------------------------------------------------------------ pitch */

function VideoPitch({
  clip,
  grid,
  tint,
  selected,
  onPick,
}: {
  clip: VideoDetail;
  grid: number[][];
  tint: string;
  selected?: number;
  onPick: (track: number) => void;
}) {
  const m = 5; // SVG units per metre
  const W = clip.pitchLength * m;
  const H = clip.pitchWidth * m;
  const line = { stroke: "#334155", strokeWidth: 2, fill: "none" };
  const peak = Math.max(1, ...grid.flat());
  const boxTop = (H - 40.32 * m) / 2;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Pitch with heatmap and average positions">
      <rect x={0} y={0} width={W} height={H} fill="#0b1f17" />
      {grid.map((row, r) =>
        row.map((count, c) =>
          count > 0 ? (
            <rect
              key={`${r}-${c}`}
              x={c * clip.cell * m}
              y={r * clip.cell * m}
              width={clip.cell * m}
              height={clip.cell * m}
              fill={tint}
              fillOpacity={0.08 + 0.6 * (count / peak)}
            />
          ) : null,
        ),
      )}
      <rect x={1} y={1} width={W - 2} height={H - 2} {...line} />
      <line x1={W / 2} y1={0} x2={W / 2} y2={H} {...line} />
      <circle cx={W / 2} cy={H / 2} r={9.15 * m} {...line} />
      <rect x={1} y={boxTop} width={16.5 * m} height={40.32 * m} {...line} />
      <rect x={W - 1 - 16.5 * m} y={boxTop} width={16.5 * m} height={40.32 * m} {...line} />
      {clip.players.map((p) => {
        const on = p.track === selected;
        return (
          <g key={p.track} className="cursor-pointer" onClick={() => onPick(p.track)}>
            <circle
              cx={p.meanXy[0] * m}
              cy={p.meanXy[1] * m}
              r={on ? 11 : 8}
              fill={TEAM_COLOURS[p.team % 2]}
              fillOpacity={selected === undefined || on ? 0.95 : 0.45}
              stroke={on ? "#f8fafc" : p.role === "keeper" ? "#f8fafc" : "#0f172a"}
              strokeWidth={on ? 3 : p.role === "keeper" ? 2.5 : 1}
              strokeDasharray={p.role === "keeper" && !on ? "3 2" : undefined}
            >
              <title>{`Player ${p.track}, ${teamName(p.team)}${p.role === "keeper" ? ", goalkeeper" : ""}`}</title>
            </circle>
            <text
              x={p.meanXy[0] * m}
              y={p.meanXy[1] * m + 3.5}
              textAnchor="middle"
              fontSize={9}
              fill="#0f172a"
              pointerEvents="none"
            >
              {p.track}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/* ------------------------------------------------------------------ team shape */

const SHAPE_COLOURS: Record<string, string> = {
  width: "#38bdf8",
  depth: "#a78bfa",
  compactness: "#34d399",
  line_height: "#f59e0b",
};

function TeamShape({ team, fields }: { team: VideoTeam; fields: VideoField[] }) {
  const camel = (k: string) => k.replace(/_(\w)/g, (_, c: string) => c.toUpperCase()) as keyof VideoTeam["timeline"][number];
  const points = team.timeline;
  const W = 480;
  const H = 150;
  const pad = { l: 30, r: 8, t: 8, b: 20 };
  const t0 = points[0]?.t ?? 0;
  const t1 = points[points.length - 1]?.t ?? 1;
  const top = Math.max(10, ...fields.flatMap((f) => points.map((p) => Number(p[camel(f.key)]))));
  const x = (t: number) => pad.l + ((t - t0) / Math.max(1, t1 - t0)) * (W - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - v / top) * (H - pad.t - pad.b);

  return (
    <Card>
      <SectionTitle>
        <span className="inline-flex items-center gap-2">
          <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: TEAM_COLOURS[team.team % 2] }} />
          {teamName(team.team)} shape
        </span>
      </SectionTitle>
      <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {fields.map((f) => (
          <div key={f.key}>
            <div className="text-xs text-slate-400">
              <span className="me-1 inline-block h-2 w-2 rounded-full" style={{ background: SHAPE_COLOURS[f.key] ?? "#94a3b8" }} />
              {f.title}
            </div>
            <div className="text-lg font-semibold tabular-nums text-slate-100">
              {team.metrics[f.key]?.toFixed(1) ?? "n/a"} <span className="text-xs text-slate-500">{f.unit}</span>
            </div>
          </div>
        ))}
      </div>
      {points.length > 1 ? (
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`${teamName(team.team)} shape over time`}>
          {[0, 0.5, 1].map((f) => (
            <g key={f}>
              <line x1={pad.l} x2={W - pad.r} y1={y(top * f)} y2={y(top * f)} stroke="#1e293b" />
              <text x={pad.l - 4} y={y(top * f) + 3} textAnchor="end" fontSize={10} fill="#64748b">
                {Math.round(top * f)}
              </text>
            </g>
          ))}
          <text x={pad.l} y={H - 4} fontSize={10} fill="#64748b">{`${Math.round(t0)} s`}</text>
          <text x={W - pad.r} y={H - 4} fontSize={10} fill="#64748b" textAnchor="end">{`${Math.round(t1)} s`}</text>
          {fields.map((f) => (
            <polyline
              key={f.key}
              fill="none"
              stroke={SHAPE_COLOURS[f.key] ?? "#94a3b8"}
              strokeWidth={2}
              points={points.map((p) => `${x(p.t)},${y(Number(p[camel(f.key)]))}`).join(" ")}
            >
              <title>{f.title}</title>
            </polyline>
          ))}
        </svg>
      ) : (
        <p className="text-sm text-slate-500">Too short a clip to draw the shape over time.</p>
      )}
      <p className="mt-2 text-xs text-slate-500">
        Metres, once a second, outfield players only. Line height is how far the last outfield player stands from the
        team&apos;s own goal line.
      </p>
    </Card>
  );
}

/* ------------------------------------------------------------------ physical table */

function PhysicalTable({
  players,
  fields,
  selected,
  onPick,
}: {
  players: VideoPlayer[];
  fields: VideoField[];
  selected?: number;
  onPick: (track: number) => void;
}) {
  const [sortKey, setSortKey] = useState("distance_m");
  const rows = useMemo(
    () => [...players].sort((a, b) => (b.metrics[sortKey] ?? 0) - (a.metrics[sortKey] ?? 0)),
    [players, sortKey],
  );
  return (
    <Table>
      <thead>
        <tr>
          <Th>Player</Th>
          <Th>Team</Th>
          {fields.map((f) => (
            <Th key={f.key} className="text-end">
              <button
                type="button"
                className={cx("hover:text-slate-200", sortKey === f.key && "text-sky-300")}
                onClick={() => setSortKey(f.key)}
                aria-pressed={sortKey === f.key}
              >
                {f.title}
                {f.unit ? ` (${f.unit})` : ""}
              </button>
            </Th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((p) => (
          <tr
            key={p.track}
            className={cx("cursor-pointer hover:bg-slate-800/40", p.track === selected && "bg-sky-950/40")}
            onClick={() => onPick(p.track)}
          >
            <Td className="whitespace-nowrap">
              {p.track}
              {p.role === "keeper" ? <span className="ms-2 text-xs text-slate-500">goalkeeper</span> : null}
            </Td>
            <Td className="whitespace-nowrap">
              <span className="me-1.5 inline-block h-2 w-2 rounded-full" style={{ background: TEAM_COLOURS[p.team % 2] }} />
              {teamName(p.team)}
            </Td>
            {fields.map((f) => (
              <Td key={f.key} className="text-end tabular-nums">
                {f.key === "sprints" ? p.metrics[f.key] : p.metrics[f.key]?.toFixed(f.key === "minutes" || f.key === "top_speed_ms" ? 2 : 1)}
              </Td>
            ))}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
