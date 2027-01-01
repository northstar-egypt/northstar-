"use client";

/**
 * Clips of an opponent (apps/api/app/services/opponent_clips.py): watch them, cut a new one from any
 * video, or keep a saved moment of the match video. Only the academy's own coaches see them.
 *
 * A clip is a start and an end in a longer video, so several can be cut from one file that is sent once.
 */

import { useEffect, useRef, useState } from "react";
import { Banner, Button, Chip, Field, Input, LinkButton, inputClass } from "@/components/ui";
import {
  getOpponents, getUploads, keepOpponentClip, removeOpponentClip, uploadClipVideo, uploadFileUrl, videoFileUrl,
} from "@/lib/api";
import { cx } from "@/lib/format";
import type { ClipPhase, LeagueOpponent, OpponentClip, VideoUploads } from "@/lib/types";

export const PHASES: Record<ClipPhase, string> = {
  attack: "How they attack", defence: "How they defend", set_piece: "Set pieces", other: "Worth knowing",
};
const KIND = { pass: "Pass", carry: "Run with the ball", lost: "Lost ball", shot: "Shot" };
// Open footage asks to be credited where it is shown.
const CREDIT: Record<string, string> = { soccertrack: "Match video: SoccerTrack v2, CC BY 4.0" };
const LONGEST = 180; // seconds, as the API has it
const clock = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const today = () => new Date().toLocaleDateString("en-CA");

