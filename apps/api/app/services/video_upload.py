"""A coach's match video: taken in, kept outside the repository, and queued for the worker.

The coach marks known points of the pitch on a still of their own video before sending it,
because the tracker needs them to turn pixels into metres (ml/vision/pitch.py). The API never
decodes video: it checks that the marks make a pitch and that the file is an MP4 or MOV, and
stores it. data/pipelines/video/work.py does the rest when somebody starts it.

Everything here is the caller's own academy's. Another academy's upload does not exist for them.
"""

from __future__ import annotations

import math
import shutil
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.video_analysis import VideoAnalysis
from app.models.video_upload import VideoUpload
from app.services import video as video_service
from app.services.access import Caller
from app.services.video import NotFound, Refused

SPORT = "football"  # the one sport with a video tracker (ml/vision)
# Videos one academy may have on their way at once, so one of them cannot fill the disk.
MAX_OPEN = 5
OPEN = ("receiving", "waiting", "processing")
# And videos kept only to cut clips from, which nothing ever clears by itself.
MAX_KEPT = 20
MB = 1_000_000
CHUNK = 4 * MB

# The size of a football pitch that a tracker trained on full-size football still makes sense on.
LENGTH_M, WIDTH_M = (60.0, 120.0), (40.0, 90.0)

# Points a camera beside the pitch can see. Metres run from the far left corner: x along the
# pitch, y towards the camera. Offsets are the laws' box, circle and penalty spot.
_BOX, _HALF_BOX, _CIRCLE, _SPOT = 16.5, 20.16, 9.15, 11.0


@dataclass(frozen=True)
class PitchPoint:
    key: str
    label: str
    required: bool
    # Position in metres on a pitch of length L and width W.
    x: float  # share of L
    dx: float
    y: float  # share of W
    dy: float

    def metres(self, length: float, width: float) -> tuple[float, float]:
        return round(self.x * length + self.dx, 2), round(self.y * width + self.dy, 2)


POINTS = (
    PitchPoint("far_left", "Far left corner", True, 0, 0, 0, 0),
    PitchPoint("halfway_far", "Halfway line, far side", True, 0.5, 0, 0, 0),
    PitchPoint("far_right", "Far right corner", True, 1, 0, 0, 0),
    PitchPoint("near_right", "Near right corner", True, 1, 0, 1, 0),
    PitchPoint("halfway_near", "Halfway line, near side", True, 0.5, 0, 1, 0),
    PitchPoint("near_left", "Near left corner", True, 0, 0, 1, 0),
    PitchPoint("centre", "Centre spot", True, 0.5, 0, 0.5, 0),
    PitchPoint("circle_far", "Centre circle meets the halfway line, far side", False, 0.5, 0, 0.5, -_CIRCLE),
    PitchPoint("circle_near", "Centre circle meets the halfway line, near side", False, 0.5, 0, 0.5, _CIRCLE),
    PitchPoint("left_box_goal_far", "Left penalty box meets the goal line, far side", False, 0, 0, 0.5, -_HALF_BOX),
    PitchPoint("left_box_far", "Left penalty box, far corner", False, 0, _BOX, 0.5, -_HALF_BOX),
    PitchPoint("left_box_near", "Left penalty box, near corner", False, 0, _BOX, 0.5, _HALF_BOX),
    PitchPoint("left_box_goal_near", "Left penalty box meets the goal line, near side", False, 0, 0, 0.5, _HALF_BOX),
    PitchPoint("left_spot", "Left penalty spot", False, 0, _SPOT, 0.5, 0),
    PitchPoint("right_box_goal_far", "Right penalty box meets the goal line, far side", False, 1, 0, 0.5, -_HALF_BOX),
    PitchPoint("right_box_far", "Right penalty box, far corner", False, 1, -_BOX, 0.5, -_HALF_BOX),
    PitchPoint("right_box_near", "Right penalty box, near corner", False, 1, -_BOX, 0.5, _HALF_BOX),
    PitchPoint("right_box_goal_near", "Right penalty box meets the goal line, near side", False, 1, 0, 0.5, _HALF_BOX),
    PitchPoint("right_spot", "Right penalty spot", False, 1, -_SPOT, 0.5, 0),
)
BY_KEY = {p.key: p for p in POINTS}
# The pitch's edge in order, which is also what the marks are checked against.
OUTLINE = ("far_left", "halfway_far", "far_right", "near_right", "halfway_near", "near_left")


