"""Temporal confirmation + smoothing of detections.

A detection only becomes a 'confirmed' track after it appears in
`confirm` of the last 5 frames, and its centre is passed through the
moving-average + deadband filter (Paper 1). This stops one noisy frame
from moving the arm.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ..control.filters import TargetFilter
from .detection import Detection


@dataclass
class Track:
    track_id: int
    cls: str
    centre: tuple[float, float]
    box: tuple[float, float, float, float]
    conf: float
    hits: deque = field(default_factory=lambda: deque(maxlen=5))
    missed: int = 0
    filt: TargetFilter | None = None

    @property
    def confirmed(self) -> bool:
        return sum(self.hits) >= 3


class Tracker:
    def __init__(self, window: int = 5, deadband: float = 6.0, confirm: int = 3, gate_px: float = 45.0,
                 drop_after: int = 15):
        self.window, self.deadband, self.confirm = window, deadband, confirm
        self.gate, self.drop_after = gate_px, drop_after
        self.tracks: dict[int, Track] = {}
        self._next = 1

    def update(self, dets: list[Detection]) -> list[Track]:
        unmatched = list(range(len(dets)))
        for tr in self.tracks.values():
            best, best_d = None, self.gate
            for i in unmatched:
                d = dets[i]
                if d.cls != tr.cls:
                    continue
                dist = ((d.centre[0] - tr.centre[0]) ** 2 + (d.centre[1] - tr.centre[1]) ** 2) ** 0.5
                if dist < best_d:
                    best, best_d = i, dist
            if best is not None:
                d = dets[best]
                unmatched.remove(best)
                tr.centre = tr.filt.update(d.centre)
                tr.box, tr.conf = d.box, d.conf
                tr.hits.append(1)
                tr.missed = 0
            else:
                tr.hits.append(0)
                tr.missed += 1
        for i in unmatched:
            d = dets[i]
            f = TargetFilter(self.window, self.deadband)
            c = f.update(d.centre)
            tr = Track(self._next, d.cls, c, d.box, d.conf, filt=f)
            tr.hits.append(1)
            self.tracks[self._next] = tr
            self._next += 1
        for tid in [t for t, tr in self.tracks.items() if tr.missed > self.drop_after]:
            del self.tracks[tid]
        return list(self.tracks.values())

    def reset(self) -> None:
        self.tracks.clear()
