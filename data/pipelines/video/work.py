"""Process the match videos coaches uploaded, oldest first, then stop.

    python -m data.pipelines.video.work --video-dir ../northstar-video --model yolox_s.onnx \\
        --vision-python ../northstar-vision-venv/Scripts/python.exe \\
        --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar

Nothing starts this by itself: a match is hours of work for the graphics card, so whoever owns the
computer chooses when. It runs below normal priority, one video at a time, and only one copy runs
at once. `--one` stops after one video, `--minutes 10` analyses only the start of each.

For each video it follows the players (ml/vision/track.py), turns the tracks into metres and
numbers with the pitch points the coach marked (ml/vision/stats.py), checks every number against
the sport module (load.py), and stores the clip for the coach's academy. A video that cannot be
used is marked failed with a reason the coach can act on, and the next one starts. Stopping it
half way loses only the video it was on, which is put back in the queue on the next run.

The ball is not looked for: passes are not good enough on a camera nobody has graded
(ml/vision/README.md).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "apps" / "api"))

from sqlalchemy import Engine, create_engine, select, text, update  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.enums import PerformanceSource  # noqa: E402
from app.models.video_upload import VideoUpload  # noqa: E402
from app.services.video_upload import BY_KEY, OUTLINE, path_of  # noqa: E402
from data.pipelines.video.load import problems, row  # noqa: E402

# One worker at a time, whichever computer it is started on (a PostgreSQL advisory lock).
LOCK = 714_017
# A camera map that misses the coach's own marks by more than this is not stored. Bent panoramas,
# where positions really are 3 to 6 m out, miss by 7 m and more; ordinary cameras by 1 to 3 m
# (ml/vision/README.md, "A coach's marks").
MAX_MAP_ERROR_M = 4.0
# Room above the far touchline so a player standing on it is seen whole, as a share of the frame.
HEADROOM = 0.06


class CannotUse(Exception):
    """This video gives no usable numbers. The message is shown to the coach."""


def keypoints(camera: dict) -> dict[str, list[float]]:
    """The coach's marks in ml/vision/pitch.py's format: "(x,y)" in metres to [u, v] in pixels."""
    out = {}
    for key, at in camera["points"].items():
        x, y = BY_KEY[key].metres(camera["length"], camera["width"])
        out[f"({x},{y})"] = at
    return out


def region(camera: dict) -> tuple[int, int, int, int]:
    """The part of the picture worth searching: the pitch, with headroom."""
    width, height = camera["frame"]
    us, vs = zip(*(camera["points"][k] for k in OUTLINE))
    room = height * HEADROOM
    return (int(max(min(us) - room, 0)), int(max(min(vs) - room, 0)),
            int(min(max(us) + room, width)), int(min(max(vs) + room, height)))


def _step(python: str, module: str, *args: str) -> str:
    """Run one ml/vision step below normal priority, so the computer stays usable. Returns what it printed."""
    lower = ({"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS} if os.name == "nt"
             else {"preexec_fn": lambda: os.nice(10)})
    done = subprocess.run([python, "-m", module, *args], cwd=REPO, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **lower)
    if done.returncode:
        said = (done.stderr.strip() or done.stdout.strip()).splitlines()
        raise CannotUse(_in_plain_words(said[-1] if said else ""))
    return done.stdout


def _in_plain_words(said: str) -> str:
    print(f"  the tracker said: {said}")
    if "nobody was found" in said:
        return "Nobody was found on the pitch. Check that the camera shows the whole pitch, and the marks."
    if "the pitch was marked on" in said:
        return "The picture is not the size the pitch was marked on. Send the original file, not a converted one."
    return "The video could not be processed. The NorthStar team has the details."


def analyse(video: Path, camera: dict, *, python: str, model: Path, minutes: float | None) -> dict:
    """ml/vision's report on one video. Raises CannotUse."""
    with tempfile.TemporaryDirectory() as name:
        work = Path(name)
        (work / "points.json").write_text(json.dumps(keypoints(camera)), encoding="utf-8")
        (work / "outline.json").write_text(json.dumps([camera["points"][k] for k in OUTLINE]), encoding="utf-8")
        # Seconds, before the hours: marks that do not fit make everything after them worthless.
        check_marks(json.loads(_step(python, "ml.vision.pitch", "--points", str(work / "points.json"))))
        _step(python, "ml.vision.track", "--video", str(video.resolve()), "--model", str(model.resolve()),
              "--out", str(work / "tracks.csv"), "--pitch", str(work / "outline.json"),
              "--region", ",".join(map(str, region(camera))), "--frame-size", "x".join(map(str, camera["frame"])),
              *(["--seconds", str(minutes * 60)] if minutes else []))
        _step(python, "ml.vision.stats", "--tracks", str(work / "tracks.csv"), "--pitch-map",
              str(work / "points.json"), "--pitch-size", f"{camera['length']}x{camera['width']}", "--few-marks",
              "--frame-size", "x".join(map(str, camera["frame"])), "--out", str(work / "report.json"))
        # Only the 3D replay's colours: without them it uses plain ones, so this never costs the report.
        try:
            _step(python, "ml.vision.kits", "--video", str(video.resolve()), "--tracks", str(work / "tracks.csv"),
                  "--report", str(work / "report.json"))
        except CannotUse:
            print("  no kit colours could be read")
        return json.loads((work / "report.json").read_text(encoding="utf-8"))


