"use client";

/**
 * Reading a moment of the match video. The coach clicks the player on the ball, then whoever has it next,
 * and the second click says what happened: a teammate, a pass; the same player, a run with the ball; an
 * opponent, a lost ball. A shot has its own button. The API answers in this order
 * (GET /video/{id}/moment, ml/vision/reading.py): did anything open up at all, and only then why. A safe
 * pass is called a safe pass. When a click a little to the side would change the answer, there is none.
 *
 * Without marking anything, a paused moment shows each team's shape, and the clip's sprints are listed.
 * Any mark can be undone. Clicking people, not grass, means the team is never guessed. People are called by
 * their part in the moment, never by their track number: beside the video it would read as a shirt
 * number, and it is not one. Nothing is saved.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Moment3D } from "@/components/video-3d";
import { PitchLines } from "@/components/video-pitch";
import { Button, Card, Chip, Field, SectionTitle, Skeleton, Table, Td, Th, inputClass } from "@/components/ui";
import { KeepForOpponent } from "@/components/opponent-clips";
import { OwnersField } from "@/components/video-field";
import { ATTACK, VideoStage, at, teamColours, type Overlay, type Spot } from "@/components/video-stage";
import { getFreeze, getMarks, getMoment, getMovement, getReplay, getSpace, keepMark, removeMark, videoFileUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { owners as ownersAt } from "@/lib/field";
import { cx } from "@/lib/format";
import type { PassOption, ReplayTrack, VideoDetail, VideoFreeze, VideoMark, VideoMarks, VideoMoment, VideoMovement, VideoReplay, VideoSpace } from "@/lib/types";

const PART = 60; // seconds of a long clip shown at a time
const SPARE = 10; // and a little more, so an action can cross into the next part
const M = 5; // SVG units per metre
const LEAD = 1.5; // the replay of a marked action starts this long before it
const TAIL = 1; // and runs this long after it
const HOLD = 2200; // it stands still at the start this long, ms, to show the pressure
const SLOW = 0.5; // and goes on in slow motion

// Within the usual error of the line between yes and no, the words do not pick a side.
const FREE_M = 3;
const CLOSE_M = 1;
const FASTER_KMH = 3;
const CLOSE_KMH = 1.2;
const BETTER = 0.02; // this much more danger makes another pass worth pointing out
const BALL_FAR_M = 10; // the ball seen this far from a marked player: maybe the wrong one

// Open footage asks to be credited where it is shown.
const CREDIT: Record<string, string> = { soccertrack: "Match video: SoccerTrack v2, CC BY 4.0" };

const NEAR_M = 5; // a click on the drawn pitch means the player this close to it

export function MomentSection({ clip }: { clip: VideoDetail }) {
  const [part, setPart] = useState(0);
  const [replay, setReplay] = useState<VideoReplay | null>(null);
  const [error, setError] = useState<string | null>(null);
  const parts = Math.max(1, Math.ceil(clip.durationSeconds / PART));

  const [movement, setMovement] = useState<VideoMovement | null>(null);

  // The sprints are extra: without them the rest still works.
  useEffect(() => {
    let stale = false;
    getMovement(clip.id).then((m) => !stale && setMovement(m)).catch(() => undefined);
    return () => {
      stale = true;
    };
  }, [clip.id]);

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
        Read the moment
      </SectionTitle>
      {error ? <p role="alert" className="text-sm text-amber-200">{error}</p> : null}
      {replay ? (
        <Marker key={part} clip={clip} replay={replay} movement={movement} start={part * PART} end={Math.min(clip.durationSeconds, (part + 1) * PART + SPARE)} />
      ) : error ? null : (
        <Skeleton className="h-96" />
      )}
    </Card>
  );
}

type Asked = "shapes" | "free" | null;

function Marker({ clip, replay, movement, start, end }: {
  clip: VideoDetail;
  replay: VideoReplay;
  movement: VideoMovement | null;
  start: number;
  end: number;
}) {
  const [t, setT] = useState(start);
  const [playing, setPlaying] = useState<{ until: number; story: boolean } | null>(null);
  const [held, setHeld] = useState(false);
  const [whole, setWhole] = useState(false);
  const [solid, setSolid] = useState(true);
  const [broken, setBroken] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const [first, setFirst] = useState<Spot | null>(null);
  const [second, setSecond] = useState<Spot | null>(null);
  const [shot, setShot] = useState(false);
  const [asked, setAsked] = useState<Asked>(null);
  const [choices, setChoices] = useState<ReplayTrack[]>([]);
  const [spotlight, setSpotlight] = useState<number | undefined>();
  const [owners, setOwners] = useState(false);
  const [space, setSpace] = useState<VideoSpace | null>(null);
  const [marks, setMarks] = useState<VideoMarks | null>(null);
  const [saving, setSaving] = useState(false);
  const [missed, setMissed] = useState<string | null>(null);
  const [answer, setAnswer] = useState<VideoMoment | null>(null);
  const [freeze, setFreeze] = useState<VideoFreeze | null>(null);
  const [error, setError] = useState<string | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const W = clip.pitchLength * M;
  const H = clip.pitchWidth * M;
  const step = replay.step;
  const until = playing?.until;

  const done = !!first && (!!second || shot);
  const firstTime = first?.t;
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
  // marked action is played as a story: it stands still at the start, then goes on in slow motion.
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
        if (story && !shown && firstTime !== undefined && next >= firstTime) {
          shown = true;
          holding = now + HOLD;
          film?.pause();
          setHeld(true);
          next = firstTime;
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
  }, [until, story, firstTime, onVideo, offset, start]);
  useEffect(() => {
    if (until !== undefined && t >= until) setPlaying(null);
  }, [t, until]);

  // Only the latest question's answer is kept.
  useEffect(() => {
    setAnswer(null);
    setError(null);
    if (!first || !(second || shot)) return;
    let stale = false;
    getMoment(clip.id, { first: first.track, kick: first.t, second: second?.track, arrive: second?.t })
      .then((a) => !stale && setAnswer(a))
      .catch((e) => !stale && setError(e.message));
    return () => {
      stale = true;
    };
  }, [clip.id, first, second, shot]);

  // A paused moment: the shapes, or who the player on the ball could find. It waits for the slider to rest.
  const paused = !playing;
  const holder = asked === "free" ? first : null;
  const moment = holder ? holder.t : t;
  useEffect(() => {
    setFreeze(null);
    if (!asked || !paused || (asked === "free" && !holder)) return;
    let stale = false;
    const wait = setTimeout(() => {
      getFreeze(clip.id, moment, holder?.track)
        .then((f) => !stale && setFreeze(f))
        .catch((e) => !stale && setMissed(e.message));
    }, 150);
    return () => {
      stale = true;
      clearTimeout(wait);
    };
  }, [clip.id, asked, paused, holder, moment]);

  useEffect(() => {
    let stale = false;
    getMarks(clip.id).then((m) => !stale && setMarks(m)).catch(() => undefined);
    return () => {
      stale = true;
    };
  }, [clip.id]);

  async function change(ask: () => Promise<VideoMarks>) {
    setSaving(true);
    setMissed(null);
    try {
      setMarks(await ask());
    } catch (e) {
      setMissed(e instanceof Error ? e.message : "That did not work. Try again.");
    }
    setSaving(false);
  }
  const saved = answer && marks?.marks.find((m) => m.mine && m.first === answer.first && m.second === answer.second
    && m.kick === answer.kick && m.arrive === (answer.second === null ? null : answer.arrive));
  const keep = (wasRight: boolean | null) => answer && change(() => keepMark(clip.id, {
    first: answer.first, second: answer.second, kick: answer.kick, arrive: answer.arrive, wasRight }));

  // Who owns the space, for this whole part at once, so it moves with the players.
  useEffect(() => {
    if (!owners || space) return;
    let stale = false;
    getSpace(clip.id, start, end - start).then((s) => !stale && setSpace(s)).catch((e) => {
      if (stale) return;
      setOwners(false);
      setMissed(e.message);
    });
    return () => {
      stale = true;
    };
  }, [clip.id, owners, space, start, end]);
  const grid = owners && space ? space.frames[Math.round(t / space.step) - space.first] ?? null : null;
  const field = useMemo(() => (owners && space ? ownersAt(space, t) : null), [owners, space, t]);

  const go = (v: number) => {
    setPlaying(null);
    setChoices([]);
    seek(v);
  };

  function choose(track: ReplayTrack) {
    setChoices([]);
    setMissed(null);
    const p = at(track, t, step);
    if (!p || done) return;
    const spot = { t, track: track.track, team: track.team, x: p[0], y: p[1] };
    if (!first) {
      setFirst(spot);
    } else if (Math.abs(t - first.t) < step / 2) {
      // Still the same moment: a different player is a change of mind, the same one is a double click.
      if (track.track !== first.track) setFirst(spot);
      else return setMissed("Got it. Now move on to the moment the ball goes to someone, or the run ends.");
    } else {
      // Marked backwards is fine: the earlier one is the start.
      if (t < first.t) {
        setFirst(spot);
        setSecond(first);
      } else setSecond(spot);
      setAsked(null);
    }
    setSpotlight(undefined);
    const ball = clip.ball?.path.reduce<[number, number, number] | null>(
      (best, b) => (Math.abs(b[0] - t) <= 0.2 && (!best || Math.abs(b[0] - t) < Math.abs(best[0] - t)) ? b : best), null);
    const far = ball ? Math.hypot(ball[1] - p[0], ball[2] - p[1]) : 0;
    if (far > BALL_FAR_M) setMissed(`The ball looked about ${Math.round(far)} m from this player. If that was not who you meant, press Undo.`);
  }

  function pick(tracks: ReplayTrack[]) {
    if (done) return;
    if (onVideo && onScreen !== null && Math.abs(onScreen - t) > 0.1) return; // the picture is still loading
    setPlaying(null);
    if (!tracks.length) return setMissed("Nobody is there. Click a player, or move a little and try again.");
    if (tracks.length > 1) {
      setMissed(null);
      // Two tracks on one body, where one hands over to the other: the one that goes on is meant.
      const [a, b] = tracks.map((r) => at(r, t, step));
      if (a && b && tracks[0].team === tracks[1].team && Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.5) {
        const ends = tracks.map((r) => r.start + r.xy.length);
        return choose(tracks[ends[1] > ends[0] ? 1 : 0]);
      }
      return setChoices(tracks);
    }
    choose(tracks[0]);
  }

  function mark(e: React.MouseEvent<SVGSVGElement>) {
    const matrix = svg.current?.getScreenCTM();
    if (!matrix) return;
    const c = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse());
    const near = replay.tracks.flatMap((track) => {
      const p = at(track, t, step);
      const far = p ? Math.hypot(p[0] - c.x / M, p[1] - c.y / M) : Infinity;
      return far <= NEAR_M ? [{ track, far }] : [];
    }).sort((a, b) => a.far - b.far);
    pick(near.filter((n) => n.far <= near[0].far + 0.6).slice(0, 2).map((n) => n.track));
  }

  function undo() {
    setPlaying(null);
    setMissed(null);
    if (choices.length) return setChoices([]);
    if (asked === "free") return setAsked(null);
    if (shot) return setShot(false);
    if (second) {
      setSecond(null);
      if (first) seek(first.t);
      return;
    }
    setFirst(null);
  }

  /** Put a saved moment back on the pitch, as if it had just been marked. */
  function open(m: VideoMark) {
    const spot = (track: number, when: number): Spot | null => {
      const r = replay.tracks.find((x) => x.track === track);
      const p = r ? at(r, when, step) : null;
      return r && p ? { t: when, track, team: r.team, x: p[0], y: p[1] } : null;
    };
    const from = spot(m.first, m.kick);
    const to = m.second !== null && m.arrive !== null ? spot(m.second, m.arrive) : null;
    if (!from || (m.second !== null && !to)) return setMissed("That player was not followed at this moment any more.");
    again();
    setFirst(from);
    setSecond(to);
    setShot(m.second === null);
    seek(m.kick);
  }

  function again() {
    setPlaying(null);
    setFirst(null);
    setSecond(null);
    setShot(false);
    setAsked(null);
    setChoices([]);
    setMissed(null);
  }

  const play = (from: number, to: number, story: boolean) => {
    seek(from);
    setPlaying({ until: Math.min(end, to), story });
  };
  const last = second?.t ?? first?.t ?? t;
  const toggle = () => {
    if (playing) return setPlaying(null);
    setChoices([]);
    if (done && first) play(Math.max(start, first.t - LEAD), last + TAIL, true);
    else play(t >= end ? start : t, end, false);
  };

  function keys(e: React.KeyboardEvent) {
    if (e.target instanceof HTMLElement && ["INPUT", "SELECT", "BUTTON", "A"].includes(e.target.tagName)) return;
    if (e.key === " ") toggle();
    else if (e.key === "ArrowLeft") go(t - step);
    else if (e.key === "ArrowRight") go(t + step);
    else if (e.key === "Backspace") undo();
    else return;
    e.preventDefault();
  }

  const names = useMemo(
    () => new Map(clip.players.map((p) => [p.track, p.name?.fullName ?? null])),
    [clip.players],
  );
  const who = (track: number) => names.get(track) ?? null;
  const ball = clip.ball?.path.findLast((p) => p[0] <= t + 0.01);
  const seen = ball && t - ball[0] <= 0.4 ? ball : null;
  const drawn = answer ?? null;
  const say = drawn ? verdictOf(drawn) : null;
  const danger = say?.tone === "danger";
  const pressure = drawn?.pressure ?? null;
  // Who outran whom explains an opening. On a safe pass it explains nothing, so it is not drawn.
  const pace = danger ? drawn?.pace ?? null : null;

  const overlay = useMemo<Overlay>(() => {
    const spot = (n: number, when: number) => {
      const track = replay.tracks.find((r) => r.track === n);
      return track ? at(track, when, step) : null;
    };
    const trail = (n: number) => {
      const track = replay.tracks.find((r) => r.track === n);
      const points: [number, number][] = [];
      if (track && first && second) {
        for (let s = first.t; s <= Math.min(t, second.t + TAIL) + 1e-6; s += step) {
          const p = at(track, s, step);
          if (p) points.push(p);
        }
      }
      return track && points.length > 1 ? [{ track: n, team: track.team, points }] : [];
    };
    const list = freeze?.holder ? freeze.options : first && Math.abs(t - first.t) < 0.3 ? answer?.options ?? [] : [];
    const from = first ? ([first.x, first.y] as [number, number]) : null;
    const best = answer?.kind === "shot" ? undefined : list.find((o) => better(o, freeze?.danger ?? answer?.before ?? 0, answer?.after ?? 0) && o.track !== second?.track);
    const lanes = from && Math.abs(t - first!.t) < 0.3
      ? list.flatMap((o, k) => {
          const to = spot(o.track, first!.t);
          return to && o.track !== second?.track ? [{ key: String(o.track), from, to, on: o.on, best: o === best, label: o.offside ? "Offside?" : k < 3 && o.on ? percent(o.chance) : undefined }] : [];
        })
      : [];
    return {
      key: [pressure?.track, pace?.defender].filter((n): n is number => n !== undefined),
      trails: [second?.track, pace?.defender].flatMap((n) => (n === undefined ? [] : trail(n))),
      lanes,
      shapes: asked === "shapes" && freeze && Math.abs(freeze.t - t) < 0.05
        ? freeze.teams.map((s) => {
            const [a, b] = s.gap ? s.gap.between.map((n) => spot(n, freeze.t)) : [null, null];
            return {
              team: s.team, outline: s.outline, label: `${s.width.toFixed(0)} m wide, ${s.depth.toFixed(0)} m deep`,
              gap: s.gap && a && b ? { from: a, to: b, metres: s.gap.metres } : undefined,
            };
          })
        : [],
    };
  }, [replay.tracks, step, t, first, second, answer, freeze, asked, pressure?.track, pace?.defender]);

  const instruction = choices.length
    ? "Two players are standing together. Which one did you mean?"
    : !first
      ? "Pause on any moment and click the player with the ball."
      : !done
        ? "Now move on and click who has the ball next. A teammate is a pass, the same player is a run, an opponent is a lost ball."
        : "Play it back, or mark another moment.";
  const caption = !drawn || !say || !first ? null
    : held || Math.abs(t - first.t) < 0.05 ? (danger && pressure ? pressureWords(pressure) : drawn.kind === "shot" ? say.title : null)
      : t >= last - 0.05 ? say.title : null;
  const special = new Set([first?.track, second?.track, ...overlay.key]);
  const red = (team: number) => team === (first?.team ?? 0);
  const colours = useMemo(() => teamColours(replay.kits, first?.team ?? 0), [replay.kits, first?.team]);
  const sprints = (movement?.sprints ?? []).filter((s) => s.start >= start && s.start < end - 1);

  return (
    <div onKeyDown={keys} tabIndex={-1} className="outline-none">
      <p className="mb-3 text-base text-slate-200" aria-live="polite">{instruction}</p>
      {choices.length ? (
        <div className="mb-3 flex flex-wrap gap-2">
          {choices.map((c, k) => (
            <Button key={c.track} size="sm" onClick={() => choose(c)}>
              Number {k + 1}{who(c.track) || first || c.role === "keeper" ? ": " : ""}{who(c.track) ?? (first ? (red(c.team) ? "their team" : "the other team") : c.role === "keeper" ? "the goalkeeper" : "")}
            </Button>
          ))}
        </div>
      ) : null}
      {missed ? <p role="alert" className="mb-3 text-sm text-amber-200">{missed}</p> : null}
      {onVideo && replay.view ? (
        <div className="mb-3">
          <VideoStage
            src={videoFileUrl(clip.id)} view={replay.view} tracks={replay.tracks} step={step} t={onScreen ?? t} videoRef={video}
            first={first} second={second} overlay={overlay} spotlight={spotlight}
            speeds={pace ? [{ track: pace.track, top: pace.kmh }, { track: pace.defender, top: pace.defenderKmh }] : []}
            presser={pressure && (danger || drawn?.kind === "shot") ? pressure : undefined}
            choices={choices.map((c) => c.track)} colours={colours} caption={caption} tone={say?.tone ?? "calm"}
            whole={whole || (asked === "shapes" && paused)} onPick={done ? undefined : pick} onFail={() => setBroken(true)}
            label={(track) => who(track.track) ?? (!first ? "Has the ball" : track.track === first.track ? "Ran with it" : track.team === first.team ? "Got the pass" : "Won the ball")}
          />
          {CREDIT[clip.source] ? <p className="mt-1 text-xs text-slate-500">{CREDIT[clip.source]}</p> : null}
        </div>
      ) : clip.hasVideo ? (
        <p className="mb-3 text-sm text-slate-400">This browser cannot play the video, so here is the drawn pitch.</p>
      ) : null}

      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={toggle}>{playing ? "Pause" : done ? "Play it back" : "Play"}</Button>
        <Button size="sm" onClick={() => go(t - step)} aria-label="Back a fifth of a second">−</Button>
        <Button size="sm" onClick={() => go(t + step)} aria-label="Forward a fifth of a second">+</Button>
        {onVideo && asked !== "shapes" ? (
          <Button size="sm" aria-pressed={whole} onClick={() => setWhole((v) => !v)}>{whole ? "Follow the play" : "Whole pitch"}</Button>
        ) : null}
        <div className="relative min-w-40 flex-1">
          <input
            type="range" min={start} max={end} step={step} value={t}
            onChange={(e) => go(Number(e.target.value))}
            className="block w-full accent-brand-400" aria-label="Time in the clip"
          />
          {[first, second].map((spot, k) => spot ? (
            <span key={k} aria-hidden className="pointer-events-none absolute -top-2 h-2 w-1 bg-brand-500" style={{ insetInlineStart: `${((spot.t - start) / (end - start)) * 100}%` }} />
          ) : null)}
        </div>
        <span className="w-16 text-end text-sm tabular-nums text-slate-400">{t.toFixed(1)} s</span>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {first && !done ? (
          <>
            <Button size="sm" onClick={() => { setAsked(null); setShot(true); seek(first.t); }}>It was a shot</Button>
            <Button size="sm" aria-pressed={asked === "free"} onClick={() => { setAsked(asked === "free" ? null : "free"); seek(first.t); setPlaying(null); }}>Who was free?</Button>
          </>
        ) : null}
        {!first ? (
          <Button size="sm" aria-pressed={asked === "shapes"} onClick={() => { setPlaying(null); setAsked(asked === "shapes" ? null : "shapes"); }}>
            {asked === "shapes" ? "Hide team shapes" : "Team shapes"}
          </Button>
        ) : null}
        {first || choices.length ? <Button size="sm" onClick={undo}>Undo</Button> : null}
        {done ? <Button size="sm" onClick={again}>Mark another moment</Button> : null}
      </div>

      {error ? <p role="alert" className="mt-3 text-sm text-amber-200">{error}</p> : null}
      {asked === "shapes" && freeze ? <Shapes freeze={freeze} colours={colours} /> : null}
      {asked === "free" && freeze ? <Options title="Who was free?" options={freeze.options} now={freeze.danger ?? 0} after={0} who={who} /> : null}
      {answer ? (
        <>
          <Answer answer={answer} who={who} grade={replay.grade} />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-sm text-slate-300">Was this right?</span>
            <Button size="sm" disabled={saving} variant={saved?.wasRight === true ? "primary" : "default"} aria-pressed={saved?.wasRight === true} onClick={() => keep(true)}>Yes</Button>
            <Button size="sm" disabled={saving} variant={saved?.wasRight === false ? "primary" : "default"} aria-pressed={saved?.wasRight === false} onClick={() => keep(false)}>No</Button>
            {saved ? null : <Button size="sm" variant="primary" disabled={saving} onClick={() => keep(null)}>Save this moment</Button>}
            <span role="status" className="text-sm text-slate-400">{saved ? (saved.wasRight === false ? "Saved. It will not count in the totals." : "Saved.") : ""}</span>
          </div>
        </>
      ) : done && !error ? <Skeleton className="mt-4 h-32" /> : null}

      <div className="mt-5">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <Chip active={solid} onClick={() => setSolid(true)}>3D replay</Chip>
          <Chip active={!solid} onClick={() => setSolid(false)}>Flat pitch</Chip>
          <Button size="sm" aria-pressed={owners} onClick={() => setOwners((v) => !v)}>{owners ? "Hide the space" : "Who owns the space?"}</Button>
          <span className="ms-auto text-sm text-slate-300">
            <span className="me-1.5 inline-block h-2.5 w-2.5 rounded-full" style={{ background: colours(first?.team ?? 0) }} />
            {first ? "Team on the ball" : "Team A"}
            <span className="me-1.5 ms-4 inline-block h-2.5 w-2.5 rounded-full" style={{ background: colours(1 - (first?.team ?? 0)) }} />
            {first ? "Other team" : "Team B"}
          </span>
        </div>
        {solid ? (
          <Moment3D
            tracks={replay.tracks} step={step} t={t} length={clip.pitchLength} width={clip.pitchWidth}
            first={first} second={second} overlay={overlay} attacksRight={answer?.attacksRight ?? freeze?.attacksRight ?? null}
            offsideLine={answer?.offsideLine ?? freeze?.offsideLine ?? null} spotlight={spotlight} kits={replay.kits} space={field} colours={colours}
            onPick={done ? undefined : pick} onFail={() => setSolid(false)}
          />
        ) : (
          <div className="relative">
          {field ? <OwnersField field={field} length={clip.pitchLength} width={clip.pitchWidth} colours={colours} /> : null}
          <svg
            ref={svg}
            viewBox={`0 0 ${W} ${H}`}
            className={cx("relative block w-full touch-manipulation", !done && "cursor-crosshair")}
            role="img"
            aria-label="Pitch replay. Click the player on the ball, then whoever has it next."
            onClick={mark}
          >
            <rect x={0} y={0} width={W} height={H} fill="#131315" fillOpacity={field ? 0 : 1} />
            <PitchLines W={W} H={H} m={M} colour={field ? "rgba(255,255,255,0.3)" : undefined} />
            {overlay.shapes.map((s) => (
              <polygon key={s.team} points={s.outline.map((p) => `${p[0] * M},${p[1] * M}`).join(" ")} fill={colours(s.team)} fillOpacity={0.12} stroke={colours(s.team)} strokeWidth={2} />
            ))}
            {overlay.lanes.map((l) => (
              <line key={l.key} x1={l.from[0] * M} y1={l.from[1] * M} x2={l.to[0] * M} y2={l.to[1] * M} stroke={l.best ? ATTACK : "#ffffff"} strokeOpacity={l.best ? 1 : l.on ? 0.6 : 0.2} strokeWidth={l.best ? 4 : 2} strokeDasharray={l.on ? undefined : "3 6"} />
            ))}
            {first && second ? (
              <line x1={first.x * M} y1={first.y * M} x2={second.x * M} y2={second.y * M} stroke="#ffffff" strokeWidth={2} strokeDasharray="6 5" />
            ) : null}
            {overlay.trails.map((l) => (
              <polyline key={l.track} points={l.points.map((p) => `${p[0] * M},${p[1] * M}`).join(" ")} fill="none" stroke={colours(l.team)} strokeWidth={4} strokeOpacity={0.8} />
            ))}
            {replay.tracks.map((track) => {
              const p = at(track, t, step);
              if (!p) return null;
              const on = special.has(track.track);
              return (
                <circle
                  key={track.track} cx={p[0] * M} cy={p[1] * M} r={on ? 9 : 7} fill={colours(track.team)}
                  fillOpacity={!on && answer ? 0.45 : 0.95} stroke={on || track.role === "keeper" ? "#ffffff" : "#151517"}
                  strokeWidth={on ? 3 : track.role === "keeper" ? 2 : 1} strokeDasharray={track.role === "keeper" && !on ? "3 2" : undefined}
                >
                  <title>{[who(track.track), track.role === "keeper" && "Goalkeeper"].filter(Boolean).join(", ") || "Player"}</title>
                </circle>
              );
            })}
            {seen ? <circle cx={seen[1] * M} cy={seen[2] * M} r={5} fill="none" stroke="#ffffff" strokeWidth={1.5} strokeDasharray="2 2" pointerEvents="none" /> : null}
            {[first, second].map((spot, k) =>
              spot ? (
                <g key={k} pointerEvents="none">
                  <circle cx={spot.x * M} cy={spot.y * M} r={11} fill="none" stroke="#ffffff" strokeWidth={2} />
                  <text x={spot.x * M} y={spot.y * M - 15} textAnchor="middle" fontSize={13} fontWeight={700} fill="#ffffff">{k + 1}</text>
                </g>
              ) : null,
            )}
          </svg>
          </div>
        )}
        {clip.ball && !solid ? (
          <p className="mt-2 text-xs text-slate-500">
            The small dashed ring is where the computer thinks the ball is. It is right about two times in three, so go by the players.
          </p>
        ) : null}
      </div>

      {owners && space ? <Owners space={space} grid={grid} colours={colours} clip={clip} first={first?.team ?? 0} known={!!first} /> : null}

      {marks?.marks.length ? (
        <Saved
          marks={marks} start={start} end={end} who={who} busy={saving}
          team={(track) => replay.tracks.find((r) => r.track === track)?.team ?? 0} colours={colours}
          onOpen={open} onRemove={(m) => change(() => removeMark(clip.id, m.id))}
          onShow={(track) => { again(); setSpotlight(track); }}
        />
      ) : null}

      {sprints.length ? (
        <div className="mt-5">
          <h3 className="mb-2 text-base font-semibold text-slate-100">Sprints found for you</h3>
          <div className="flex flex-wrap gap-2">
            {sprints.map((s) => (
              <Button
                key={`${s.track}-${s.start}`} size="sm"
                onClick={() => {
                  again();
                  setSpotlight(s.track);
                  play(Math.max(start, s.start - 1), s.t + 1.5, false);
                }}
              >
                {clock(s.start)} · {who(s.track) ?? `Team ${s.team ? "B" : "A"}`} · {Math.round(s.kmh)} km/h
              </Button>
            ))}
          </div>
          {movement ? (
            <p className="mt-2 text-xs text-slate-500">
              No clicking needed. {movement.sprintsReal} of the {movement.sprintsChecked} sprints we checked were real ones.
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

const clock = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const percent = (v: number) => (v < 0.01 ? "under 1%" : `${Math.round(v * 100)}%`);
const better = (o: PassOption, now: number, after: number) => o.on && o.danger >= Math.max(now, after) + BETTER;

const pressureWords = (p: NonNullable<VideoMoment["pressure"]>) =>
  Math.abs(p.metres - FREE_M) < CLOSE_M ? "Only light pressure" : p.free ? "Nobody closed them down" : "Under pressure";
const paceWords = (p: NonNullable<VideoMoment["pace"]>) =>
  Math.abs(p.kmh - p.defenderKmh - FASTER_KMH) < CLOSE_KMH
    ? "A close race"
    : p.faster ? "The defender could not keep up" : "The defender had the pace";

/** The verdict in words. Only an opening, or a ball lost where it hurts, is told as one. */
function verdictOf(a: VideoMoment): { title: string; text: string; tone: "danger" | "calm" } {
  const thing = a.kind === "carry" ? "run" : "pass";
  if (a.kind === "shot") {
    if (!a.shot) return { title: "Not sure", text: "Too few players were followed at this moment to judge the shot.", tone: "calm" };
    const good = a.shot.xg >= 0.2;
    return {
      title: good ? "A big chance" : a.shot.xg >= 0.08 ? "A fair chance" : "A hard chance",
      text: a.shot.xg < 0.015 ? "Shots like this almost never go in." : `Shots like this go in about ${Math.round(a.shot.xg * 100)} times in 100.`, tone: good ? "danger" : "calm",
    };
  }
  if (a.verdict === null) {
    return a.after === null
      ? { title: "Not sure", text: "Not enough players were followed here to judge it. The measurements we do have are below.", tone: "calm" }
      : { title: "Too close to call", text: "A slightly different click would change the answer, so here are the measurements without a verdict.", tone: "calm" };
  }
  if (a.kind === "lost") {
    return a.verdict === "exposed"
      ? { title: "Lost in a dangerous place", text: "The other team won it close enough to hurt them straight away.", tone: "danger" }
      : { title: "Lost in a safe place", text: "They gave it away, but far enough from their goal to recover.", tone: "calm" };
  }
  return {
    opened: { title: "This opened them up", text: `The ${thing} took them into a dangerous place.`, tone: "danger" as const },
    threat: { title: "Still dangerous", text: `They were already close to goal, and the ${thing} kept them there.`, tone: "danger" as const },
    forward: { title: "A step forward, nothing broke", text: `The ${thing} gained ground, but not into a dangerous place.`, tone: "calm" as const },
    calm: { title: "Nothing broke here", text: thing === "pass" ? "A safe pass. The other team was not opened up." : "A safe run. The other team was not opened up.", tone: "calm" as const },
    exposed: { title: "", text: "", tone: "calm" as const },
  }[a.verdict];
}

const box = "bg-slate-900 p-4";
const small = "text-xs font-medium uppercase tracking-wide text-slate-400";

function Answer({ answer, who, grade }: { answer: VideoMoment; who: (track: number) => string | null; grade: VideoReplay["grade"] }) {
  const { pressure, pace, shot } = answer;
  const say = verdictOf(answer);
  const danger = say.tone === "danger";
  const facts = [
    answer.metres !== null && answer.kind !== "lost" ? `${answer.metres.toFixed(0)} m ${way(answer)}` : null,
    pressure ? `nearest opponent ${pressure.metres.toFixed(1)} m away at the start` : null,
    shot ? `${shot.metres.toFixed(0)} m from goal` : null,
    shot ? `${shot.inTheWay === 0 ? "no defenders" : shot.inTheWay === 1 ? "1 defender" : `${shot.inTheWay} defenders`} in the way` : null,
    answer.won !== null ? `${answer.won.toFixed(0)} m from their own goal` : null,
    answer.behindBall !== null ? `${answer.behindBall} of the players we followed were behind the ball` : null,
  ].filter(Boolean);
  return (
    <div className="mt-4">
      <div className={cx("border-s-4 bg-slate-900 p-4 sm:p-5", danger ? "border-brand-500" : "border-slate-400")}>
        <div className="grid items-center gap-4 lg:grid-cols-[3fr_2fr]">
          <div>
            <div className="text-3xl font-bold text-slate-100">{say.title}</div>
            <p className="mt-1 text-base text-slate-300">{say.text}</p>
            {facts.length ? <p className="mt-2 text-sm text-slate-400">{facts.join(" · ")}</p> : null}
          </div>
          {shot ? <Meter rows={[["Chance of a goal", shot.xg]]} danger={danger} /> : answer.after !== null ? (
            <Meter
              title="Chance of a shot in the next 10 seconds" danger={danger}
              rows={answer.kind === "lost" ? [["For the team that won it", answer.after]] : [["Before", answer.before ?? 0], ["After", answer.after]]}
            />
          ) : null}
        </div>
      </div>
      {danger && answer.kind !== "shot" && (pressure || pace) ? (
        <div className="mt-3 grid gap-3 xl:grid-cols-2">
          {pressure ? (
            <div className={box}>
              <div className={small}>Pressure on the ball</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">{pressureWords(pressure)}</div>
              <p className="mt-1 text-sm text-slate-300">
                The nearest defender{who(pressure.track) ? <>, <bdi>{who(pressure.track)}</bdi>,</> : null} was <b>{pressure.metres.toFixed(1)} m</b> away at the start.
              </p>
            </div>
          ) : null}
          {pace ? (
            <div className={box}>
              <div className={small}>The run</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">{paceWords(pace)}</div>
              <SpeedBars rows={[[who(pace.track) ?? "Receiver", pace.kmh], [who(pace.defender) ?? "Defender", pace.defenderKmh]]} />
              <p className="mt-2 text-sm text-slate-300">
                Top speed during the pass. They were {pace.metresApart.toFixed(1)} m apart at the start.
              </p>
            </div>
          ) : null}
        </div>
      ) : null}
      {answer.options.length ? (
        <Options
          title={answer.kind === "shot" ? "Could they have passed?" : "What else was on?"} who={who} after={shot ? shot.xg : answer.kind === "lost" ? 0 : answer.after ?? 0}
          options={answer.options.filter((o) => o.track !== answer.second)} now={answer.before ?? 0} shot={answer.kind === "shot"}
        />
      ) : null}
      {shot ? (
        <p className="mt-3 text-xs text-slate-500">Worked out from the distance, the angle and who stood in the way. How well it was struck is not known.</p>
      ) : <p className="mt-3 text-xs text-slate-500">
        Checked with {grade.clicks} rough clicks on {grade.actions} real passes and lost balls: the verdict matched the hand-drawn players {percent(grade.verdictRight)} of
        the time, and {grade.calmCalledDangerous} of the {grade.calmClicks} on safe ones were called dangerous. In 20 matches,
        a shot followed {percent(grade.shotAfterOpened)} of the passes that opened a team up and {percent(grade.shotAfterCalm)} of the safe ones.
      </p>}
    </div>
  );
}

function way(a: VideoMoment): string {
  const [f, m] = [a.forward ?? 0, a.metres ?? 0];
  return m < 2 ? "" : f > m * 0.5 ? "forward" : f < -m * 0.5 ? "back" : "across";
}

/** Chances on one scale, so a small one looks small. */
function Meter({ title, rows, danger }: { title?: string; rows: [string, number][]; danger: boolean }) {
  const top = 0.5;
  return (
    <div>
      {title ? <div className={cx(small, "mb-2")}>{title}</div> : null}
      <div className="flex flex-col gap-2">
        {rows.map(([name, v], k) => (
          <div key={name} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-2 text-sm">
            <span className="text-slate-300">{name}</span>
            <div className="h-3 bg-slate-800" aria-hidden>
              <div className={cx("h-3", danger && k === rows.length - 1 ? "bg-brand-500" : "bg-slate-300")} style={{ width: `${Math.max(1, Math.min(1, v / top) * 100)}%` }} />
            </div>
            <span className="min-w-16 whitespace-nowrap text-end text-lg font-semibold tabular-nums text-slate-100">{percent(v)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** The passes that were on, best first, and whether one would have been better. */
function Options({ title, options, now, after, who, shot = false }: {
  title: string;
  options: PassOption[];
  now: number;
  after: number;
  who: (track: number) => string | null;
  shot?: boolean;
}) {
  const on = options.filter((o) => o.on);
  const offside = options.filter((o) => o.offside).length;
  // A chance of a goal and a chance of a shot are not the same thing, so a shot gets no comparison.
  const best = shot ? undefined : on.find((o) => better(o, now, after));
  if (!options.length) return <p className="mt-4 text-sm text-slate-300">Not enough players were followed here to say who was free.</p>;
  return (
    <div className={cx(box, "mt-3")}>
      <div className={small}>{title}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-100">
        {shot ? `${on.length} ${on.length === 1 ? "pass was" : "passes were"} on` : best ? "A more dangerous pass was on" : on.length ? "No more dangerous pass was on" : "Nobody was free"}
      </div>
      {on.length ? (
        <ul className="mt-3 grid gap-2 sm:grid-cols-3">
          {on.slice(0, 3).map((o) => (
            <li key={o.track} className={cx("border-s-2 ps-3 text-sm text-slate-300", o === best ? "border-brand-500" : "border-slate-600")}>
              <div className="text-base font-semibold text-slate-100"><bdi>{who(o.track) ?? `Teammate ${o.metres.toFixed(0)} m away`}</bdi></div>
              <div>{percent(o.chance)} likely to arrive</div>
              <div>{percent(o.danger)} chance of a shot from there</div>
              <div>{o.space.toFixed(0)} m from the nearest defender</div>
            </li>
          ))}
        </ul>
      ) : null}
      {offside ? (
        <p className="mt-3 text-sm text-slate-300">{offside === 1 ? "One teammate" : `${offside} teammates`} looked offside, so a pass to them is not counted.</p>
      ) : null}
    </div>
  );
}

const KIND = { pass: "Pass", carry: "Run", lost: "Lost ball", shot: "Shot" } as const;
const VERDICT = { opened: "opened them up", threat: "still dangerous", forward: "moved forward", calm: "nothing opened", exposed: "lost where it hurts" } as const;

/** The moments kept from this clip, and what they add up to for each player. */
function Saved({ marks, start, end, who, team, colours, busy, onOpen, onRemove, onShow }: {
  marks: VideoMarks;
  start: number;
  end: number;
  who: (track: number) => string | null;
  team: (track: number) => number;
  colours: (team: number) => string;
  busy: boolean;
  onOpen: (mark: VideoMark) => void;
  onRemove: (mark: VideoMark) => void;
  onShow: (track: number) => void;
}) {
  const coach = useAuth().user?.role === "coach";
  const [keeping, setKeeping] = useState<string | null>(null);
  const here = marks.marks.filter((m) => m.kick >= start && m.kick < end);
  const judged = marks.marks.filter((m) => m.wasRight !== null);
  const right = judged.filter((m) => m.wasRight).length;
  const more = marks.marks.length - here.length;
  // Nobody named yet: number them in the order they were saved, the same in the list and the table.
  const unnamed = [...new Set(marks.marks.map((m) => m.first).concat(marks.totals.map((r) => r.track)))].filter((k) => !who(k));
  const name = (track: number) => who(track) ?? `Player ${unnamed.indexOf(track) + 1}`;
  const none = (v: number, text: string) => (v ? text : "–");
  return (
    <div className="mt-6">
      <h3 className="mb-2 text-base font-semibold text-slate-100">Saved moments</h3>
      <ul className="grid gap-2 lg:grid-cols-2">
        {here.map((m) => (
          <li key={m.id} className={cx(box, "flex flex-wrap items-center gap-3 border-s-4 py-2")} style={{ borderInlineStartColor: colours(team(m.first)) }}>
            <span className="min-w-0 flex-1 basis-40 text-sm text-slate-200">
              <b className="tabular-nums">{clock(m.kick)}</b> {KIND[m.kind]}, <bdi>{name(m.first)}</bdi>
              <span className="block text-slate-400">
                {m.kind === "shot" ? (m.xg === null ? "not sure" : `chance of a goal ${percent(m.xg)}`) : m.verdict ? VERDICT[m.verdict] : "not sure"}
                {m.wasRight === false ? " · marked wrong" : m.wasRight ? " · marked right" : ""}{m.mine ? "" : " · saved by a colleague"}
              </span>
            </span>
            <Button size="sm" onClick={() => onOpen(m)} aria-label={`Watch the moment at ${clock(m.kick)}`}>Watch</Button>
            {coach ? <Button size="sm" aria-pressed={keeping === m.id} onClick={() => setKeeping(keeping === m.id ? null : m.id)} aria-label={`Keep the moment at ${clock(m.kick)} for an opponent`}>For an opponent</Button> : null}
            {m.mine ? <Button size="sm" disabled={busy} onClick={() => onRemove(m)} aria-label={`Remove the moment at ${clock(m.kick)}`}>Remove</Button> : null}
          </li>
        ))}
      </ul>
      {keeping && here.some((m) => m.id === keeping) ? <KeepForOpponent key={keeping} markId={keeping} onClose={() => setKeeping(null)} /> : null}
      {more ? <p className="mt-2 text-sm text-slate-400">{more} more in other parts of this video.</p> : null}
      {marks.totals.length ? (
        <div className="mt-4">
          <Table>
            <thead>
              <tr>{["Player", "Passes", "Opened them up", "Runs", "Metres forward", "Balls lost", "Shots", "xG", "xA", "Threat added"].map((h) => <Th key={h}>{h.startsWith("x") ? <span className="normal-case">{h}</span> : h}</Th>)}</tr>
            </thead>
            <tbody>
              {marks.totals.map((r) => (
                <tr key={r.track}>
                  <Td>
                    <button type="button" className="flex items-center gap-2 whitespace-nowrap text-start underline decoration-slate-600 underline-offset-4 hover:decoration-brand-500" onClick={() => onShow(r.track)}>
                      <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: colours(team(r.track)) }} />
                      <bdi>{name(r.track)}</bdi><span className="sr-only">, show on the pitch</span>
                    </button>
                  </Td>
                  <Td>{none(r.passes, String(r.passes))}</Td>
                  <Td>{none(r.opened, String(r.opened))}</Td>
                  <Td>{none(r.runs, String(r.runs))}</Td>
                  <Td>{none(r.passes + r.runs, String(Math.round(r.forwardM)))}</Td>
                  <Td>{none(r.lost, String(r.lost))}</Td>
                  <Td>{none(r.shots, String(r.shots))}</Td>
                  <Td>{none(r.shots, r.xg.toFixed(2))}</Td>
                  <Td>{none(r.xa, r.xa.toFixed(2))}</Td>
                  <Td>{none(r.dangerAdded, `${r.dangerAdded >= 0 ? "+" : "−"}${Math.abs(r.dangerAdded * 100).toFixed(1)}`)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <p className="mt-2 text-xs text-slate-500">
            Only the moments saved here, not the whole match. Press a player to see them on the pitch. xA is the xG of a shot that came within 10 seconds of their pass.
            Threat added is how many points their passes and runs moved the chance of a shot. {judged.length ? `You and your colleagues called ${right} of ${judged.length} answers right. ` : ""}Wrong ones are left out.
          </p>
        </div>
      ) : null}
    </div>
  );
}

/** How much of the pitch each team would reach first, and of the third where it hurts the other. */
function Owners({ space, grid, colours, clip, first, known }: {
  space: VideoSpace;
  grid: string | null;
  colours: (team: number) => string;
  clip: VideoDetail;
  first: number;
  known: boolean;
}) {
  if (!grid) return <p className="mt-4 text-sm text-slate-300">One of the teams is not in view at this moment.</p>;
  const cells = [...grid].map((d, k) => ({ team: parseInt(d, 36) >= 18 ? 0 : 1, x: ((k % space.cols) + 0.5) / space.cols }));
  const share = (team: number, of = cells) => Math.round((100 * of.filter((c) => c.team === team).length) / Math.max(1, of.length));
  return (
    <div className="mt-4">
      <div className="grid gap-3 lg:grid-cols-2">
        {[first, 1 - first].map((team, k) => {
          const goal = clip.teams.find((s) => s.team === 1 - team)?.ownGoalX;
          const last = goal === undefined || goal === null ? null : cells.filter((c) => (goal > clip.pitchLength / 2 ? c.x > 2 / 3 : c.x < 1 / 3));
          return (
            <div key={team} className={cx(box, "border-s-4")} style={{ borderInlineStartColor: colours(team) }}>
              <div className={small}>{known ? (k ? "Other team" : "Team on the ball") : `Team ${team ? "B" : "A"}`}</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">First to {share(team)}% of the pitch</div>
              {last ? <p className="mt-1 text-sm text-slate-300">And to {share(team, last)}% of the third in front of the goal they attack.</p> : null}
            </div>
          );
        })}
      </div>
      <p className="mt-2 text-xs text-slate-500">
        From where everybody is and how they are already running. On {space.passes} real passes and lost balls, the team that owned the spot got the ball {percent(space.ownerGotIt)} of
        the time. Picking the closest player got {percent(space.closestGotIt)}.
      </p>
    </div>
  );
}

function Shapes({ freeze, colours }: { freeze: VideoFreeze; colours: (team: number) => string }) {
  if (!freeze.teams.length) {
    return <p className="mt-4 text-sm text-slate-300">Not enough of either team was in view at this moment. Move a little and it will come back.</p>;
  }
  return (
    <div className="mt-4 grid gap-3 lg:grid-cols-2">
      {freeze.teams.map((s) => (
        <div key={s.team} className={cx(box, "border-s-4")} style={{ borderInlineStartColor: colours(s.team) }}>
          <div className={small}>Team {s.team ? "B" : "A"}</div>
          <div className="mt-1 text-2xl font-semibold text-slate-100">{s.width.toFixed(0)} m wide, {s.depth.toFixed(0)} m deep</div>
          <p className="mt-1 text-sm text-slate-300">
            {s.area.toLocaleString("en")} m² covered by {s.players} outfield players.
            {s.gap ? ` The widest space in their back four is ${s.gap.metres.toFixed(0)} m, marked in yellow.` : ""}
          </p>
        </div>
      ))}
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
