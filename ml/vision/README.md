# Video spike: match data from one fixed camera

Can NorthStar make its own match data from one phone on a tripod? First step: find and follow
every player. Optional dependencies, in their own environment outside the repo (the GPU build of
ONNX Runtime replaces the plain one that the API uses): `python -m venv ../northstar-vision-venv`,
then `../northstar-vision-venv/Scripts/pip install -r ml/vision/requirements.txt` (OpenCV, SciPy,
ONNX Runtime for DirectML; no PyTorch). The detector uses the graphics card when it can. The model (YOLOX-s, Apache-2.0) and every clip stay outside the repo:

```bash
curl -L -o D:/northstar-data/vision/models/yolox_s.onnx \
  https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx
python -m ml.vision.track --video CLIP --model D:/northstar-data/vision/models/yolox_s.onnx \
  --out tracks.csv --fps 5 --seconds 10 --region x1,y1,x2,y2
```

- `detect.py`: people in a frame, searched in 640 px tiles at full resolution, so small far players are kept.
- `tracker.py`: our own tracker (constant velocity, Hungarian matching on centre distance in box
  heights, weak boxes continue tracks but never start them).
- `track.py`: detect, track, split two teams by shirt colour; writes one row per player and frame.
- `evaluate.py`: recall, precision, ID switches, MOTA and IDF1 against MOT-format truth.
- `evaluate_whole.py`: the same, minute by minute over whole clips, and error causes (see Whole clips).

## Graded on SoccerTrack v2 (2026-12-09)

SoccerTrack v2 (CC BY 4.0): fixed panoramic camera, 4096x1080, every frame labelled with all 22
players (no referees). Clip 118577 (training group), first minute, searched at 5 frames a second
(301 frames, 6,622 player boxes). Kept in `D:/northstar-data/vision/soccertrack2`, never in the repo.

| step | recall | precision | ID switches | MOTA | IDF1 |
| --- | --- | --- | --- | --- | --- |
| first run | 0.964 | 0.697 | 211 | 0.513 | 0.521 |
| + drop boxes cut by a tile edge, + pitch outline | 0.952 | 0.863 | 87 | 0.788 | 0.747 |
| + shirt colour in the tracker, tuned gate and thresholds | 0.952 | 0.893 | 61 | 0.828 | 0.841 |

### Test clip, nothing tuned on it

Clip 118578 (test group): same ground and camera, but a night match under floodlights, blue
against white. Same settings and the same pitch outline, first minute, 6,622 player boxes.

| clip | recall | precision | ID switches | MOTA | IDF1 |
| --- | --- | --- | --- | --- | --- |
| 118577, tuned on it | 0.952 | 0.893 | 61 | 0.828 | 0.841 |
| **118578, test** | **0.932** | **0.814** | **97** | **0.705** | **0.804** |

The test clip is the number to quote. It drops most in precision (night, a referee in black).

### Team split

| version | 118577 | 118578 |
| --- | --- | --- |
| middle of the box, all of Lab, seeded at extremes | 19 / 3 | not run |
| upper body without grass, hue only, seeded at extremes | 11 / 11 | 21 / 1 (failed) |
| + every pair tried as seeds, smallest spread wins | 10 / 12 | 10 / 12 |

In the last row all 20 outfield players are on the right team in both clips (checked by shirt
colour per labelled player), and each player keeps one team in over 99% of boxes. The two
goalkeepers wear neither team's colour and both land in one group; giving each keeper to the
team whose goal they stand in is the next step. Honest note: the seeding fix was made after the
test clip's 21 / 1 failure (the red goalkeeper took a group alone), so the team split is no
longer an untouched test result there; clip 132877 would be a clean check. Tracking numbers are
untouched by it.

### Goalkeepers and officials