export function OpponentClips({ opponent, clips, phase, onPhase, onClips }: {
  opponent: { id: string; name: string };
  clips: OpponentClip[];
  phase: ClipPhase | null;
  onPhase: (phase: ClipPhase | null) => void;
  onClips: (clips: OpponentClip[]) => void;
}) {
  const [chosen, setChosen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = clips.filter((c) => !phase || c.phase === phase);
  const clip = shown.find((c) => c.id === chosen) ?? shown[0];

  async function remove(id: string) {
    setError(null);
    try {
      onClips(await removeOpponentClip(opponent.id, id));
      setRemoving(false);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section id="clips" aria-labelledby="clips-title" className="scroll-mt-24">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h2 id="clips-title">See it for yourself</h2>
        {clips.length && !adding ? <Button variant="primary" onClick={() => setAdding(true)}>Add a clip</Button> : null}
      </div>
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {adding ? (
        <NewClip opponent={opponent} phase={phase} onDone={() => setAdding(false)} onKept={(all) => { onClips(all); setChosen(all[0]?.id ?? null); onPhase(null); }} />
      ) : null}
      {!clips.length && !adding ? (
        <div className="max-w-prose">
          <p className="mb-5 text-lg text-slate-200">
            Got a video of <bdi>{opponent.name}</bdi>? Cut the moments your players should see. Any camera works, and only your club&apos;s coaches can watch them.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button variant="primary" onClick={() => setAdding(true)}>Add a clip</Button>
            <LinkButton href="/video">Pick a moment on the match video</LinkButton>
          </div>
        </div>
      ) : null}
      {clips.length ? (
        <>
          <div className={cx("mb-4 flex flex-wrap gap-2", adding && "mt-10")}>
            <Chip active={!phase} onClick={() => onPhase(null)}>All {clips.length}</Chip>
            {(Object.keys(PHASES) as ClipPhase[]).map((p) => {
              const n = clips.filter((c) => c.phase === p).length;
              return n ? <Chip key={p} active={phase === p} onClick={() => onPhase(p)}>{PHASES[p]} {n}</Chip> : null;
            })}
          </div>
          <div className="grid gap-x-8 gap-y-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            {clip ? (
              <div>
                <ClipPlayer key={clip.id} clip={clip} />
                <p className="mt-3 text-lg text-white" dir="auto">{clip.note}</p>
                <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-slate-400">
                  <span>{[clip.title, clip.playedOn, clip.author && `kept by ${clip.author}`].filter(Boolean).join(", ")}</span>
                  {clip.videoId ? <LinkButton size="sm" href={`/video?clip=${clip.videoId}`}>Open the match video</LinkButton> : null}
                  {removing ? (
                    <span className="flex items-center gap-2">
                      <Button size="sm" variant="danger" onClick={() => remove(clip.id)}>Remove this clip</Button>
                      <Button size="sm" onClick={() => setRemoving(false)}>Keep it</Button>
                    </span>
                  ) : <Button size="sm" variant="ghost" onClick={() => setRemoving(true)}>Remove</Button>}
                </div>
              </div>
            ) : <p className="text-slate-300">No clip of this kind yet.</p>}
            <ol className="sheet max-h-[28rem] self-start overflow-y-auto">
              {shown.map((c) => (
                <li key={c.id}>
                  <button type="button" aria-pressed={c.id === clip?.id} onClick={() => { setChosen(c.id); setRemoving(false); }}
                    className={cx("block w-full border-s-4 ps-3 text-start", c.id === clip?.id ? "border-brand-500" : "border-transparent hover:border-slate-500")}>
                    <span className="line-clamp-2 font-semibold text-white" dir="auto">{c.note}</span>
                    <span className="text-sm text-slate-400">
                      {PHASES[c.phase]}, {Math.round(c.end - c.start)} seconds
                      {c.kind ? `. ${KIND[c.kind]}${c.verdict === "opened" ? " that opened them up" : ""}` : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          </div>
        </>
      ) : null}
    </section>
  );
}

/** The clip's stretch of its video. It stops at the end of the clip; the rest can still be scrubbed to. */
function ClipPlayer({ clip }: { clip: OpponentClip }) {
  const video = useRef<HTMLVideoElement>(null);
  const before = useRef(clip.start);
  const [missing, setMissing] = useState(false);
  if (missing) return <Banner title="This video cannot play here">It is no longer on this server, or this browser cannot open it.</Banner>;
  return (
    <>
      <video
        ref={video} controls muted playsInline preload="metadata" className="aspect-video w-full bg-black"
        src={clip.uploadId ? uploadFileUrl(clip.uploadId) : videoFileUrl(clip.videoId as string)}
        aria-label={`Clip: ${clip.note}`}
        onLoadedMetadata={(e) => { e.currentTarget.currentTime = clip.start; }}
        onTimeUpdate={(e) => {
          const v = e.currentTarget;
          if (!v.paused && before.current < clip.end && v.currentTime >= clip.end) v.pause();
          before.current = v.currentTime;
        }}
        onError={() => setMissing(true)}
      />
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <Button size="sm" onClick={() => {
          const v = video.current;
          if (!v) return;
          before.current = clip.start;
          v.currentTime = clip.start;
          v.play().catch(() => undefined);
        }}>Play the clip</Button>
        <span className="text-sm tabular-nums text-slate-400">{clock(clip.start)} to {clock(Math.ceil(clip.end))}</span>
        {clip.source && CREDIT[clip.source] ? <span className="ms-auto text-xs text-slate-500">{CREDIT[clip.source]}</span> : null}
      </div>
    </>
  );
}

function PhaseAndNote({ phase, note, disabled, onPhase, onNote }: {
  phase: ClipPhase; note: string; disabled: boolean; onPhase: (p: ClipPhase) => void; onNote: (n: string) => void;
}) {
  return (
    <>
      <Field label="What it shows">
        <select className={inputClass} value={phase} disabled={disabled} onChange={(e) => onPhase(e.target.value as ClipPhase)}>
          {(Object.keys(PHASES) as ClipPhase[]).map((p) => <option key={p} value={p}>{PHASES[p]}</option>)}
        </select>
      </Field>
      <Field label="What to notice">
        <Input required maxLength={300} dir="auto" value={note} disabled={disabled} onChange={(e) => onNote(e.target.value)} placeholder="Nobody follows the late run" />
      </Field>
    </>
  );
}

const NEW = "new";

function NewClip({ opponent, phase: first, onDone, onKept }: {
  opponent: { id: string; name: string };
  phase: ClipPhase | null;
  onDone: () => void;
  onKept: (clips: OpponentClip[]) => void;
}) {
  const [sent, setSent] = useState<VideoUploads | null>(null);
  const [from, setFrom] = useState(NEW);
  const [file, setFile] = useState<{ file: File; url: string } | null>(null);
  const [title, setTitle] = useState("");
  const [playedOn, setPlayedOn] = useState("");
  const [start, setStart] = useState<number | null>(null);
  const [end, setEnd] = useState<number | null>(null);
  const [phase, setPhase] = useState<ClipPhase>(first ?? "attack");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  const [saved, setSaved] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    getUploads().then(setSent).catch((e) => setError(e.message));
  }, []);
  useEffect(() => (file ? () => URL.revokeObjectURL(file.url) : undefined), [file]);
  // Leaving the page would cut the upload off.
  useEffect(() => {
    if (busy === null) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  function clear() {
    setStart(null);
    setEnd(null);
    setReady(false);
    setError(null);
    setSaved(false);
  }
  function choose(picked: File | undefined) {
    clear();
    if (picked && sent && picked.size > sent.maxBytes) {
      setFile(null);
      setError(`This video is larger than one upload can be (${(sent.maxBytes / 1e9).toFixed(0)} GB).`);
      return;
    }
    setFile(picked ? { file: picked, url: URL.createObjectURL(picked) } : null);
  }

  const src = from === NEW ? file?.url : uploadFileUrl(from);
  const long = start !== null && end !== null ? end - start : null;
  const wrong = long === null ? null : long < 1 ? "The end has to come after the start." : long > LONGEST ? "Keep it under 3 minutes." : null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (start === null || end === null || wrong || busy !== null) return;
    setError(null);
    setSaved(false);
    setBusy(0);
    try {
      let upload = from;
      if (from === NEW) {
        if (!file) return;
        upload = await uploadClipVideo({ title, playedOn, sizeBytes: file.file.size }, file.file, setBusy);
        // It is there now: the next clip, or another try, does not send it again.
        setFrom(upload);
        setSent(await getUploads());
        setFile(null);
      }
      onKept(await keepOpponentClip(opponent.id, { uploadId: upload, start, end, phase, note }));
      setStart(null);
      setEnd(null);
      setNote("");
      setSaved(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  if (sent && !sent.enabled) return <Banner tone="info">This server is not set up to keep videos yet.</Banner>;
  const old = sent?.uploads.filter((u) => u.status !== "receiving") ?? [];
  const off = busy !== null;
  return (
    <form onSubmit={submit} className="flex flex-col gap-5 border-s-4 border-brand-500 ps-5">
      <div className="grid gap-4 sm:grid-cols-2">
        {old.length ? (
          <Field label="Video">
            <select className={inputClass} value={from} disabled={off} onChange={(e) => { setFrom(e.target.value); setFile(null); clear(); }}>
              <option value={NEW}>Send a new one</option>
              {old.map((u) => <option key={u.id} value={u.id}>{u.title}, {u.playedOn}</option>)}
            </select>
          </Field>
        ) : null}
        {from === NEW ? (
          <Field label="Video file" hint="MP4 or MOV, from any camera. You can cut several clips from one video.">
            <input type="file" accept="video/mp4,video/quicktime,.mp4,.mov" disabled={off || !sent} onChange={(e) => choose(e.target.files?.[0])}
              className="min-h-11 text-sm text-slate-300 file:me-3 file:min-h-11 file:border-0 file:bg-slate-800 file:px-4 file:text-slate-100" />
          </Field>
        ) : null}
      </div>
      {src ? (
        <div className="max-w-3xl">
          <video key={src} ref={video} src={src} controls muted playsInline preload="auto" className="aspect-video w-full bg-black" aria-label="The video to cut from"
            onLoadedMetadata={() => setReady(true)}
            onError={() => {
              setReady(false);
              setFile(null);
              setError("This browser cannot play the video, so it cannot be cut here. Send it as MP4 (H.264).");
            }} />
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button size="sm" disabled={!ready || off} onClick={() => setStart(video.current?.currentTime ?? 0)} type="button">Starts here</Button>
            <Button size="sm" disabled={!ready || off} onClick={() => setEnd(video.current?.currentTime ?? 0)} type="button">Ends here</Button>
            <span role="status" className={cx("text-sm tabular-nums", wrong ? "text-amber-200" : "text-slate-300")}>
              {start === null && end === null ? "Play to the moment, then mark where it starts and ends."
                : `${start === null ? "start?" : clock(start)} to ${end === null ? "end?" : clock(end)}${wrong ? `. ${wrong}` : ""}`}
            </span>
          </div>
        </div>
      ) : null}
      {src && ready ? (
        <div className="grid max-w-3xl gap-4 sm:grid-cols-2">
          {from === NEW ? (
            <>
              <Field label="Match"><Input required maxLength={120} value={title} disabled={off} onChange={(e) => setTitle(e.target.value)} placeholder={`${opponent.name} against ...`} /></Field>
              <Field label="Day of the match"><Input required type="date" max={today()} value={playedOn} disabled={off} onChange={(e) => setPlayedOn(e.target.value)} /></Field>
            </>
          ) : null}
          <PhaseAndNote phase={phase} note={note} disabled={off} onPhase={setPhase} onNote={setNote} />
        </div>
      ) : null}
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" disabled={!ready || start === null || end === null || !!wrong || off}>Save the clip</Button>
        <Button type="button" variant="ghost" disabled={off} onClick={onDone}>Done</Button>
        <span role="status" className="text-sm text-slate-300">
          {off ? (from === NEW ? `${Math.round((busy ?? 0) * 100)}% sent. Keep this page open.` : "Saving.") : saved ? "Saved. Mark the next one, or press Done." : ""}
        </span>
      </div>
    </form>
  );
}

/** Keep a saved moment of the match video as a clip of an opponent. */
export function KeepForOpponent({ markId, onClose }: { markId: string; onClose: () => void }) {
  const [clubs, setClubs] = useState<LeagueOpponent[] | null>(null);
  const [club, setClub] = useState("");
  const [phase, setPhase] = useState<ClipPhase>("attack");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getOpponents().then((all) => {
      if (!alive) return;
      setClubs(all);
      setClub(all[0]?.id ?? "");
    }).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await keepOpponentClip(club, { markId, phase, note });
      setSaved(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const next = clubs?.find((c) => c.id === club)?.next;
  if (clubs && !clubs.length) return <p className="mt-3 text-sm text-slate-300">Opponents appear here once your club is in the league on record. <Button size="sm" onClick={onClose}>Close</Button></p>;
  if (saved) {
    return (
      <p role="status" className="mt-3 flex flex-wrap items-center gap-3 text-sm text-slate-200">
        Saved for <bdi>{clubs?.find((c) => c.id === club)?.name}</bdi>.
        {next ? <LinkButton size="sm" href="/club/next">See it on the next opponent page</LinkButton> : null}
        <Button size="sm" onClick={onClose}>Close</Button>
      </p>
    );
  }
  return (
    <form onSubmit={submit} aria-label="Keep for an opponent" className="mt-3 grid max-w-3xl gap-4 border-s-4 border-brand-500 ps-4 sm:grid-cols-2">
      <Field label="Opponent">
        <select className={inputClass} value={club} disabled={busy || !clubs} onChange={(e) => setClub(e.target.value)}>
          {clubs?.map((c) => <option key={c.id} value={c.id}>{c.name}{c.next ? " (next match)" : ""}</option>)}
        </select>
      </Field>
      <PhaseAndNote phase={phase} note={note} disabled={busy} onPhase={setPhase} onNote={setNote} />
      <div className="flex items-end gap-3">
        <Button type="submit" variant="primary" disabled={busy || !club}>Save the clip</Button>
        <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
      </div>
      {error ? <Banner tone="bad">{error}</Banner> : null}
    </form>
  );
}
