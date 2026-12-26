# 0020: Saved moments and player totals

Date: 2026-12-26. Status: Accepted.

## Problem

A moment read on the match video (decision 0019) was gone when the page closed. A coach could not build up what
a player did over a match, and nobody could tell us when an answer was wrong.

## Decision

- **A small table, `video_mark`.** It holds the marks (who, who next, when), the reading, and whether the
  author agreed. The browser sends only the marks. The server reads them itself, so no number can be typed in.
- **Shared inside the organisation.** Colleagues see each other's moments. Only the author changes or removes one.
- **Totals per player**: passes, runs, lost balls, shots, metres forward, xG, xA and threat added.
  - xA is the xG of a shot by the receiver within 10 seconds of the pass, a run in between allowed.
  - Threat added is the change in the chance of a shot. A "not sure" adds nothing.
  - The same moment saved by two people counts once. One called wrong is left out.
- **Totals stay on the video page.** They cover the saved moments, not the match, so they are not written to the
  player's record.

## Not done yet

- **Finding the moments by itself.** The ball is found in too few frames, so somebody still has to mark them.
- **Learning from "wrong" answers.** They are stored. There are too few to train on, and a person's opinion is not
  the same as what happened.