class TooLarge(ValueError):
    """More video than was announced, or than one upload may hold."""


class Off(RuntimeError):
    """This server takes no videos: VIDEO_DIR is not set."""


def folder() -> Path | None:
    chosen = get_settings().video_dir
    return Path(chosen) if chosen else None


def path_of(upload_id: uuid.UUID, root: Path | None = None) -> Path:
    root = root or folder()
    if root is None:
        raise Off("Uploading is not set up on this server.")
    return root / f"{upload_id}.mp4"


def max_bytes() -> int:
    return get_settings().video_max_mb * MB


def problems_with_marks(points: dict[str, list[float]], frame: tuple[int, int]) -> str | None:
    """Why these marks cannot be a pitch seen from beside it, or None."""
    unknown = sorted(set(points) - set(BY_KEY))
    if unknown:
        return f"Unknown pitch point: {unknown[0]}."
    missing = [p.label for p in POINTS if p.required and p.key not in points]
    if missing:
        return f"Still to mark: {', '.join(missing)}."
    for key, (u, v) in points.items():
        if not (0 <= u <= frame[0] and 0 <= v <= frame[1]):
            return f"{BY_KEY[key].label} is outside the picture."
    placed = list(points.items())
    for i, (key, at) in enumerate(placed):
        for other, there in placed[i + 1:]:
            if math.dist(at, there) < 3:
                return f"{BY_KEY[key].label} and {BY_KEY[other].label} are marked on the same spot."
    # Walking the four corners must always turn the same way. Left and right swapped, or two
    # corners swapped, turns the other way somewhere, and every number would come out wrong.
    corners = [points[k] for k in ("far_left", "far_right", "near_right", "near_left")]
    for i in range(4):
        a, b, c = corners[i], corners[(i + 1) % 4], corners[(i + 2) % 4]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) <= 0:
            return "The corners do not make a pitch. Check that left, right, near and far are not mixed up."
    return None


