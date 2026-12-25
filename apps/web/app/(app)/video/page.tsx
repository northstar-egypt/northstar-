"use client";

/**
 * Match video (apps/api/app/routers/video.py, numbers from ml/vision).
 *
 * What one fixed camera measured over a stretch of a match: where each team stood, how its shape
 * moved, and how far and fast each tracked player ran. The tracker does not know who anyone is: a
 * coach says so (NameCard), and the clip then shows in that player's file. /video?clip=..&track=..
 * opens on one clip and player. Every clip says how accurate the
 * numbers were against hand-drawn boxes, or that it was not graded. Names and units of every
 * number come from the sport module (packages/shared/sports/football.json, videoPeriods).
 * Mark a pass and it says what opened the other team up (components/video-moment.tsx).
 * A coach sends their own match video from here (components/video-upload.tsx).
 * When the clip was run through the ball detector, the ball section replays where the ball went,
 * which team had it, and the passes, next to how those graded against the match's annotated events.
 */

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Banner, Button, Card, Chip, Field, SectionTitle, Skeleton, Stat, Table, Td, Th, inputClass } from "@/components/ui";
import { getSquad, getVideo, getVideos, nameTrack, unnameTrack } from "@/lib/api";
import { MomentSection } from "@/components/video-moment";
import { VideoUploads } from "@/components/video-upload";
import { useAuth } from "@/lib/auth";
import { PitchLines, TEAM_COLOURS, VideoPitch, teamName } from "@/components/video-pitch";
import { cx } from "@/lib/format";
import type { SquadRow, VideoBall, VideoDetail, VideoField, VideoListItem, VideoPlayer, VideoTeam } from "@/lib/types";

/** A tracked player's name when the caller may know it, or their number. */
const playerName = (p: VideoPlayer) => p.name?.fullName ?? `player ${p.track}`;

export default function VideoPage() {
  const [list, setList] = useState<VideoListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const params = useSearchParams();
  const askedClip = params.get("clip");
  const askedTrack = Number(params.get("track") ?? NaN);

  const { user } = useAuth();
  const load = useCallback(() => {
    getVideos()
      .then((rows) => {
        setList(rows);
        setChosen((now) => rows.find((v) => v.id === now)?.id ?? rows.find((v) => v.id === askedClip)?.id ?? rows[0]?.id ?? null);
      })
      .catch((e) => setError(e.message));
  }, [askedClip]);
  useEffect(load, [load]);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1>Match video</h1>
        <p className="text-sm text-slate-400">
          From one fixed camera: where each team stood, how its shape moved, how far and fast every player ran, and where
          the ball went.
        </p>
      </div>
      {user?.role === "coach" ? <VideoUploads onOpen={setChosen} onRemoved={load} /> : null}
      {error ? <Banner tone="warn" title="Could not load">{error}</Banner> : null}
      {!list ? (
        error ? null : <Skeleton className="h-40" />
      ) : list.length === 0 ? (
        <Card>
          <p className="text-sm text-slate-500">
            No match video has been analysed yet. Upload one to see it here.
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
          {chosen ? <Clip id={chosen} track={chosen === askedClip ? askedTrack : NaN} /> : null}
        </>
      )}
    </div>
  );
}

function Clip({ id, track }: { id: string; track: number }) {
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
  return <ClipView key={clip.id} clip={clip} track={track} onChange={setClip} />;
}

