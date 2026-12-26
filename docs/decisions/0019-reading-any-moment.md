# 0019: Reading any moment of a match video

Date: 2026-12-25. Status: accepted.

## The problem

The match video screen explained every marked pass as if it had opened the other team up. A safe pass between
two centre backs got the same "nobody closed them down" as a through ball before a goal.

## What we decided

- **The verdict comes first.** Opened them up, still dangerous, a step forward, nothing broke, or not sure. Pressure
  and the run are explained only when the moment was dangerous.
- **Danger is a small fitted model**, the chance of a shot in the next 10 seconds, not a rule we made up. It is a
  logistic regression, so the API needs no new library.
- **The weights are fitted on StatsBomb open data** (World Cup 2022), like our expected goals model. No match or player
  data from it is in the repo or on a screen.
- **The second click says what happened.** A teammate is a pass, the same player a run, an opponent a lost ball.
- **A shaky click gets no verdict.** If moving the marks slightly changes the answer, the screen says so.
- **A number that failed its check is not shown.** `ml/vision/README.md` lists what was left out.

- **The 3D replay uses three.js** (`apps/web/lib/pitch-scene.ts`), loaded only when it is opened. Hand-drawn shapes looked
  poor, and lights, shadows and a turning camera are not worth writing ourselves. Positions, speeds and kit
  colours are measured. Poses are not.

## Not done yet

Saving marks and "was this right?" (needs a table), set pieces, ground or air passes, and totals per player.
Expected goals and assists for a player need every shot marked or found, so they wait for that.