def check_marks(pitch: dict) -> None:
    """Refuse a camera map that misses the coach's own marks. Raises CannotUse."""
    off = pitch.get("map_error_m")
    if off is not None and off > MAX_MAP_ERROR_M:
        raise CannotUse(f"The pitch marks do not fit together: they miss by about {off:.0f} m. Check the marks "
                        "and mark more points. A stitched panorama, which bends the lines, cannot be used yet.")


def check(report: dict) -> None:
    """Refuse a report whose numbers cannot be trusted or stored. Raises CannotUse."""
    check_marks(report["pitch"])
    if not report["players"]:
        raise CannotUse("Nobody could be followed for 30 seconds. The camera has to stand still and show the "
                        "whole pitch.")
    found = problems(report)
    if found:
        for p in found[:20]:
            print("  " + p)
        raise CannotUse("Some numbers came out impossible, so none were kept. Check the pitch marks and size.")


def take_next(db: Session) -> VideoUpload | None:
    """The oldest waiting upload, marked as being processed."""
    upload = db.execute(select(VideoUpload).where(VideoUpload.status == "waiting").order_by(VideoUpload.created_at)
                        .limit(1).with_for_update(skip_locked=True)).scalar_one_or_none()
    if upload is not None:
        upload.status, upload.problem = "processing", None
        db.commit()
    return upload


def process(db: Session, upload: VideoUpload, video: Path, analyser: Callable[[Path, dict], dict]) -> bool:
    """One upload, to done or failed. True when a clip was stored."""
    try:
        if not video.exists():
            raise CannotUse("The video file is missing on the server. Send it again.")
        report = analyser(video, upload.camera)
        check(report)
    except CannotUse as reason:
        upload.status, upload.problem = "failed", str(reason)
        db.commit()
        return False
    clip = row(report, title=upload.title, source=PerformanceSource.ACADEMY_VIDEO.value, external_id=str(upload.id))
    clip.id, clip.organization_id, clip.sport = uuid.uuid4(), upload.organization_id, upload.sport
    db.add(clip)
    db.flush()
    upload.status, upload.video_analysis_id = "done", clip.id
    db.commit()
    return True


def work(engine: Engine, video_dir: Path, analyser: Callable[[Path, dict], dict], *, one: bool = False) -> int:
    with engine.connect() as guard:
        if not guard.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK}).scalar():
            print("another worker is already running")
            return 1
        guard.commit()  # the lock belongs to the connection, not to a transaction left open
        with Session(engine) as db:
            # Only one worker runs, so anything still "processing" was cut off.
            db.execute(update(VideoUpload).where(VideoUpload.status == "processing").values(status="waiting"))
            db.commit()
            done = failed = 0
            while (upload := take_next(db)) is not None:
                print(f"processing {upload.id} ({upload.size_bytes / 1e6:.0f} MB)", flush=True)
                if process(db, upload, path_of(upload.id, video_dir), analyser):
                    done += 1
                    print("  done", flush=True)
                else:
                    failed += 1
                    print(f"  failed: {upload.problem}", flush=True)
                if one:
                    break
        guard.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK})
        guard.commit()
    print(f"{done} processed, {failed} failed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--video-dir", required=True, type=Path, help="the API's VIDEO_DIR")
    parser.add_argument("--model", required=True, type=Path, help="yolox_s.onnx (ml/vision/README.md)")
    parser.add_argument("--vision-python", default=sys.executable,
                        help="the Python with ml/vision/requirements.txt, when it is another environment")
    parser.add_argument("--minutes", type=float, default=None, help="analyse only the first minutes of each video")
    parser.add_argument("--one", action="store_true", help="stop after one video")
    args = parser.parse_args(argv)
    if not args.model.exists():
        parser.error(f"no detector at {args.model}")

    def analyser(video: Path, camera: dict) -> dict:
        return analyse(video, camera, python=args.vision_python, model=args.model, minutes=args.minutes)

    return work(create_engine(args.database_url), args.video_dir, analyser, one=args.one)


if __name__ == "__main__":
    raise SystemExit(main())