def _own(db: Session, caller: Caller, upload_id: uuid.UUID, *, lock: bool = False) -> VideoUpload:
    query = select(VideoUpload).where(VideoUpload.id == upload_id,
                                      VideoUpload.organization_id == caller.organization_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    found = db.execute(query).scalar_one_or_none()
    if found is None:
        raise NotFound("No such upload.")
    return found


def _audit(db: Session, caller: Caller, action: str, upload: VideoUpload) -> None:
    db.add(AuditLog(actor_user_id=caller.user_id, action=action, entity_type="video_upload", entity_id=upload.id,
                    event_metadata={"organization": str(upload.organization_id), "size_bytes": upload.size_bytes}))


def listed(db: Session, caller: Caller) -> list[VideoUpload]:
    """The academy's uploads, newest first."""
    return list(db.execute(select(VideoUpload).where(VideoUpload.organization_id == caller.organization_id)
                           .order_by(VideoUpload.created_at.desc())).scalars())


def start(db: Session, caller: Caller, *, title: str, played_on: date, size_bytes: int, length: float,
          width: float, frame: tuple[int, int], points: dict[str, list[float]]) -> VideoUpload:
    """Announce a video to be tracked. The file follows with `receive`. Raises Off, TooLarge or Refused."""
    wrong = problems_with_marks(points, frame)
    if wrong:
        raise Refused(wrong)
    return announce(db, caller, title=title, played_on=played_on, size_bytes=size_bytes,
                    camera={"length": length, "width": width, "frame": list(frame), "points": points})


def announce(db: Session, caller: Caller, *, title: str, played_on: date, size_bytes: int,
             camera: dict | None) -> VideoUpload:
    """Without a camera the video is only kept, to cut clips from (services/opponent_clips.py)."""
    root = folder()
    if root is None:
        raise Off("Uploading is not set up on this server.")
    if size_bytes > max_bytes():
        raise TooLarge(f"This video is too large. The most one upload can be is {max_bytes() / 1000 / MB:g} GB.")
    if played_on > date.today():
        raise Refused("The match has not been played yet. Check the date.")
    if played_on < date.today() - timedelta(days=3650):
        raise Refused("Check the date: that is more than ten years ago.")
    # The academy's row is locked so two uploads at once cannot both take the last place.
    db.execute(select(Organization.id).where(Organization.id == caller.organization_id).with_for_update())
    waiting = db.scalar(select(func.count()).select_from(VideoUpload).where(
        VideoUpload.organization_id == caller.organization_id, VideoUpload.status.in_(OPEN)))
    if waiting >= MAX_OPEN:
        raise Refused(f"Your academy already has {waiting} videos on their way. Wait for one, or remove one.")
    if camera is None:
        kept = db.scalar(select(func.count()).select_from(VideoUpload).where(
            VideoUpload.organization_id == caller.organization_id, VideoUpload.camera.is_(None)))
        if kept >= MAX_KEPT:
            raise Refused(f"Your academy already keeps {kept} videos for clips. Remove one on the Match video page first.")
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free - size_bytes < get_settings().video_keep_free_mb * MB:
        raise Refused("The server is short of disk space for this video. Tell the NorthStar team.")
    upload = VideoUpload(
        id=uuid.uuid4(), organization_id=caller.organization_id, uploaded_by_user_id=caller.user_id, sport=SPORT,
        title=title, played_on=played_on, size_bytes=size_bytes, status="receiving", camera=camera)
    db.add(upload)
    _audit(db, caller, "video.upload", upload)
    db.flush()
    return upload


def expected(db: Session, caller: Caller, upload_id: uuid.UUID) -> int:
    """How many bytes this upload announced. Raises NotFound, or Refused when it has its file."""
    upload = _own(db, caller, upload_id)
    if upload.status != "receiving":
        raise Refused("This video has already arrived.")
    return upload.size_bytes


async def receive(chunks: AsyncIterator[bytes], upload_id: uuid.UUID, size: int) -> None:
    """Write the file as it arrives, never holding it in memory. Nothing is kept unless it is whole."""
    final = path_of(upload_id)
    part = final.with_name(f"{upload_id}.{uuid.uuid4().hex}.part")
    seen, buffer, checked = 0, bytearray(), False
    handle = await run_in_threadpool(part.open, "wb")
    try:
        async for chunk in chunks:
            seen += len(chunk)
            if seen > size:
                raise TooLarge("More video arrived than was announced. Choose the file again.")
            buffer += chunk
            if not checked and len(buffer) >= 8:
                checked = True
                if not _is_mp4(buffer):
                    raise Refused("This is not an MP4 or MOV video.")
            if len(buffer) >= CHUNK:
                await run_in_threadpool(handle.write, bytes(buffer))
                buffer.clear()
        if seen != size:
            raise Refused("The video did not arrive whole. Send it again.")
        if not checked:
            raise Refused("This is not an MP4 or MOV video.")
        await run_in_threadpool(handle.write, bytes(buffer))
        await run_in_threadpool(handle.close)
        await run_in_threadpool(part.replace, final)
    finally:
        await run_in_threadpool(handle.close)
        await run_in_threadpool(part.unlink, True)


def _is_mp4(head: bytes | bytearray) -> bool:
    return head[4:8] == b"ftyp"


def arrived(db: Session, caller: Caller, upload_id: uuid.UUID) -> VideoUpload:
    upload = _own(db, caller, upload_id, lock=True)
    if upload.status == "receiving":
        upload.status = "waiting" if upload.camera else "kept"
        db.flush()
    return upload


def file_of(db: Session, caller: Caller, upload_id: uuid.UUID) -> Path:
    """The academy's own video, to play back. Raises NotFound."""
    upload = _own(db, caller, upload_id)
    path = path_of(upload.id) if folder() else None
    if upload.status == "receiving" or path is None or not path.is_file():
        raise NotFound("The video itself is not on this server.")
    return path


def remove(db: Session, caller: Caller, upload_id: uuid.UUID) -> Path | None:
    """Delete an upload, its analysis and the numbers named players got from it.

    Returns the file to delete once the database has accepted the rest."""
    upload = _own(db, caller, upload_id, lock=True)
    if upload.status == "processing":
        raise Refused("This video is being processed right now. Try again when it has finished.")
    clip = db.get(VideoAnalysis, upload.video_analysis_id) if upload.video_analysis_id else None
    _audit(db, caller, "video.remove", upload)
    db.delete(upload)
    db.flush()
    if clip is not None:
        video_service.remove_clip(db, clip)
    return path_of(upload_id) if folder() else None
