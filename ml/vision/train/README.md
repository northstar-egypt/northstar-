# Train the ball model on your own PC

The ball model finds the match ball in a video. Version "round 7" is the published one. This kit
rebuilds it, and lets you teach a better one. All commands run from the repository root.

Nothing here goes into the repository: no videos, pictures, marks or models. Keep them in a folder
outside it, called `D:/ball` below.

## 1. Install (about 10 minutes)

```bash
python -m venv ../ball-venv
../ball-venv/Scripts/activate          # Mac or Linux: source ../ball-venv/bin/activate
pip install -r ml/vision/train/requirements.txt
```

With an NVIDIA card, install PyTorch first with the command from https://pytorch.org/get-started.

## 2. Check that your PC can train (about a minute)

```bash
python -m ml.vision.train.practice
```

It draws a small made-up match and runs every step on it. Nothing is downloaded. Stop here and ask if
it does not end with "Every step works on this PC".

## 3. Get the pictures

- **The kit** (21 MB: starting weights, marked balls, tests). Ask the lead for it, and unzip it to
  `D:/ball/kit`.
- **The videos.** SoccerTrack v2, CC BY 4.0. Make a free Hugging Face account, accept the terms on
  https://huggingface.co/datasets/atomscott/soccertrack-v2, make a read token in your settings, then:

```bash
pip install huggingface_hub
hf auth login
hf download atomscott/soccertrack-v2 --repo-type dataset --local-dir D:/ball/soccertrack \
  mot/clips/118577.mp4 mot/clips/118578.mp4 mot/clips/132877.mp4 mot/clips/117093.mp4 \
  mot/clips/118575.mp4 mot/clips/118576.mp4 mot/clips/128057.mp4 mot/clips/128058.mp4
```

That is 2.3 GB. The first three (0.9 GB) are enough for grading. The cut pictures take another 3.5 GB of disk.

## 4. Train round 7 again

```bash
python -m ml.vision.train.patches cut --list D:/ball/kit/patches_round7.csv \
  --clips D:/ball/soccertrack/mot/clips --out D:/ball/patches
python -m ml.vision.train.fit --patches D:/ball/patches --start D:/ball/kit/round1.pth --out D:/ball/mine.pth
python -m ml.vision.train.export --weights D:/ball/mine.pth --out D:/ball/mine.onnx
```

`fit` took 5 minutes an epoch, 77 minutes in all, on the lead's processor with nothing else running,
and 8 minutes an epoch with the PC in use. It uses an NVIDIA card by itself when there is one; we have
not timed that. `--threads 4` leaves room to use the PC.

Expect a result close to the published one, not the same. We ran these steps once from the start:

| | Our rerun | Published round 7 |
|---|---|---|
| Val balls found / false alarms | 0.764 / 0.020 | 0.769 / 0.019 |
| Hard balls found | 26 of 42 | 26 of 42 |
| Hard false alarms per picture | 0.19 | 0.17 |
| New cameras found | 6 of 106 | 5 of 106 |
| Pass F1, all three clips | 0.49 (21 matched, 41 called, 45 real) | 0.51 (21 matched, 38 called, 45 real) |

The pass row uses the pitch map of 2026-12-25; with the one before it was 0.46 and 0.48.

So a new model that differs from round 7 by this little has not shown it is better or worse. One rerun
does not measure the full spread; train twice before claiming a small gain.

## 5. Grade

```bash
python -m ml.vision.train.grade --model D:/ball/mine.onnx --kit D:/ball/kit --clips D:/ball/soccertrack/mot/clips
```

It prints your model next to round 7. Try it on `D:/ball/kit/fab_r7.onnx` first: both columns must be
the same. Add `--only hard,new` to skip the passes, which are the slow part:
the full grade took 20 minutes on the lead's PC with other work running, without them under a minute.

## Making it better

- **More marks help most.** Mark balls with `tools/ball_marker`, then turn the clicks into pictures and
  add them to the cut:

```bash
python -m ml.vision.train.patches marks --marks my_marks.csv --clips D:/ball/soccertrack/mot/clips --out D:/ball/my_list.csv
python -m ml.vision.train.patches cut --list D:/ball/kit/patches_round7.csv --list D:/ball/my_list.csv \
  --clips D:/ball/soccertrack/mot/clips --out D:/ball/patches2
```

- **New cameras are the weak spot** (5 of 106 balls). `kit/patches_newcam.csv` with `--night 0.3` found
  28 of the 54 later balls, but its passes were a little worse, so it was not adopted. It needs two
  more videos, 117092 and 132831 (1.2 GB).
- **What already failed:** labels the model made itself, and treating "far from the answer key" as a
  mistake. See `ml/vision/README.md`.
- If a result is weak, do not stop there: find which balls it misses, write down why, and try a fix.

## Rules

- **Never train on the grading frames.** `patches.py` refuses the ones listed in `HELD_OUT`.
- **Choose on the val numbers, grade once.** Trying many models on the tests and keeping the best makes
  the score look better than it is.
- 128057 and 128058 are in the ball model's training pictures. They only count as unseen for the pass
  rules, never for the ball.
- Report every result, also the bad ones, with the table that `grade` prints.
