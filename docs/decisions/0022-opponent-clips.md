# 0022: Clips of the opponent

Date: 2026-12-26. Status: Accepted.

## Problem

The next opponent page (decision 0021) says that a club lets goals in, and cannot show how. No free source
has video or shots of the Egyptian league. Clubs do have video of the teams they meet.

## Decision

- **A small table, `opponent_clip`.** A clip is a start, an end, a note and what it shows, in a video that is
  already here. Several clips come from one file, sent once.
- **Two ways in.** Cut a stretch of any video the academy sent, or keep a moment saved on the match video
  (decision 0020), which brings its reading with it.
- **Any camera will do.** A video sent for clips is not tracked, so no pitch marks are asked for. It is a
  `video_upload` with status `kept` and no `camera`, and goes through the same checks as any upload.
- **Only the academy's own coaches see a clip or its video.** The opponent, scouts and the federation do not: a
  club would not put its match preparation here otherwise.
- **Any club of the league can be clipped**, not only the next one, so the work is ready when that match comes.
- **The page points from a fact to the clips**: goals conceded to how they defend, goals scored to how they attack.

## Limits

- We have no footage of an Egyptian club, so this is tested on a drawn video and on open footage from Japan.
- The coach says which club is in the video. Nothing checks it.
- The browser has to be able to play the file. A video it cannot open is refused before it is sent.
- The whole file is sent and kept, up to 20 of them for each academy. Nothing is cut out on the server.
