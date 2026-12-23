# 0013. A video_analysis table and the match video screen

Status: approved 2026-12-10 (the schema change, by the project lead); first version built the same day.
Date: 2026-12-10

## Context

`ml/vision` turns fixed-camera match video into player tracks, pitch metres, physical numbers
and team shape (ml/vision/README.md). Coaches and scouts need to see that, which means storing
it. The numbers are per clip, per tracked player and per team, and more will follow (ball,
passes). A tracked player is not a known person: tracks can swap identity when players cross.

## Decision

1. A sport-agnostic `video_analysis` table (docs/schema.md, "VideoAnalysis"): one row per
   analysed stretch of video, an optional link to a `match`, and the report as JSON.
2. The report's numbers are validated by a new `videoPeriods` section of the sport module
   (`football.video_player.v1`, `football.video_team.v1`), kept apart from player and team
   periods so nothing that lists a player's records meets a track. A new video statistic is a
   config change.
3. (Replaced by 0014.) Tracks are never linked to player records. That needs identity that survives a whole match,
   which the tracker does not have yet.
4. Every report carries the accuracy measured on that clip against hand-drawn boxes when there
   are any, and the screen shows it. An ungraded clip says so.
5. The demo data is SoccerTrack v2 (CC BY 4.0, University of Tsukuba matches). It is loaded into
   local databases only, never committed. The repository holds no video and no report.
6. Coaches, scouts and federation staff may read it; player accounts may not.

## Consequences

- The screen at `/video` draws from config: every number's name and unit come from the module.
- Loading is one command per clip (data/pipelines/video/README.md).
- Open: linking a clip to a `match` row needs matches for the filmed teams; SoccerTrack's are
  not in our data, so `match_id` is empty for now.
