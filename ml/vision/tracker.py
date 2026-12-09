"""Link player boxes from frame to frame: one id per player for as long as they are seen.

A small tracker of our own (no extra dependency), in the spirit of SORT and ByteTrack:
- each track predicts where its player will be next from its last move (constant velocity);
- new boxes are matched to predictions by the Hungarian method on centre distance, measured in
  box heights so it works for near and far players alike; confident boxes are matched first,
  then weaker ones to the tracks still unmatched (ByteTrack's idea: a player half hidden by
  another scores low but is still the same player);
- a match farther than `gate` box heights is refused; an unmatched confident box starts a track;
  a track unseen for `patience` searched frames ends;
- optionally, shirt colour joins the cost (`colour_weight`): each track keeps a running mean
  colour, so two players of different teams who cross are not swapped.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass
class _Track:
    id: int
    box: np.ndarray
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(2))
    missed: int = 0
    colour: np.ndarray | None = None

    def centre(self) -> np.ndarray:
        return (self.box[:2] + self.box[2:]) / 2

    def predicted(self) -> np.ndarray:
        return self.centre() + self.velocity * (self.missed + 1)


class Tracker:
    def __init__(self, gate: float = 1.5, patience: int = 10, high: float = 0.5, low: float = 0.2,
                 colour_weight: float = 0.0, colour_scale: float = 20.0) -> None:
        self.gate, self.patience, self.high, self.low = gate, patience, high, low
        self.colour_weight, self.colour_scale = colour_weight, colour_scale
        self.tracks: list[_Track] = []
        self._next = 1

    def _match(self, tracks: list[_Track], boxes: np.ndarray,
               colours: np.ndarray | None = None) -> list[tuple[int, int]]:
        if not tracks or not len(boxes):
            return []
        centres = (boxes[:, :2] + boxes[:, 2:]) / 2
        heights = np.maximum(boxes[:, 3] - boxes[:, 1], 1.0)
        predicted = np.array([t.predicted() for t in tracks])
        cost = np.linalg.norm(predicted[:, None, :] - centres[None], axis=2) / heights[None]
        if self.colour_weight and colours is not None:
            known = np.array([t.colour is not None for t in tracks])
            if known.any():
                mean = np.array([t.colour if t.colour is not None else np.zeros(3) for t in tracks])
                gap = np.linalg.norm(mean[:, None, :] - colours[None], axis=2) / self.colour_scale
                gap = np.where(known[:, None] & np.isfinite(gap), gap, 0.0)
                cost = cost + self.colour_weight * gap
        rows, cols = linear_sum_assignment(cost)
        return [(r, c) for r, c in zip(rows, cols) if cost[r, c] <= self.gate]

    def update(self, boxes: np.ndarray, scores: np.ndarray,
               colours: np.ndarray | None = None) -> list[tuple[int, np.ndarray, float]]:
        """Boxes and scores (and optionally shirt colours) of one searched frame ->
        (track id, box, score) for every match."""
        boxes = np.asarray(boxes, dtype=float).reshape(-1, 4)
        scores = np.asarray(scores, dtype=float)
        if colours is not None:
            colours = np.asarray(colours, dtype=float).reshape(-1, 3)
        out: list[tuple[int, np.ndarray, float]] = []
        seen: set[int] = set()
        used: set[int] = set()
        open_tracks = list(self.tracks)
        strong = np.flatnonzero(scores >= self.high)
        weak = np.flatnonzero((scores >= self.low) & (scores < self.high))
        for idx in (strong, weak):
            sub = colours[idx] if colours is not None else None
            for r, c in self._match(open_tracks, boxes[idx], sub):
                track, k = open_tracks[r], int(idx[c])
                step = ((boxes[k, :2] + boxes[k, 2:]) / 2 - track.centre()) / (track.missed + 1)
                track.velocity = 0.5 * track.velocity + 0.5 * step
                self._blend_colour(track, colours, k)
                track.box, track.missed = boxes[k], 0
                seen.add(track.id)
                used.add(k)
                out.append((track.id, boxes[k], float(scores[k])))
            open_tracks = [t for t in open_tracks if t.id not in seen]
        for track in self.tracks:
            if track.id not in seen:
                track.missed += 1
        self.tracks = [t for t in self.tracks if t.missed <= self.patience]
        for k in strong:  # a confident box no track claimed is a new player
            if int(k) not in used:
                track = _Track(self._next, boxes[k])
                self._blend_colour(track, colours, int(k))
                self._next += 1
                self.tracks.append(track)
                out.append((track.id, boxes[k], float(scores[k])))
        return out

    @staticmethod
    def _blend_colour(track: _Track, colours: np.ndarray | None, k: int) -> None:
        if colours is None or not np.isfinite(colours[k]).all():
            return
        track.colour = colours[k].copy() if track.colour is None else 0.9 * track.colour + 0.1 * colours[k]
