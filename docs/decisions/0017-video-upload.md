# 0017. Coaches upload their own match video

Status: approved 2026-12-23 by the project lead (the upload, the schema change).
Date: 2026-12-23

## Context

Decision 0014 made match video a source for player profiles, but a clip only got in when one of us
loaded it by hand, and it belonged to no academy, so every coach could open every clip.

## Decision

1. **The coach marks the pitch in the browser, before sending.** The tracker needs known points to
   turn pixels into metres. Seven are required (four corners, both ends of the halfway line, the
   centre spot) and twelve are optional. The API never decodes video.
2. **The file streams to a folder outside the repository** (`VIDEO_DIR`), up to 4 GB. Not set means
   uploading is off and the screen says so.
3. **Processing is a queue that a person starts** (`data/pipelines/video/work.py`). A match is hours
   of work for a graphics card, and the only one we have is in a computer somebody uses.
4. **A clip belongs to the academy that sent it.** Another academy's coach cannot find or open it.
   Scouts and the federation can, as before. Outside footage loaded by hand has no academy and stays
   open to every coach. Schema: `video_upload`, and `video_analysis.organization_id`.
5. **Removing an upload removes everything made from it**: the file, the analysis, and the numbers on
   named players' records.
6. **Bad marks are refused, not smoothed over.** A few clicks need a simpler camera model than our 65
   careful marks do (`CameraMap`; ml/vision/README.md, "A coach's marks"). When it misses the coach's
   own marks by more than 4 m the video is marked as unusable and says why.

## Consequences

- **Not yet shown on a real ordinary camera.** Our test footage is stitched panoramas, which this
  refuses. Accuracy on an ordinary camera is measured on simulated ones only. One real match filmed
  with one wide camera is the next thing to get.
- The camera has to stand still and show the whole pitch, all four corners included.
- Uploaded clips are never graded, and the screen says so. Passes and possession are left out.
- A wrong pitch size makes every distance wrong and is not detected.
