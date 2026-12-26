"use client";

/**
 * A coach's own match videos: send one, see where each one is, take one back.
 *
 * The tracker needs known points of the pitch to turn pixels into metres (ml/vision/pitch.py). The
 * coach marks them here on their own copy of the video, before anything is sent, so the server
 * never opens the file. Which points there are comes from the API (services/video_upload.py).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Banner, Button, Card, Chip, Field, Input, SectionTitle } from "@/components/ui";
import { PitchLines } from "@/components/video-pitch";
import { getUploads, removeUpload, uploadVideo } from "@/lib/api";
import { cx } from "@/lib/format";
import type { PitchPoint, VideoUpload, VideoUploads as Uploads } from "@/lib/types";

const STATUS: Record<VideoUpload["status"], { label: string; tone: "default" | "good" | "bad" | "brand"; says: string }> = {
  receiving: { label: "Not arrived", tone: "default", says: "The file did not arrive whole. Remove it and send it again." },
  waiting: { label: "Waiting", tone: "default", says: "In the queue. The NorthStar team starts the processing." },
  processing: { label: "Processing", tone: "brand", says: "The players are being followed. A full match takes hours." },
  done: { label: "Ready", tone: "good", says: "" },
  kept: { label: "For clips", tone: "default", says: "Kept for clips of an opponent." },
  failed: { label: "Could not be used", tone: "bad", says: "" },
};
const size = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`);
const today = () => new Date().toLocaleDateString("en-CA");

export function VideoUploads({ onOpen, onRemoved }: { onOpen: (videoId: string) => void; onRemoved: () => void }) {
  const [data, setData] = useState<Uploads | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [sent, setSent] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);

  const load = useCallback(() => {
    getUploads().then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function remove(id: string) {
    setError(null);
    try {
      await removeUpload(id);
      setRemoving(null);
      load();
      onRemoved();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!data) return error ? <Banner tone="warn" title="Could not load your uploads">{error}</Banner> : null;
  return (
    <Card>
      <SectionTitle
        action={
          data.enabled && !adding ? (
            <Button size="sm" variant="primary" onClick={() => { setAdding(true); setSent(false); }}>
              Upload a match
            </Button>
          ) : null
        }
      >
        Your academy&apos;s matches
      </SectionTitle>
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {sent ? <Banner tone="info">The video has arrived and is in the queue.</Banner> : null}
      {!data.enabled ? <p className="text-sm text-slate-400">Uploading is not set up on this server.</p> : null}
      {adding ? (
        <NewUpload
          points={data.points}
          maxBytes={data.maxBytes}
          onCancel={() => setAdding(false)}
          onSent={() => { setAdding(false); setSent(true); load(); }}
        />
      ) : data.uploads.length ? (
        <ul className="mt-2 divide-y divide-slate-800">
          {data.uploads.map((u) => (
            <li key={u.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3 text-sm">
              <div className="min-w-0 flex-1 basis-56">
                <p className="font-semibold"><bdi>{u.title}</bdi></p>
                <p className="text-xs text-slate-400">{u.playedOn}, {size(u.sizeBytes)}</p>
                {u.problem || STATUS[u.status].says ? (
                  <p className="mt-1 text-xs text-slate-400">{u.problem ?? STATUS[u.status].says}</p>
                ) : null}
              </div>
              <Chip tone={STATUS[u.status].tone}>{STATUS[u.status].label}</Chip>
              {u.videoId ? <Button size="sm" onClick={() => onOpen(u.videoId as string)}>Open</Button> : null}
              {removing === u.id ? (
                <span className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-slate-300">
                    Delete the video{u.videoId ? ", its numbers and the names given on it" : ""} and any clips cut from it?
                  </span>
                  <Button size="sm" variant="danger" onClick={() => remove(u.id)}>Delete for good</Button>
                  <Button size="sm" variant="ghost" onClick={() => setRemoving(null)}>Keep</Button>
                </span>
              ) : u.status !== "processing" ? (
                <Button size="sm" variant="ghost" onClick={() => setRemoving(u.id)} aria-label={`Remove ${u.title}`}>Remove</Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : data.enabled ? (
        <p className="text-sm text-slate-400">
          Film a match with one camera that stands still and shows the whole pitch, and send it here. Only your
          academy&apos;s coaches, scouts and the federation can open the result.
        </p>
      ) : null}
    </Card>
  );
}

type Marks = Record<string, [number, number]>;

function NewUpload({ points, maxBytes, onCancel, onSent }: {
  points: PitchPoint[];
  maxBytes: number;
  onCancel: () => void;
  onSent: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [frame, setFrame] = useState<[number, number] | null>(null);
  const [marks, setMarks] = useState<Marks>({});
  const [title, setTitle] = useState("");
  const [playedOn, setPlayedOn] = useState("");
  const [length, setLength] = useState("105");
  const [width, setWidth] = useState("68");
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!file) return;
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);

  // Leaving the page would cut the upload off.
  useEffect(() => {
    if (progress === null) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [progress]);

  function choose(chosen: File | undefined) {
    setError(null);
    setFrame(null);
    setMarks({});
    setUrl(null);
    if (chosen && chosen.size > maxBytes) {
      setFile(null);
      setError(`This video is ${size(chosen.size)}. The most one upload can be is ${size(maxBytes)}.`);
      return;
    }
    setFile(chosen ?? null);
  }

  const missing = points.filter((p) => p.required && !marks[p.key]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !frame || missing.length) return;
    setError(null);
    setProgress(0);
    try {
      await uploadVideo(
        { title, playedOn, sizeBytes: file.size, pitchLength: Number(length), pitchWidth: Number(width),
          frameWidth: frame[0], frameHeight: frame[1], points: marks },
        file,
        setProgress,
      );
      onSent();
    } catch (err) {
      setError((err as Error).message);
      setProgress(null);
    }
  }

  const busy = progress !== null;
  return (
    <form onSubmit={submit} className="mt-3 flex flex-col gap-4">
      <Field label="Video file" hint={`MP4 or MOV, up to ${size(maxBytes)}, from a camera that stands still and shows the whole pitch.`}>
        <input
          type="file"
          accept="video/mp4,video/quicktime,.mp4,.mov"
          disabled={busy}
          onChange={(e) => choose(e.target.files?.[0])}
          className="min-h-11 text-sm text-slate-300 file:me-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-slate-800 file:px-4 file:text-slate-100"
        />
      </Field>
      {url ? (
        <MarkPitch
          url={url}
          points={points}
          marks={marks}
          frame={frame}
          disabled={busy}
          onFrame={setFrame}
          onMarks={setMarks}
          onBroken={() => {
            setFile(null);
            setUrl(null);
            setError("This browser cannot play the video, so the pitch cannot be marked on it. Send it as MP4 (H.264).");
          }}
        />
      ) : null}
      {frame ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Match">
            <Input required maxLength={120} value={title} disabled={busy} onChange={(e) => setTitle(e.target.value)} placeholder="Under 15 against ..." />
          </Field>
          <Field label="Day of the match">
            <Input required type="date" max={today()} value={playedOn} disabled={busy} onChange={(e) => setPlayedOn(e.target.value)} />
          </Field>
          <Field label="Pitch length (m)" hint="Measure or pace it. A wrong size makes every distance wrong.">
            <Input required type="number" min={60} max={120} step="0.5" value={length} disabled={busy} onChange={(e) => setLength(e.target.value)} />
          </Field>
          <Field label="Pitch width (m)">
            <Input required type="number" min={40} max={90} step="0.5" value={width} disabled={busy} onChange={(e) => setWidth(e.target.value)} />
          </Field>
        </div>
      ) : null}
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {busy ? (
        <div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-800" role="progressbar" aria-label="Upload" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((progress ?? 0) * 100)}>
            <div className="h-full bg-brand-500" style={{ width: `${(progress ?? 0) * 100}%` }} />
          </div>
          <p className="mt-1 text-xs text-slate-400">{Math.round((progress ?? 0) * 100)}% sent. Keep this page open.</p>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" variant="primary" disabled={!frame || missing.length > 0}>Send the video</Button>
          <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
          {frame && missing.length ? <span className="text-xs text-slate-400">{missing.length} needed points still to mark.</span> : null}
        </div>
      )}
    </form>
  );
}

/** The video on one still moment, with the pitch points the coach has placed on it. */
function MarkPitch({ url, points, marks, frame, disabled, onFrame, onMarks, onBroken }: {
  url: string;
  points: PitchPoint[];
  marks: Marks;
  frame: [number, number] | null;
  disabled: boolean;
  onFrame: (size: [number, number]) => void;
  onMarks: (marks: Marks) => void;
  onBroken: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [current, setCurrent] = useState(points[0].key);
  const [zoom, setZoom] = useState(1);
  const [at, setAt] = useState(0);
  const [duration, setDuration] = useState(0);
  const point = points.find((p) => p.key === current) ?? points[0];

  function place(e: React.MouseEvent<SVGSVGElement>) {
    if (!frame || disabled) return;
    const box = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - box.left) / box.width) * frame[0];
    const y = ((e.clientY - box.top) / box.height) * frame[1];
    const next: Marks = { ...marks, [current]: [Math.round(x * 10) / 10, Math.round(y * 10) / 10] };
    onMarks(next);
    const open = points.find((p) => p.required && !next[p.key]) ?? points.find((p) => !next[p.key]);
    if (open) setCurrent(open.key);
  }

  const dot = frame ? frame[0] / 220 / zoom : 0;
  return (
    <fieldset disabled={disabled} className="flex flex-col gap-3">
      <legend className="sr-only">Mark the pitch</legend>
      <p className="text-sm text-slate-300">
        {frame ? <>Click on the picture: <strong className="text-white">{point.label}</strong>{point.required ? "" : " (optional)"}</> : "Opening the video..."}
      </p>
      <div className="max-h-[75vh] overflow-auto rounded-lg border border-slate-800 bg-black" tabIndex={0} aria-label="Video picture">
        <div className="relative" style={{ width: `${zoom * 100}%` }}>
          <video
            ref={video}
            src={url}
            muted
            playsInline
            preload="auto"
            className="block w-full"
            onLoadedMetadata={(e) => {
              const v = e.currentTarget;
              if (!v.videoWidth) return onBroken();
              setDuration(Number.isFinite(v.duration) ? v.duration : 0);
              onFrame([v.videoWidth, v.videoHeight]);
            }}
            onError={onBroken}
          />
          {frame ? (
            <svg
              viewBox={`0 0 ${frame[0]} ${frame[1]}`}
              className="absolute inset-0 h-full w-full cursor-crosshair"
              role="img"
              aria-label="Place the pitch point"
              onClick={place}
            >
              {points.filter((p) => marks[p.key]).map((p) => (
                <g key={p.key} stroke={p.key === current ? "#ff3b48" : "#3b8fe0"} strokeWidth={dot / 2} fill="none">
                  <circle cx={marks[p.key][0]} cy={marks[p.key][1]} r={dot * 2} />
                  <circle cx={marks[p.key][0]} cy={marks[p.key][1]} r={dot / 3} fill="currentColor" className={p.key === current ? "text-[#ff3b48]" : "text-[#3b8fe0]"} stroke="none" />
                  <title>{p.label}</title>
                </g>
              ))}
            </svg>
          ) : null}
        </div>
      </div>
      {frame ? (
        <>
          <div className="flex flex-wrap items-center gap-3">
            {duration ? (
              <label className="flex min-w-48 flex-1 items-center gap-2 text-xs text-slate-400">
                Moment
                <input
                  type="range"
                  min={0}
                  max={duration}
                  step={0.5}
                  value={at}
                  className="flex-1"
                  onChange={(e) => {
                    setAt(Number(e.target.value));
                    if (video.current) video.current.currentTime = Number(e.target.value);
                  }}
                />
              </label>
            ) : null}
            <div className="flex gap-2" role="group" aria-label="Zoom">
              {[1, 2, 4].map((z) => <Chip key={z} active={zoom === z} onClick={() => setZoom(z)}>{z}x</Chip>)}
            </div>
          </div>
          <div className="grid gap-4 md:grid-cols-[14rem_1fr]">
            <PointMap points={points} marks={marks} current={current} />
            <ul className="flex flex-wrap content-start gap-2">
              {points.map((p) => (
                <li key={p.key}>
                  <button
                    type="button"
                    onClick={() => setCurrent(p.key)}
                    aria-pressed={p.key === current}
                    className={cx(
                      "min-h-11 rounded-lg border px-3 py-1.5 text-start text-xs",
                      p.key === current ? "border-brand-500 bg-brand-500/15 text-white" : "border-slate-700 text-slate-300",
                    )}
                  >
                    {marks[p.key] ? "✓ " : ""}{p.label}{p.required ? "" : " (optional)"}
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <p className="text-xs text-slate-500">
            Left, right, near and far are as you see them in the picture. The more points, the better the distances, so
            mark every one you can see. Skip the penalty boxes, spots and centre circle if they are smaller here than on
            a full-size pitch. To move a point, choose it and click again.
          </p>
        </>
      ) : null}
    </fieldset>
  );
}

/** Where the point to click is on a pitch, seen from the camera's side. */
function PointMap({ points, marks, current }: { points: PitchPoint[]; marks: Marks; current: string }) {
  const m = 5;
  const [W, H] = [105 * m, 68 * m];
  return (
    <svg viewBox={`-14 -14 ${W + 28} ${H + 28}`} className="w-full max-w-xs" role="img" aria-label="Where the point is on the pitch, near side at the bottom">
      <PitchLines W={W} H={H} m={m} />
      {points.map((p) => (
        <circle
          key={p.key}
          cx={p.x * W}
          cy={p.y * H}
          r={p.key === current ? 13 : 7}
          fill={p.key === current ? "#ff3b48" : marks[p.key] ? "#3b8fe0" : "#5a5a62"}
        />
      ))}
    </svg>
  );
}