`roles()` marks tracks whose shirt matches neither team: at each end the longest one is the
goalkeeper, the rest (referee, staff by the touchline) are officials and are not counted as
players. A shirt is odd when it is more than 4 team spreads from both teams' colour, each Lab
axis scaled by that team's own spread (4 chosen on 118577 from 3, 4, 5, 6, 8, 10).

| clip | recall | precision | ID switches | MOTA | IDF1 |
| --- | --- | --- | --- | --- | --- |
| 118577, before | 0.952 | 0.893 | 61 | 0.828 | 0.841 |
| 118577, with roles | 0.915 | 0.993 | 54 | 0.900 | 0.889 |
| 118578, before | 0.932 | 0.814 | 97 | 0.705 | 0.804 |
| **118578, with roles** | **0.884** | **0.990** | **78** | **0.863** | **0.867** |

Both keepers are found on both clips (over 99% of their boxes are labelled players). The cost is
recall: 19% to 26% of the boxes marked official are real players, mostly far players whose shirt
reads dark. Honest notes:
- Two rules were tried first and lost: one fixed colour radius (on 118578 it marked blue players
  as officials, recall 0.750) and a radius scaled by each team's overall spread (it marked almost
  nobody, MOTA 0.707). The per-axis rule was designed after looking at 118578's colours, so
  118578 is no longer an untouched test; clip 132877 is the clean check.
- Which team a keeper joins (the team standing nearer that goal on average) cannot be graded:
  the labels carry no teams.
### Clean check on clip 132877

Clip 132877 (test group, never looked at before this run): daytime, blue against white, same
camera and outline. Settings frozen as in #166.

| clip 132877 | recall | precision | ID switches | MOTA | IDF1 | team split (22 players) |
| --- | --- | --- | --- | --- | --- | --- |
| without roles | 0.947 | 0.843 | 111 | 0.753 | 0.760 | 21 / 1 (failed) |
| **with roles, as frozen: the clean number** | **0.947** | **0.870** | **106** | **0.789** | **0.773** | 21 / 1 (failed) |
| + odd-shirt group set aside, then refit (made after seeing this clip) | 0.946 | 0.994 | 100 | 0.925 | 0.827 | 10 / 10 + one keeper each |

The team split failed: here blue and white differ mostly in brightness, which the split leaves
out, and only a little in hue, so the yellow goalkeeper was the most different shirt and took a
group alone (the every-pair seeding from 118578 did not prevent it). Fix: a group holding under
20% of the players is an odd shirt, not a team; it is set aside and the split refitted. With the
teams right, the official filter works too (staff by the touchline no longer sit inside a team
that blends blue and white). Clips 118577 and 118578 do not change at all. Clip 132877 is now
seen; the challenge group (128057, 132831) is the next clean check.


## Smoke test, unlabelled clip

Clip: "Amateurfussball Torschuss von oben" (Wikimedia Commons, CC BY-SA 4.0, Maximilian
Schoenherr), 4K drone straight above, players about 30 px tall, 10 seconds at 5 fps: 9 to 13
boxes a frame for about 11 people, 11 steady tracks, 14 short fragments in a goalmouth crowd,
no boxes on goals or bikes. No answer key, so not graded.

## Whole clips

The tables above grade the first minute of each clip. This section is for the rest of it: every
minute on its own, and what causes the errors. **Not run yet: there are no numbers here until it
is.** It measures the tracker as it is on `main`; no setting changes because a minute looks bad.

1. Track each whole clip (118577, 118578, 132877) with the frozen settings: 5 frames a second, the
   same pitch outline and search region as the published runs, no `--seconds`.

   ```bash
   python -m ml.vision.track --video CLIP.mp4 --model yolox_s.onnx --fps 5 \
     --region 0,40,4096,800 --pitch pitch_118577.json --cache CLIP_det5.npz --out CLIP_whole.csv
   ```

