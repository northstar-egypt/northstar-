"use client";

/**
 * Why a pass opened a team up. The match video plays with every tracked player ringed on the grass
 * (video-stage.tsx), over a drawn pitch of the same moment, or the drawn pitch alone when this server
 * does not have the video. The coach stops at the kick and clicks the passer, then stops when a
 * teammate gets the ball and clicks them. Clicking people, not grass, means the team is never guessed.
 * People are called by their part in the pass, never by their track number: beside the video it would
 * read as a shirt number, and it is not one.
 * The API answers from the tracks how close the
 * nearest defender was and whether the receiver outran theirs
 * (GET /video/{id}/moment, ml/vision/moments.py). Nothing is saved, and an answer the tracks cannot
 * give is said to be missing. How often the answers were right comes with the replay.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { PitchLines } from "@/components/video-pitch";
import { Button, Card, Field, SectionTitle, Skeleton, inputClass } from "@/components/ui";
import { ATTACK, DEFEND, VideoStage, at, type Spot } from "@/components/video-stage";
import { getMoment, getReplay, videoFileUrl } from "@/lib/api";
import { cx } from "@/lib/format";
import type { ReplayTrack, VideoDetail, VideoMoment, VideoReplay } from "@/lib/types";

const PART = 60; // seconds of a long clip shown at a time
const SPARE = 10; // and a little more, so a pass can cross into the next part
const M = 5; // SVG units per metre
const LEAD = 1.5; // the replay of a marked pass starts this long before the kick
const TAIL = 1; // and runs this long after the ball arrived
const HOLD = 2200; // it stands still at the kick this long, ms, to show the pressure
const SLOW = 0.5; // and the run is in slow motion

// Within the usual error of the line between yes and no, the headline does not pick a side.
const FREE_M = 3;
const CLOSE_M = 1;
const FASTER_KMH = 3;
const CLOSE_KMH = 1.2;

// Open footage asks to be credited where it is shown.
const CREDIT: Record<string, string> = { soccertrack: "Match video: SoccerTrack v2, CC BY 4.0" };

const NEAR_M = 5; // a click means the player this close to it

export function MomentSection({ clip }: { clip: VideoDetail }) {
  const [part, setPart] = useState(0);
  const [replay, setReplay] = useState<VideoReplay | null>(null);
  const [error, setError] = useState<string | null>(null);
  const parts = Math.max(1, Math.ceil(clip.durationSeconds / PART));

  useEffect(() => {
    let stale = false;
    setReplay(null);
    setError(null);
    getReplay(clip.id, part * PART, PART + SPARE)
      .then((r) => !stale && setReplay(r))
      .catch((e) => !stale && setError(e.message));
    return () => {
      stale = true;
    };
  }, [clip.id, part]);

  return (
    <Card>
      <SectionTitle
        action={
          parts > 1 ? (
            <Field label="Minute">
              <select className={inputClass} value={part} onChange={(e) => setPart(Number(e.target.value))}>
                {Array.from({ length: parts }, (_, k) => (
                  <option key={k} value={k}>{k + 1}</option>
                ))}
              </select>
            </Field>
          ) : null
        }
      >
        What opened them up?
      </SectionTitle>
      {error ? <p role="alert" className="text-sm text-amber-200">{error}</p> : null}
      {replay ? (
        <Marker key={part} clip={clip} replay={replay} start={part * PART} end={Math.min(clip.durationSeconds, (part + 1) * PART + SPARE)} />
      ) : error ? null : (
        <Skeleton className="h-96" />
      )}
    </Card>
  );
}

function Marker({ clip, replay, start, end }: { clip: VideoDetail; replay: VideoReplay; start: number; end: number }) {
  const [t, setT] = useState(start);
  const [playing, setPlaying] = useState<{ until: number; story: boolean } | null>(null);
  const [held, setHeld] = useState(false);
  const [whole, setWhole] = useState(false);
  const [broken, setBroken] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const [kick, setKick] = useState<Spot | null>(null);
  const [arrival, setArrival] = useState<Spot | null>(null);
  const [missed, setMissed] = useState<string | null>(null);
  const [answer, setAnswer] = useState<VideoMoment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const W = clip.pitchLength * M;
  const H = clip.pitchWidth * M;
  const step = replay.step;
  const until = playing?.until;

  const kickTime = kick?.t;
  const onVideo = clip.hasVideo && replay.view !== null && !broken;
  const offset = clip.startSeconds;

  // The moment of the frame on the screen, which is a little behind the clock while playing or
  // moving. Everything drawn on the video goes by it, so a ring never runs ahead of its player.
  const [onScreen, setOnScreen] = useState<number | null>(null);
  useEffect(() => {
    const film = onVideo ? video.current : null;
    if (!film || !("requestVideoFrameCallback" in film)) return;
    let ask = 0;
    const seen = (_: number, frame: { mediaTime: number }) => {
      setOnScreen(frame.mediaTime - offset);
      ask = film.requestVideoFrameCallback(seen);
    };
    ask = film.requestVideoFrameCallback(seen);
    return () => film.cancelVideoFrameCallback(ask);
  }, [onVideo, offset]);

  /** Move to a moment. The video shows the frame that moment falls in. */
  const seek = useCallback((v: number) => {
    const to = Math.min(end, Math.max(start, v));
    setT(to);
    if (video.current) video.current.currentTime = offset + to + 0.01;
  }, [start, end, offset]);

  // Playing: the video keeps the time when there is one, and a clock does when there is not. A
  // marked pass is played as a story: it stands still at the kick, then goes on in slow motion.
  const story = playing?.story ?? false;
  useEffect(() => {
    if (until === undefined) return;
    const film = onVideo ? video.current : null;
    let frame = 0;
    let last: number | null = null;
    let holding = 0;
    let shown = false;
    if (film) {
      film.playbackRate = 1;
      film.play().catch(() => setPlaying(null));
    }
    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      const dt = last === null ? 0 : (now - last) / 1000;
      last = now;
      if (holding) {
        if (now < holding) return;
        holding = 0;
        setHeld(false);
        if (film) {
          film.playbackRate = SLOW;
          film.play().catch(() => setPlaying(null));
        }
      }
      setT((v) => {
        const rate = story && shown ? SLOW : 1;
        let next = film ? (film.seeking ? v : film.currentTime - offset) : v + dt * rate;
        if (story && !shown && kickTime !== undefined && next >= kickTime) {
          shown = true;
          holding = now + HOLD;
          film?.pause();
          setHeld(true);
          next = kickTime;
        }
        return Math.min(until, Math.max(start, next));
      });
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      film?.pause();
      setHeld(false);
    };
  }, [until, story, kickTime, onVideo, offset, start]);
  useEffect(() => {
    if (until !== undefined && t >= until) setPlaying(null);
  }, [t, until]);

  // Only the latest question's answer is kept.
  useEffect(() => {
    setAnswer(null);
    setError(null);
    if (!kick || !arrival) return;
    let stale = false;
    getMoment(clip.id, { passer: kick.track, receiver: arrival.track, kick: kick.t, arrive: arrival.t })
      .then((a) => !stale && setAnswer(a))
      .catch((e) => !stale && setError(e.message));
    return () => {
      stale = true;
    };
  }, [clip.id, kick, arrival]);

  const go = (v: number) => {
    setPlaying(null);
    seek(v);
  };

  /** The player nearest a click: anyone for the kick, then only the passer's teammates. */
  function nearest(x: number, y: number): Spot | null {
    let best: Spot | null = null;
    let reach = NEAR_M;
    for (const track of replay.tracks) {
      if (kick && (track.team !== kick.team || track.track === kick.track)) continue;
      const p = at(track, t, step);
      const far = p ? Math.hypot(p[0] - x, p[1] - y) : Infinity;
      if (p && far <= reach) {
        reach = far;
        best = { t, track: track.track, team: track.team, x: p[0], y: p[1] };
      }
    }
    return best;
  }

  function mark(e: React.MouseEvent<SVGSVGElement>) {
    const matrix = svg.current?.getScreenCTM();
    if (!matrix || (kick && arrival)) return;
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse());
    choose(nearest(p.x / M, p.y / M));
  }

  function choose(spot: Spot | null) {
    if (kick && arrival) return;
    setPlaying(null);
    if (kick && t <= kick.t) return setMissed("First move on to the moment the ball arrives.");
    if (!spot) {
      return setMissed(kick ? "None of the passer's teammates is there. Click the one who gets the ball." : "Nobody is there. Click the player who kicks the ball.");
    }
    setMissed(null);
    if (kick) setArrival(spot);
    else setKick(spot);
  }

  function pick(track: ReplayTrack | null) {
    if (onScreen !== null && Math.abs(onScreen - t) > 0.1) return; // the picture is still loading
    const p = track && at(track, t, step);
    choose(track && p ? { t, track: track.track, team: track.team, x: p[0], y: p[1] } : null);
  }

  function again() {
    setPlaying(null);
    setKick(null);
    setArrival(null);
    setMissed(null);
  }

  const names = useMemo(
    () => new Map(clip.players.map((p) => [p.track, p.name?.fullName ?? null])),
    [clip.players],
  );
  const who = (track: number) => names.get(track) ?? null;
  const ball = clip.ball?.path.findLast((p) => p[0] <= t + 0.01);
  const seen = ball && t - ball[0] <= 0.4 ? ball : null;
  const pressure = answer?.pressure ?? null;
  const pace = answer?.pace ?? null;
  const special = new Set([kick?.track, arrival?.track, pressure?.track, pace?.defender]);
  const trail = (n: number) => {
    const track = replay.tracks.find((r) => r.track === n);
    if (!track || !kick || !arrival) return "";
    const out: string[] = [];
    for (let s = kick.t; s <= Math.min(t, arrival.t + TAIL); s += step) {
      const p = at(track, s, step);
      if (p) out.push(`${p[0] * M},${p[1] * M}`);
    }
    return out.join(" ");
  };
  const instruction = !kick
    ? "1. Move to the moment the pass is kicked, then click the player who kicks it."
    : !arrival
      ? t > kick.t
        ? "2. Now click the teammate who gets the ball."
        : "2. Move on to the moment a teammate gets the ball, then click them."
      : "Here is what happened. Play it back, or mark another pass.";

  const caption = headline(answer, kick, arrival, t, held);
  const controls = (
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          onClick={() => {
            if (playing) return setPlaying(null);
            const from = kick && arrival ? Math.max(start, kick.t - LEAD) : t >= end ? start : t;
            seek(from);
            setPlaying({ until: kick && arrival ? Math.min(end, arrival.t + TAIL) : end, story: !!(kick && arrival) });
          }}
        >
          {playing ? "Pause" : kick && arrival ? "Play it back" : "Play"}
        </Button>
        <Button size="sm" onClick={() => go(t - step)} aria-label="Back a fifth of a second">−</Button>
        <Button size="sm" onClick={() => go(t + step)} aria-label="Forward a fifth of a second">+</Button>
        {onVideo ? (
          <Button size="sm" aria-pressed={whole} onClick={() => setWhole((v) => !v)}>{whole ? "Follow the play" : "Whole pitch"}</Button>
        ) : null}
        <input
          type="range" min={start} max={end} step={step} value={t}
          onChange={(e) => go(Number(e.target.value))}
          className="min-w-40 flex-1 accent-brand-400" aria-label="Time in the clip"
        />
        <span className="w-16 text-end text-sm tabular-nums text-slate-400">{t.toFixed(1)} s</span>
      </div>
  );

  return (
    <div>
      <p className="mb-3 text-base text-slate-200" aria-live="polite">{instruction}</p>
      {missed ? <p role="alert" className="mb-3 text-sm text-amber-200">{missed}</p> : null}
      {onVideo && replay.view ? (
        <div className="mb-3">
          <VideoStage
            src={videoFileUrl(clip.id)} view={replay.view} tracks={replay.tracks} step={step} t={onScreen ?? t} videoRef={video}
            kick={kick} arrival={arrival} defender={pace?.defender} presser={pressure?.track} metres={pressure?.metres}
            tops={pace ? [pace.kmh, pace.defenderKmh] : undefined}
            caption={caption} whole={whole} onPick={kick && arrival ? undefined : pick} onFail={() => setBroken(true)} 
            label={(n) => who(n) ?? (kick ? "Gets the ball" : "Kicks the pass")}
          />
          {CREDIT[clip.source] ? <p className="mt-1 text-xs text-slate-500">{CREDIT[clip.source]}</p> : null}
        </div>
      ) : clip.hasVideo ? (
        <p className="mb-3 text-sm text-slate-400">This browser cannot play the video, so here is the drawn pitch.</p>
      ) : null}
      {controls}
      <div className={cx(onVideo && "mt-4 grid items-start gap-4 lg:grid-cols-[2fr_3fr]")}>
      <svg
        ref={svg}
        viewBox={`0 0 ${W} ${H}`}
        className={cx("w-full touch-manipulation", !(kick && arrival) && "cursor-crosshair")}
        role="img"
        aria-label="Pitch replay. Click the player who kicks the pass, then the teammate who gets it."
        onClick={mark}
      >
        <rect x={0} y={0} width={W} height={H} fill="#131315" />
        <PitchLines W={W} H={H} m={M} />
        {kick && arrival ? (
          <line x1={kick.x * M} y1={kick.y * M} x2={arrival.x * M} y2={arrival.y * M} stroke="#ffffff" strokeWidth={2} strokeDasharray="6 5" />
        ) : null}
        {pace ? (
          <>
            <polyline points={trail(pace.track)} fill="none" stroke={ATTACK} strokeWidth={4} strokeOpacity={0.8} />
            <polyline points={trail(pace.defender)} fill="none" stroke={DEFEND} strokeWidth={4} strokeOpacity={0.8} />
          </>
        ) : null}
        {replay.tracks.map((track) => {
          const p = at(track, t, step);
          if (!p) return null;
          const on = special.has(track.track);
          const red = track.team === (kick?.team ?? 0);
          return (
            <circle
              key={track.track}
              cx={p[0] * M}
              cy={p[1] * M}
              r={on ? 9 : 7}
              fill={red ? ATTACK : DEFEND}
              fillOpacity={!on && (answer || (kick && track.team !== kick.team)) ? 0.45 : 0.95}
              stroke={on || (red && track.role === "keeper") ? "#ffffff" : red ? "#151517" : "#8a8a93"}
              strokeWidth={on ? 3 : track.role === "keeper" ? 2 : 1}
              strokeDasharray={track.role === "keeper" && !on ? "3 2" : undefined}
            >
              <title>{[who(track.track), kick && (red ? "Team on the ball" : "Defending team"), track.role === "keeper" && "Goalkeeper"].filter(Boolean).join(", ") || "Player"}</title>
            </circle>
          );
        })}
        {seen ? <circle cx={seen[1] * M} cy={seen[2] * M} r={5} fill="none" stroke="#ffffff" strokeWidth={1.5} strokeDasharray="2 2" pointerEvents="none" /> : null}
        {[kick, arrival].map((spot, k) =>
          spot ? (
            <g key={k} pointerEvents="none">
              <circle cx={spot.x * M} cy={spot.y * M} r={11} fill="none" stroke="#ffffff" strokeWidth={2} />
              <text x={spot.x * M} y={spot.y * M - 15} textAnchor="middle" fontSize={13} fontWeight={700} fill="#ffffff">{k + 1}</text>
            </g>
          ) : null,
        )}
      </svg>

      <div>
      {clip.ball ? (
        <p className="mt-2 text-xs text-slate-500">
          The small dashed ring is where the computer thinks the ball is. It is right about two times in three, so go by the players.
        </p>
      ) : null}

      {kick ? (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <span className="text-sm text-slate-300">
            <span className="me-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: ATTACK }} />
            Team on the ball
            <span className="me-1.5 ms-4 inline-block h-2.5 w-2.5 rounded-full" style={{ background: DEFEND }} />
            Defending team
          </span>
          <Button size="sm" onClick={again}>Mark another pass</Button>
        </div>
      ) : null}

      {error ? <p role="alert" className="mt-3 text-sm text-amber-200">{error}</p> : null}
      {answer ? <Answer answer={answer} who={who} grade={replay.grade} /> : null}
      </div>
      </div>
    </div>
  );
}

