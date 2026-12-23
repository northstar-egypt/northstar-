# Video analysis loader

Loads one report from `ml/vision/stats.py` into the `video_analysis` table, so the match video
screen (`/video` in the web app) can show it.

```bash
python -m ml.vision.ball ... --floor 0.3 --sure --out ball.json   # sure passes only, as on the screen
python -m ml.vision.stats --tracks tracks.csv --pitch-map keypoints.json --out report.json [--truth CLIP.txt] \
    [--ball ball.json --ball-model fab_r7.onnx [--ball-events EVENTS.json --ball-track BALL.npz --half 1]]
python -m data.pipelines.video.load --report report.json --source soccertrack --external-id 118577:0-60 \
    --title "SoccerTrack 118577, first minute" --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar
```

The report (`video_analysis.report`, JSON):

| key | what |
| --- | --- |
| `pitch` | length 105, width 68, heatmap cell 5 (metres) |
| `step_seconds` | time between analysed frames |
| `players` | tracks seen at least 30 s: `track`, `team`, `role` (player or keeper), `metrics` (`football.video_player.v1`), `mean_xy`, `heatmap` |
| `teams` | `team`, `own_goal_x`, `metrics` (`football.video_team.v1`), `timeline` (shape once a second), `heatmap` of its outfield players |
| `accuracy` | optional: scores against hand-drawn boxes for this clip (`--truth`) |
| `ball` | optional (`--ball`, from `ml/vision/ball.py`): `path` (seconds, x, y), each team's `possession` share, `passes`, and an `accuracy` block when graded against the match's annotated events |

Every number is checked against the sport module before anything is written. A tracked player is
a track, not a named person: identity can switch when players cross, so nothing is named.

SoccerTrack reports are real footage (anonymised, CC BY 4.0) and stay on your machine and in
your local database. Never commit them.

Coaches say who a tracked player is in the app, never in the file: a report that arrives with a
`named` block is refused. Loading a clip again replaces it and removes the names given on it, with
the numbers they put on players' records, because a new analysis numbers its tracks differently.

## Coaches' own matches

A coach uploads a match on the same screen, after marking the pitch on a still of it (decision 0017).
It waits in the queue until somebody starts the worker, which processes everything waiting and stops:

```bash
python -m data.pipelines.video.work --video-dir ../northstar-video --model yolox_s.onnx \
    --vision-python ../northstar-vision-venv/Scripts/python.exe \
    --database-url postgresql+psycopg://northstar:northstar@localhost:5432/northstar
```

- `--video-dir` is the API's `VIDEO_DIR`. With docker compose that is `northstar-video` beside the
  repository, or `NORTHSTAR_VIDEO_DIR`.
- A 90 minute 4K match takes about 3.3 hours on a GTX 1650 Ti. `--one` stops after one video,
  `--minutes 10` analyses only the start of each.
- Bad pitch marks are found in the first seconds, before any tracking.
- The ball is not looked for, and nothing is graded: the screen says so on every such clip.