2. Score every minute. This writes `ml/vision/whole_clips.json` (totals only) and prints the table.

   ```bash
   python -m ml.vision.evaluate_whole score --out ml/vision/whole_clips.json \
     --clip 118577 118577.txt 118577_whole.csv --clip 118578 118578.txt 118578_whole.csv \
     --clip 132877 132877.txt 132877_whole.csv
   ```

3. Draw 100 errors at random from the three clips together, into a folder outside the repo. Look
   at each picture and write one cause in `errors.csv`: `bunched`, `far_touchline`,
   `referee_or_staff`, `shadow_or_floodlight` or `other` (say what in `note`). If two apply, take
   the one without which the error would not have happened. `marked_official` says a missed player
   was seen but called an official, which is the role rule and not the detector.

   ```bash
   python -m ml.vision.evaluate_whole sample --out-dir ../northstar-errors \
     --clip ... (as above) --video 118577 118577.mp4 --video 118578 118578.mp4 --video 132877 132877.mp4
   python -m ml.vision.evaluate_whole count --sheet ../northstar-errors/errors.csv \
     --results ml/vision/whole_clips.json
   ```

4. Draw the thesis figures (`docs/figures/tracker-*.svg`): `python -m ml.figure_tracker`.

How to read the numbers:

- Minute 1 is frames 0 to 1500, as in the published runs. IDF1 pairs players and tracks within
  each minute, so the whole-clip IDF1 is usually lower than the minutes. ID switches are followed
  across the whole clip, so the minutes add up to the total.
- Teams and officials are decided from whole tracks, so minute 1 of a whole-clip run need not
  equal the published first-minute run. The published numbers above stay as they are; show both.
- On 132877 the current code includes the team-split fix made after seeing that clip, so compare
  its minute 1 with the last row of that table (0.946 / 0.994 / 100 / 0.925 / 0.827), not with the
  clean number.

## Pitch metres and match stats