const pressureWords = (p: NonNullable<VideoMoment["pressure"]>) =>
  Math.abs(p.metres - FREE_M) < CLOSE_M ? "Only light pressure" : p.free ? "Nobody closed them down" : "Under pressure";
const paceWords = (p: NonNullable<VideoMoment["pace"]>) =>
  Math.abs(p.kmh - p.defenderKmh - FASTER_KMH) < CLOSE_KMH
    ? "A close race"
    : p.faster ? "The defender could not keep up" : "The defender had the pace";

/** The line on the video: the pressure while it stands at the kick, the run once the ball is there. */
function headline(answer: VideoMoment | null, kick: Spot | null, arrival: Spot | null, t: number, held: boolean): string | null {
  if (!answer || !kick || !arrival) return null;
  if (answer.pressure && (held || Math.abs(t - kick.t) < 0.05)) return pressureWords(answer.pressure);
  if (answer.pace && t >= arrival.t - 0.05) return paceWords(answer.pace);
  return null;
}

function Answer({ answer, who, grade }: { answer: VideoMoment; who: (track: number) => string | null; grade: VideoReplay["grade"] }) {
  const { pressure, pace } = answer;
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  const box = "bg-slate-900 p-4";
  const label = "text-xs font-medium uppercase tracking-wide text-slate-400";
  return (
    <div className="mt-4">
      <div className="grid gap-3 xl:grid-cols-2">
        <div className={box}>
          <div className={label}>Pressure on the ball</div>
          {pressure ? (
            <>
              <div className="mt-1 text-2xl font-semibold text-slate-100">
                {pressureWords(pressure)}
              </div>
              <p className="mt-1 text-sm text-slate-300">
                The nearest defender{who(pressure.track) ? <>, <bdi>{who(pressure.track)}</bdi>,</> : null} was <b>{pressure.metres.toFixed(1)} m</b> away when the pass was kicked.
              </p>
            </>
          ) : (
            <p className="mt-1 text-sm text-slate-300">No defender was tracked at that moment.</p>
          )}
        </div>
        <div className={box}>
          <div className={label}>The run</div>
          {pace ? (
            <>
              <div className="mt-1 text-2xl font-semibold text-slate-100">
                {paceWords(pace)}
              </div>
              <SpeedBars rows={[[who(pace.track) ?? "Receiver", pace.kmh], [who(pace.defender) ?? "Defender", pace.defenderKmh]]} />
              <p className="mt-2 text-sm text-slate-300">
                Top speed during the pass. They were {pace.metresApart.toFixed(1)} m apart at the kick.
              </p>
            </>
          ) : (
            <p className="mt-1 text-sm text-slate-300">
              The camera did not follow both the receiver and the defender for the whole run, so the speeds are left out.
            </p>
          )}
        </div>
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Checked on {grade.passes} forward passes against tracks made by hand: the pressure answer matched {pct(grade.pressureAgrees)} of
        the time, the run {pct(grade.paceAgrees)}, when both players could be followed. The limits are 3 m for pressure and 3 km/h for the run.
      </p>
    </div>
  );
}

/** The receiver's top speed over the defender's, on one scale. */
function SpeedBars({ rows }: { rows: [string, number][] }) {
  const top = Math.max(36, ...rows.map((r) => r[1]));
  return (
    <div className="mt-3 flex flex-col gap-2">
      {rows.map(([name, kmh], k) => (
        <div key={k} className="grid grid-cols-[minmax(0,8rem)_1fr_5rem] items-center gap-2 text-sm">
          <bdi className="truncate text-slate-300">{name}</bdi>
          <div className="h-3 bg-slate-800" aria-hidden>
            <div className={cx("h-3", k === 0 ? "bg-brand-500" : "bg-slate-400")} style={{ width: `${(kmh / top) * 100}%` }} />
          </div>
          <span className="text-end tabular-nums text-slate-100">{kmh.toFixed(1)} km/h</span>
        </div>
      ))}
    </div>
  );
}
