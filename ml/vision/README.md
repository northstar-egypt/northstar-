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

## Smoke test (2026-12-09), not yet graded

Clip: "Amateurfussball Torschuss von oben" (Wikimedia Commons, CC BY-SA 4.0, Maximilian
Schoenherr), 4K, drone straight above, players about 30 px tall. 10 seconds at 5 frames a second.

| what | result |
| --- | --- |
| people in view (counted by eye) | about 11, two of them off the pitch |
| boxes per frame | 9 to 13, median 11 |
| tracks covering at least 39 of 50 frames | 11 |
| short fragments (14 frames or fewer) | 14, mostly in the crowd at the left goal |
| speed on CPU | about 7 s per 4K frame |

No boxes on goals or bikes. Not graded: this clip has no answer key, so tracking accuracy and the
team split are unmeasured. Next: SoccerTrack v2 (CC BY 4.0, fixed panoramic camera, hand-drawn
boxes) to measure detection recall and identity switches; then fixes for the fragments (shirt
colour in the matching cost, 10 frames a second in crowds) and onnxruntime-gpu for speed.