`pitch.py` maps pixels to metres from points marked once per camera (JSON `"(x,y)": [u, v]`,
the format of SoccerTrack's `raw/<match>_keypoints.json`, kept outside the repo).
`stats.py` turns tracks into per-player and per-team numbers; `evaluate_stats.py` grades them:

```bash
python -m ml.vision.stats --tracks tracks.csv --pitch-map keypoints.json --out report.json [--truth CLIP.txt]
python -m ml.vision.evaluate_stats --truth CLIP.txt --tracks tracks.csv --pitch-map keypoints.json
```

`report.json` is what the match video screen shows (`/video`; load it with
`data/pipelines/video`). With `--truth` it carries that clip's measured accuracy, which the
screen shows next to the numbers.

### Pitch map

A homography plus a thin-plate spline on what it leaves over, because the stitched panorama
bends straight lines. Error in metres at marked points left out of the fit (clip 118577, 65 points):

| fit | median | 90th pct | worst |
| --- | --- | --- | --- |
| homography alone, each point left out | 6.5 | 10.2 | 14.3 |
| **homography + spline, each point left out** | **1.1** | **3.6** | **7.3** |
| homography + spline, fitted on 14 corner and box points only | 5.2 | 7.5 | 9.6 |
| fitted on 118577, used on 118578 (same camera, another match) | 0.3 | 1.0 | 2.7 |
| fitted on 118577, used on 132877 | 1.1 | 2.2 | 2.8 |

So a fixed camera needs one careful setup (points along every line), then holds across matches.
A quick four-corner setup is not enough for speeds or shape.

### Stats against the hand-drawn boxes

Per player: distance, metres per minute, top speed, sprints (at least 1 s above 7 m/s), heatmap.
Per team and frame: width, depth, compactness, defensive-line height (deepest outfield player to
own goal line). Both sides use the same pitch map, smoothing and 5 frames a second, so this
measures what detection and tracking cost. First minute of each clip, tracks from `track.py`:

| | 118577 | 118578 | 132877 |
| --- | --- | --- | --- |
| distance per labelled player, median error | 1.6% | 1.9% | 2.5% |
| distance, 90th percentile error | 9.5% | 10.8% | 10.6% |
| top speed, median error | 0.14 m/s | 0.09 m/s | 0.07 m/s |
| distance per our track (identity mistakes included), median error | 1.5% | 2.5% | 2.2% |
| team width / depth, median error | 0.20 / 0.07 m | 0.86 / 0.28 m | 0.31 / 0.17 m |
| defensive-line height, median error | 0.02 m | 0.12 m | 0.05 m |

Caveats:
- **Smoothing sets the level, and nothing here measures it independently.** Even the hand-drawn
  boxes jitter: unsmoothed at 25 frames a second they give top speeds of 26 to 47 m/s. With 1 s
  smoothing the labelled players run 129 to 140 m a minute with a median top speed of 6 to 8 m/s;
  with 2 s, 118 to 129 m and 5 to 6 m/s, in line with published match data. 2 s is the default,
  chosen on that physical ground, not on a measurement. GPS or provider tracking would settle it.
- The far corner is the weak spot: a few pixels there are metres, so paths zig-zag and a far
  sprint can be overstated.
- Team labels for the hand-drawn players come from our own split (the labels carry no teams), and
  the 132877 tracks include the team-split fix from #167.

## The ball and passes (2026-12-13): not good enough to show yet

`detect.py` keeps COCO "sports ball" candidates from the same pass as the players; `ball.py` drops
spare balls (still for 20% of frames), candidates on people off the pitch (the assistant
referee's flag was the main false ball) and on the upper two thirds of any person (shirts and
heads), links the rest into one path (dynamic programming under a 40 m/s limit), gives possession
to the nearest player's feet, and calls a pass when possession moves within a team in 4 s.
`evaluate_ball.py` grades it against SoccerTrack's own answer key (12-class events and ball track).

```bash
# ball candidates at 25 frames a second (the tracks it writes are not used)
python -m ml.vision.track --video CLIP.mp4 --model yolox_s.onnx --fps 25 --seconds 60 \
  --region 0,40,4096,800 --pitch pitch_118577.json --cache CLIP_det25_60s.npz --out unused.csv
python -m ml.vision.ball --cache CLIP_det25_60s.npz --tracks CLIP_tracks.csv \
  --pitch-map raw/CLIP_keypoints.json --pitch pitch_118577.json --out CLIP_ball.json
python -m ml.vision.evaluate_ball --ball CLIP_ball.json --tracks CLIP_tracks.csv \
  --events answer_key/CLIP_12_class_events.json --ball-track answer_key/CLIP_1st_ball.npz --half 1
```

`CLIP_tracks.csv` is the published 5 frames a second run above. The answer key does not say where
each clip starts; matching the hand-drawn players to the ball track at event frames puts all three
clips at frame 9000 (6:00) of a half: 118577 and 132877 the first half, 118578 the second (46% to
66% of events within 2 m at that offset, about 20% at any other).

First minute of each clip, settings chosen before grading (a grid on 118577 was flat, 0.30 to 0.36):

| clip | ball seen at events | ball error (median) | possession team right | passes (true / ours / matched) | F1 |
| --- | --- | --- | --- | --- | --- |
| 118577, tuned | 28% | 2.7 m | 67% of 15 | 13 / 6 / 3 | 0.32 |
| 118578, test | 22% | 4.9 m | 89% of 9 | 14 / 4 / 1 | 0.11 |
| 132877, test | 10% | 2.5 m | 89% of 9 | 18 / 2 / 1 | 0.10 |

When the ball is seen, its place and the team on it are mostly right; it is seen at too few of the
moments that matter, mostly with the ball at a player's feet, so most passes are missed. Not shown
on any screen.

### A football ball detector, taught on hand-marked frames (2026-12-13)

`ballnet.py` swaps YOLOX's ball candidates for FootAndBall's (MIT, VISAPP 2020; its ball part
exported to ONNX, so no PyTorch at run time), fine-tuned on SoccerTrack. Run it on track.py's
cache, then ball.py with `--floor 0.3`:

```bash
python -m ml.vision.ballnet --video CLIP.mp4 --model fab_r6b.onnx --cache CLIP_det25_60s.npz \
  --region 0,40,4096,800 --out CLIP_fab_60s.npz
python -m ml.vision.ball --cache CLIP_fab_60s.npz --floor 0.3 --tracks CLIP_tracks.csv \
  --pitch-map raw/CLIP_keypoints.json --pitch pitch_118577.json --out CLIP_ball.json
```

The model `fab_r6b.onnx` (0.7 MB) is a release asset of this repo, kept outside it like YOLOX.

Graded on two things no model trained on: 42 balls hand-marked at players' feet in the first
70 s of 118578 and 132877 (with `tools/ball_marker`; found = a candidate scoring 0.3 or more
within 8 px of the click, false alarms counted in a 640x360 picture around it), and passes in
the first minute of all three clips. Each step's setting was chosen on training minutes first.

| model | what changed | hard balls found | false alarms per picture | pass F1 118577 / 118578 / 132877 | pass F1, all three |
| --- | --- | --- | --- | --- | --- |
| YOLOX (above) | general detector, COCO "sports ball" | 7% | 0.06 | 0.32 / 0.11 / 0.10 | 0.18 |
| FootAndBall, round 2 | fine-tuned with labels where YOLOX agreed with the answer key | 17% | | 0.29 / 0.08 / 0.27 | |
| round 3 | + 290 automatic labels with the ball at a player's feet | 31% | | 0.35 / 0.15 / 0.43 | 0.32 |
| round 4, dropped | + labels round 3 made itself | 29% | | lost on validation | |
| round 5 | + 167 hand marks from training minutes, weighted 3x | 62% | 0.27 | 0.34 / 0.36 / 0.48 | 0.39 |
| round 6, dropped | + 5 new grounds labelled by round 5, with "far from the answer key" as negatives | 48% | 0.08 | 0.35 / 0.46 / 0.40 | 0.40 |
| **round 6b** | round 6 without those negatives | **62%** | **0.08** | **0.46 / 0.36 / 0.44** | **0.42** |

Blank cells were not measured. "All three" pools the passes (18 of 45 matched for round 6b,
41 called). Possession on the right team rose to 76% / 85% / 83%.

- What helped most was hand marks. Automatic labels cannot teach the hard frames, because the
  answer-key ball is about 20 px off exactly there.
- What hurt: labels a model makes about itself (round 4), and treating "far from the answer-key
  ball" as a mistake (round 6). The answer key is a straight line between events, so it is
  metres off while the ball is in the air, and the model learned to stay quiet on real balls.
- About 15 passes per clip: one pass moves a clip's F1 by about 0.1, so read the pooled column.
  The test minutes have now been graded many times. A fresh test is being hand-marked on two
  matches no model has seen (117092 and 132831, a different camera).
- Still not shown on any screen: 4 passes in 10 are found. More hand marks are the next step.
- TODO: the fine-tuning scripts are not in the repo yet; only the trained model is published.

## Speed

ONNX Runtime with DirectML (Windows, any graphics card, no CUDA install) on a GTX 1650 Ti (4 GB):

| | per 4K frame | one minute of video at 5 fps | a 90-minute match |
| --- | --- | --- | --- |
| CPU | about 6 s | about 30 min | about 45 h |
| **GPU (DirectML)** | **0.32 s** | **131 s** | **about 3.3 h** |

Same boxes on both (20 frames compared: every CPU box found again at IoU 0.9 or more), and the
same tracking scores on 118578 to the last digit. Of the 131 s, about 95 s is the detector, 11 s
decoding the video, 1 s shirt colours. The model takes one 640 px tile at a time, so 16 tiles a
frame is the cost; searching only tiles that touch the pitch outline would be the next saving.