function ClipView({ clip, track, onChange }: { clip: VideoDetail; track: number; onChange: (clip: VideoDetail) => void }) {
  // What the pitch shows: a team's heatmap, or one player's.
  const [focus, setFocus] = useState<{ kind: "team"; team: number } | { kind: "player"; track: number }>(
    clip.players.some((p) => p.track === track)
      ? { kind: "player", track }
      : { kind: "team", team: clip.teams[0]?.team ?? 0 },
  );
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
            ? `Where ${playerName(player)} (${teamName(player.team)}) went`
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
        {player ? <NameCard key={player.track} clip={clip} player={player} onChange={onChange} /> : null}
      </Card>

      {clip.hasReplay ? <MomentSection clip={clip} /> : null}

      {clip.ball ? <BallSection clip={clip} ball={clip.ball} /> : null}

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
          Players followed for 30 seconds or more, over the length of this clip. Speeds are smoothed over 2 seconds; a sprint is at least 1 second above 7 m/s (25 km/h).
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
      <Banner tone="warn" title="Accuracy not measured on this clip">
        Accuracy is measured on clips where the players were also marked by hand. This one was not, so read its numbers as estimates.
        {clip.mapError !== null
          ? ` The pitch marks fit to about ${clip.mapError.toFixed(1)} m, provided the pitch size entered is right.`
          : ""}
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

/* ------------------------------------------------------------------ who a player is */

/** Who the chosen player is. A coach says so for their own squad; everyone else reads it. */
function NameCard({ clip, player, onChange }: {
  clip: VideoDetail;
  player: VideoPlayer;
  onChange: (clip: VideoDetail) => void;
}) {
  const [squad, setSquad] = useState<SquadRow[] | null>(null);
  const [playerId, setPlayerId] = useState("");
  const [playedOn, setPlayedOn] = useState(clip.playedOn ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const asking = clip.canName && !player.name;

  useEffect(() => {
    if (!asking) return;
    getSquad().then(setSquad).catch((e) => setError(e.message));
  }, [asking]);

  async function run(write: () => Promise<VideoDetail>) {
    setBusy(true);
    setError(null);
    try {
      onChange(await write());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Not saved.");
    } finally {
      setBusy(false);
    }
  }

  const problem = error ? <p role="alert" className="mt-2 text-sm text-amber-200">{error}</p> : null;
  const box = "mt-4 border-t-2 border-slate-700 pt-4";

  if (player.name) {
    return (
      <div className={box}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-slate-300">
            {player.name.playerId ? (
              <>
                This is{" "}
                <Link href={`/players/${player.name.playerId}`} className="font-semibold text-brand-300 hover:underline">
                  <bdi>{player.name.fullName}</bdi>
                </Link>
                {clip.playedOn ? `, ${clip.playedOn}` : ""}.
              </>
            ) : (
              "A coach has named this player. The name is visible to people with access to their file."
            )}
          </p>
          {player.name.removable && clip.canName ? (
            <Button disabled={busy} onClick={() => run(() => unnameTrack(clip.id, player.track))}>
              Wrong player, take the name off
            </Button>
          ) : null}
        </div>
        {problem}
      </div>
    );
  }
  if (!clip.canName) {
    return <p className="mt-3 text-sm text-slate-400">Not named yet. Their coach can add the name.</p>;
  }
  const choices = (squad ?? []).filter((row) => row.player.primarySport === clip.sport);
  return (
    <form
      className={box}
      onSubmit={(e) => {
        e.preventDefault();
        run(() => nameTrack(clip.id, player.track, playerId, playedOn));
      }}
    >
      <p className="mb-3 text-sm text-slate-300">
        Who is this? These numbers go on their file, where scouts who may see them can find the clip.
      </p>
      <div className="grid items-end gap-3 sm:grid-cols-[2fr_1fr_auto]">
        <Field label="Player">
          <select required value={playerId} onChange={(e) => setPlayerId(e.target.value)} className={inputClass}>
            <option value="" disabled>{squad ? "Choose from your squad" : "Loading your squad"}</option>
            {choices.map((row) => <option key={row.player.id} value={row.player.id}>{row.player.fullName}</option>)}
          </select>
        </Field>
        <Field label="Day of the match">
          <input
            type="date" required readOnly={clip.playedOn !== null} value={playedOn}
            onChange={(e) => setPlayedOn(e.target.value)} className={inputClass}
          />
        </Field>
        <Button type="submit" variant="primary" disabled={busy || !playerId}>Save name</Button>
      </div>
      {problem}
    </form>
  );
}

/* ------------------------------------------------------------------ ball */

const TRAIL_SECONDS = 5;

function BallSection({ clip, ball }: { clip: VideoDetail; ball: VideoBall }) {
  const a = ball.accuracy;
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  const complete = ball.passes.filter((p) => p.complete).length;
  const share = (team: number) => ball.possession.find((p) => p.team === team)?.share ?? 0;
  return (
    <Card>
      <SectionTitle>The ball</SectionTitle>
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Stat
          label="Ball found"
          value={pct(ball.seenFrames / Math.max(1, ball.searchedFrames))}
          hint={`of the ${ball.searchedFrames} frames searched; hardest in crowds and in the air`}
        />
        <div className="flex flex-col gap-1 bg-slate-900 p-4">
          <span className="text-xs font-medium uppercase tracking-wide text-slate-400">Possession</span>
          {ball.possession.length ? (
            <>
              <div className="mt-2 flex h-3 overflow-hidden rounded-full" aria-hidden>
                {clip.teams.map((t) => (
                  <div key={t.team} style={{ width: pct(share(t.team)), background: TEAM_COLOURS[t.team % 2] }} />
                ))}
              </div>
              <div className="flex justify-between text-sm tabular-nums text-slate-200">
                {clip.teams.map((t) => (
                  <span key={t.team}>
                    {teamName(t.team)} {pct(share(t.team))}
                  </span>
                ))}
              </div>
              <span className="text-xs text-slate-500">share of the time the ball was at a team&apos;s feet</span>
            </>
          ) : (
            <span className="text-sm text-slate-500">No possession picked up in this clip.</span>
          )}
        </div>
        {ball.surePassesOnly ? (
          <Stat
            label="Sure passes"
            value={complete}
            hint="the clearest passes only; the real total is higher"
          />
        ) : (
          <Stat
            label="Passes"
            value={complete}
            hint={`from the ball changing feet within a team; it changed team ${ball.passes.length - complete} times (accuracy not measured)`}
          />
        )}
      </div>
      <BallReplay clip={clip} ball={ball} />
      {a ? (
        <div className="mt-4 bg-slate-900 p-4 text-sm text-slate-300">
          <div className="mb-2 font-semibold text-slate-100">How accurate it is</div>
          <p className="mb-2 text-xs text-slate-500">Graded against {a.gradedAgainst}: {a.events} events in this clip.</p>
          <ul className="flex flex-col gap-1.5">
            <li>
              The ball was found at <b>{pct(a.ballSeenAtEvents)}</b> of the real events
              {a.ballErrorMedianM !== null ? <>, typically <b>{a.ballErrorMedianM.toFixed(1)} m</b> from where it really was</> : null}.
            </li>
            {a.possessionTeamRight !== null ? (
              <li>
                The team on the ball was right <b>{pct(a.possessionTeamRight)}</b> of the time.
              </li>
            ) : null}
            {ball.surePassesOnly ? (
              <li>
                Passes: <b>{a.matched} of the {a.ourPasses}</b> passes shown here are real. We show the clearest ones, {a.matched} of the {a.truePasses} real passes in this clip.
              </li>
            ) : (
              <li>
                Passes: <b>{a.matched} of the {a.truePasses}</b> real passes were found, and <b>{a.matched} of the {a.ourPasses}</b> passes
                shown here are real. Look at the overall pattern more than any single pass.
              </li>
            )}
          </ul>
          <p className="mt-2 text-xs text-slate-500">Ball detector: {ball.model || "not recorded"}.</p>
        </div>
      ) : (
        <div className="mt-4">
          <Banner tone="warn" title="Ball accuracy not measured on this clip">
            It is measured on clips with events marked by hand. This one has none, so read the ball, possession and passes as estimates.
          </Banner>
        </div>
      )}
    </Card>
  );
}

function BallReplay({ clip, ball }: { clip: VideoDetail; ball: VideoBall }) {
  const m = 5;
  const W = clip.pitchLength * m;
  const H = clip.pitchWidth * m;
  const end = ball.path.length ? ball.path[ball.path.length - 1][0] : 0;
  const [t, setT] = useState(end);
  const [playing, setPlaying] = useState(false);
  const last = useRef<number | null>(null);

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = (now: number) => {
      const dt = last.current === null ? 0 : (now - last.current) / 1000;
      last.current = now;
      setT((v) => {
        const next = v + dt;
        if (next >= end) {
          setPlaying(false);
          return end;
        }
        return next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      last.current = null;
    };
  }, [playing, end]);

  // The path in pieces: a gap of more than a second means the ball was lost, so no line is drawn across it.
  const pieces = useMemo(() => {
    const out: [number, number, number][][] = [];
    for (const p of ball.path) {
      const cur = out[out.length - 1];
      if (cur && p[0] - cur[cur.length - 1][0] <= 1) cur.push(p);
      else out.push([p]);
    }
    return out;
  }, [ball.path]);
  const whole = !playing && t >= end;
  const from = whole ? -Infinity : t - TRAIL_SECONDS;
  const trail = pieces.map((piece) => piece.filter((p) => p[0] >= from && p[0] <= t)).filter((p) => p.length > 1);
  const now = [...ball.path].reverse().find((p) => p[0] <= t);
  const seen = now && t - now[0] <= 1;
  // The whole clip shows passes only (turnovers would bury them); the replay shows both.
  const passes = ball.passes.filter((p) => p.t >= from && p.t <= t && (p.complete || !whole));
  const pts = (piece: [number, number, number][]) => piece.map((p) => `${p[1] * m},${p[2] * m}`).join(" ");

  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Pitch with the ball's path and passes">
        <defs>
          {[0, 1].map((k) => (
            <marker key={k} id={`arrow-${k}`} viewBox="0 0 10 10" refX={9} refY={5} markerWidth={6} markerHeight={6} orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" fill={TEAM_COLOURS[k]} />
            </marker>
          ))}
        </defs>
        <rect x={0} y={0} width={W} height={H} fill="#131315" />
        <PitchLines W={W} H={H} m={m} />
        {!whole
          ? pieces.map((piece, i) => (
              <polyline key={`all-${i}`} points={pts(piece)} fill="none" stroke="#77777f" strokeWidth={1} strokeOpacity={0.5} />
            ))
          : null}
        {trail.map((piece, i) => (
          <polyline key={`trail-${i}`} points={pts(piece)} fill="none" stroke="#ffffff" strokeWidth={whole ? 1.5 : 2.5} strokeOpacity={whole ? 0.55 : 0.9} />
        ))}
        {passes.map((p, i) => (
          <line
            key={`pass-${i}`}
            x1={p.fromXy[0] * m}
            y1={p.fromXy[1] * m}
            x2={p.toXy[0] * m}
            y2={p.toXy[1] * m}
            stroke={TEAM_COLOURS[p.team % 2]}
            strokeWidth={2.5}
            strokeDasharray={p.complete ? undefined : "6 5"}
            markerEnd={`url(#arrow-${p.team % 2})`}
          >
            <title>{`${p.complete ? "Pass" : "Turnover"} by ${teamName(p.team)} at ${p.t.toFixed(1)} s`}</title>
          </line>
        ))}
        {!whole && now && seen ? <circle cx={now[1] * m} cy={now[2] * m} r={7} fill="#ffffff" stroke="#151517" strokeWidth={2} /> : null}
      </svg>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="min-h-11 rounded-lg border border-slate-700 px-4 text-sm text-slate-200 hover:border-slate-500"
          onClick={() => {
            if (!playing && t >= end) setT(0);
            setPlaying((v) => !v);
          }}
        >
          {playing ? "Pause" : t >= end ? "Replay" : "Play"}
        </button>
        <input
          type="range"
          min={0}
          max={end}
          step={0.2}
          value={t}
          onChange={(e) => {
            setPlaying(false);
            setT(Number(e.target.value));
          }}
          className="min-w-40 flex-1 accent-brand-400"
          aria-label="Time in the clip"
        />
        <span className="w-28 text-end text-sm tabular-nums text-slate-400">
          {t.toFixed(1)} s{!whole && !seen ? ", ball lost" : ""}
        </span>
      </div>
      <p className="mt-2 text-xs text-slate-500">
        {ball.surePassesOnly
          ? whole
            ? "The whole clip: every place the ball was seen, and the passes we are sure of."
            : `The last ${TRAIL_SECONDS} seconds: the ball's trail, and the passes we are sure of in that time.`
          : whole
            ? "The whole clip: every place the ball was seen, and every pass. Press Play to see turnovers (dashed) as well."
            : `The last ${TRAIL_SECONDS} seconds: the ball's trail, and passes (solid) and turnovers (dashed) in that time.`}{" "}
        Arrows are in the colour of the team that played the ball. Where the ball was lost, no line is drawn.
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ team shape */

const SHAPE_COLOURS: Record<string, string> = {
  width: "#e5333d",
  depth: "#9085e9",
  compactness: "#1f9e78",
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
              <span className="me-1 inline-block h-2 w-2 rounded-full" style={{ background: SHAPE_COLOURS[f.key] ?? "#b9b9be" }} />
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
              <line x1={pad.l} x2={W - pad.r} y1={y(top * f)} y2={y(top * f)} stroke="#232327" />
              <text x={pad.l - 4} y={y(top * f) + 3} textAnchor="end" fontSize={10} fill="#98989f">
                {Math.round(top * f)}
              </text>
            </g>
          ))}
          <text x={pad.l} y={H - 4} fontSize={10} fill="#98989f">{`${Math.round(t0)} s`}</text>
          <text x={W - pad.r} y={H - 4} fontSize={10} fill="#98989f" textAnchor="end">{`${Math.round(t1)} s`}</text>
          {fields.map((f) => (
            <polyline
              key={f.key}
              fill="none"
              stroke={SHAPE_COLOURS[f.key] ?? "#b9b9be"}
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
                className={cx("hover:text-slate-200", sortKey === f.key && "text-brand-300")}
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
            className={cx("cursor-pointer hover:bg-slate-800/40", p.track === selected && "bg-brand-950/40")}
            onClick={() => onPick(p.track)}
          >
            <Td className="whitespace-nowrap">
              {p.name?.fullName ? <bdi>{p.name.fullName}</bdi> : p.track}
              {p.name && !p.name.fullName ? <span className="ms-2 text-xs text-slate-500">named</span> : null}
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
