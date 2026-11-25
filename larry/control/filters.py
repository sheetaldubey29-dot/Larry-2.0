"""Input conditioning, following Paper 1 (Narayanan & Reddy, IJERT 2015):
a moving-average filter plus a dead zone, so that only deliberate changes
reach the servos. Applied here to camera targets, which jitter frame to frame
the same way a shaky hand does.
"""
from __future__ import annotations

from collections import deque
from typing import Sequence


class MovingAverage:
    def __init__(self, window: int):
        if window < 1:
            raise ValueError("window must be >= 1")
        self.window = window
        self._buf: deque[tuple[float, ...]] = deque(maxlen=window)

    def reset(self) -> None:
        self._buf.clear()

    def update(self, value: Sequence[float]) -> tuple[float, ...]:
        self._buf.append(tuple(float(v) for v in value))
        n = len(self._buf)
        return tuple(sum(v[i] for v in self._buf) / n for i in range(len(self._buf[0])))


class Deadband:
    """Hold the output until the input moves more than `threshold` (Euclidean)."""

    def __init__(self, threshold: float):
        self.threshold = threshold
        self._held: tuple[float, ...] | None = None

    def reset(self) -> None:
        self._held = None

    def update(self, value: Sequence[float]) -> tuple[float, ...]:
        v = tuple(float(x) for x in value)
        if self._held is None:
            self._held = v
            return v
        dist = sum((a - b) ** 2 for a, b in zip(v, self._held)) ** 0.5
        if dist > self.threshold:
            self._held = v
        return self._held


class TargetFilter:
    """Moving average followed by dead band."""

    def __init__(self, window: int, deadband: float):
        self.ma = MovingAverage(window)
        self.db = Deadband(deadband)

    def reset(self) -> None:
        self.ma.reset()
        self.db.reset()

    def update(self, value: Sequence[float]) -> tuple[float, ...]:
        return self.db.update(self.ma.update(value))
