# Ball marker

Hand marks for the ball detector. The detector misses the ball most when it is at a player's feet,
and SoccerTrack's answer-key ball is about 20 px off there, so people click the real ball. Marks
are used to teach the detector (training minutes) and to grade it (frames no model trained on).

The pictures and marks are SoccerTrack video (CC BY 4.0). They stay outside the repository and
are shared by zip, never committed.

## For teammates: marking a batch

You need Python 3.9 or newer (python.org). Nothing else to install.

1. Unzip the batch you were sent (for example `batch_3.zip`) anywhere.
2. Double-click `start_marking.bat` (Windows), or run `python mark.py mark --out .` inside the
   folder. A page opens in your browser.
3. Click the centre of the ball. If you can't see it, press **N**. Off the pitch or not on screen:
   **O**. Keys **1** and **3** show 4 frames earlier and later; **2** goes back. **B** undoes.
   The yellow ring is only a rough hint; click where the ball really is.
4. Only click a ball you can see, even a part of it. Don't guess where it should be: a guess
   teaches the detector wrong. When unsure, press N.
5. When the page says all done, send back `marks.csv` from the folder, renamed with your name
   (for example `marks_sara.csv`).

Every click is saved at once, so you can close the tab and continue later. Keys work on any
keyboard layout, including Arabic. A batch of about 77 pictures takes 30 to 40 minutes.

Every batch shares the same 10 pictures, so we can measure how much we agree with each other.

## For the lead: preparing and collecting

Uses the repo's vision venv and the clips in `D:/northstar-data/vision/soccertrack2`.

```bash
python tools/ball_marker/mark.py prepare --data D:/northstar-data/vision/soccertrack2 \
    --out D:/northstar-data/vision/ball_marking_team --count 770 --gap 15 \
    --clips 117092,117093,118575,118576,128057,128058,132831
python tools/ball_marker/mark.py split --out D:/northstar-data/vision/ball_marking_team --people 9
#   send batches/batch_N.zip to each person, collect their marks files into returned/
python tools/ball_marker/mark.py merge --out D:/northstar-data/vision/ball_marking_team returned/*.csv
```

`merge` keeps a picture marked by more than one person only if they agree (same answer, clicks
within 6 px, averaged); it prints the agreement and every disagreement.

Clips 117092 and 132831 (a different camera, one a night match) are the test: their marks are only
ever used to grade, never to train. The other five are for training. `prepare` works with any
frame size.

A clip's half and start frame inside the half (the `CLIPS` table in `mark.py`) are not published
by SoccerTrack. They were found by sliding the hand-drawn players along the answer-key ball until
players stand on it at event frames; the search lands within 7 frames on the three clips we knew.
