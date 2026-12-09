# Video spike: match data from one fixed camera

Can NorthStar make its own match data from one phone on a tripod? First step: find and follow
every player. Optional dependencies: `pip install -r ml/vision/requirements.txt` (OpenCV,
ONNX Runtime; no PyTorch). The model (YOLOX-s, Apache-2.0) and every clip stay outside the repo:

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

## Graded on SoccerTrack v2 (2026-12-09)

SoccerTrack v2 (CC BY 4.0): fixed panoramic camera, 4096x1080, every frame labelled with all 22
players (no referees). Clip 118577 (training group), first minute, searched at 5 frames a second
(301 frames, 6,622 player boxes). Kept in `D:/northstar-data/vision/soccertrack2`, never in the repo.

| step | recall | precision | ID switches | MOTA | IDF1 |
| --- | --- | --- | --- | --- | --- |
| first run | 0.964 | 0.697 | 211 | 0.513 | 0.521 |
| + drop boxes cut by a tile edge, + pitch outline | 0.952 | 0.863 | 87 | 0.788 | 0.747 |
| + shirt colour in the tracker, tuned gate and thresholds | 0.952 | 0.893 | 61 | 0.828 | 0.841 |

Team split: the 22 labelled players come out 11 and 11, and 99.2% of each player's boxes carry
their usual team. The first version split them 19 and 3: it read the middle of the box, mostly
grass on thin far players, and split on brightness, which follows sun and shade. It now reads
the upper body without green pixels and splits on hue only. The tracker keeps the plain
box-middle colour, which tracked better (IDF1 0.841 against 0.783 with the shirt reading).

Caveats:
- Every setting was tuned on this one minute. The number to quote comes from a clip in the
  test group (118578 or 132877), not yet run.
- The referee is not labelled, so every referee box counts as false (most of the precision left).
- Speed: about 6 s per 4K frame on CPU, so 90 minutes at 5 fps is about 45 hours. ONNX Runtime on
  the GPU is the next fix.

## Smoke test, unlabelled clip

Clip: "Amateurfussball Torschuss von oben" (Wikimedia Commons, CC BY-SA 4.0, Maximilian
Schoenherr), 4K drone straight above, players about 30 px tall, 10 seconds at 5 fps: 9 to 13
boxes a frame for about 11 people, 11 steady tracks, 14 short fragments in a goalmouth crowd,
no boxes on goals or bikes. No answer key, so not graded.
