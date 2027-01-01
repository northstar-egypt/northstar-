# 0014. Match video as a data source for player profiles

Status: approved 2026-12-19 by the project lead. It replaces point 3 of 0013.
Date: 2026-12-19

## Context

NorthStar exists so talent is found by system, not by chance. Today a youth player only has
data if a coach types it in. `ml/vision` already turns one fixed wide camera into player tracks,
teams, distance and speed in metres, the ball, possession and passes, each graded against
SoccerTrack v2's answer key (ml/vision/README.md). Shown on its own screen that is a match
viewer. Fed into profiles it is the platform's largest source of measurements.

## Decision

1. **Upload.** A coach uploads a match filmed with one wide camera. Processing runs as a job.
2. **Name the players once.** After processing the coach matches each long track to a squad
   player by shirt number. This replaces point 3 of 0013: a track becomes linked to a player
   only through this explicit, audited step, never automatically. Unnamed tracks stay anonymous.
3. **Video stats become measurements.** Per named player and match: distance, high-speed
   distance, sprints, top speed, touches, passes, possession won and lost, a heat map. They are
   stored as ordinary time-series entries in `PerformanceEntry.metrics` under a new
   `video` schema in the football module, so no core table changes.
4. **The rest of the system reads them.**
   - Growth curves and forecasts gain a data point per filmed match.
   - Late bloomer: a player whose speed and involvement climb over seasons while still small.
   - Fraud: physical output that is impossible for the stated age is flagged.
   - Scout search can filter on video metrics ("fastest U15 wingers").
     Built 2026-12-26 for top speed: "U15 wingers, fast on video". It goes by the median of a
     player's top speeds in the matches where he was seen for 20 minutes, a starting point rather
     than a measured bar.
   - Federation oversight shows which academies and regions are filmed and which are not.
5. **Every video number carries its grade.** A metric shows how accurate that metric was on
   graded clips (passes currently F1 0.47 on held-out clips), and a metric below a set bar is
   shown as "not reliable yet", not hidden and not dressed up.
6. **Demo data stays synthetic.** SoccerTrack tracks are attached to synthetic profiles in
   local databases only. No real player data enters the repository.

## Consequences

- Mostly connecting parts that exist: the jobs system, the sport module, profiles, detectors,
  search. The new parts are the upload screen and the naming step.
- Pass and possession numbers are the weakest video metrics; see ml/vision/README.md.

## Progress

- 2026-12-22: point 2 and the first part of point 3. A coach names a tracked player on the match
  video screen, and the clip, its numbers and its accuracy show in that player's file, where a
  scout can start a match report from it. Naming is by choosing from the squad: shirt numbers
  are not read or stored. The numbers are stored under the existing
  `football.video_player.v1` period rather than a new schema. Touches, passes and possession per
  player are not measured yet.
- 2026-12-23: point 1, upload (decision 0017). An uploaded clip belongs to the coach's academy.
- Not built: the forecasts, detectors, search and oversight of point 4.
