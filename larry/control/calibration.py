"""Camera pixel <-> table-plane (cm) mapping via a homography.

This is how "I see the red tab at pixel (u,v)" becomes "move the arm to (x,y)".
Calibrate on the real setup by placing a marker at >= 4 known table positions
and clicking it in the camera image (larry/tools/calibrate.py).
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

# Default mapping used by the simulated camera: a camera looking down at the
# table in front of the arm, with mild perspective (far edge wider).
DEFAULT_PIXELS = [(0, 0), (640, 0), (640, 480), (0, 480)]
DEFAULT_TABLE = [(-24.0, 30.0), (24.0, 30.0), (16.0, 6.0), (-16.0, 6.0)]


class Calibration:
    def __init__(self, pixels, table, source: str = "default-sim"):
        self.pixels = [tuple(map(float, p)) for p in pixels]
        self.table = [tuple(map(float, p)) for p in table]
        self.source = source
        H, _ = cv2.findHomography(np.array(self.pixels, np.float32), np.array(self.table, np.float32))
        if H is None:
            raise ValueError("calibration points are degenerate")
        self.H = H
        self.Hinv = np.linalg.inv(H)

    def pixel_to_table(self, u: float, v: float) -> tuple[float, float]:
        p = self.H @ np.array([u, v, 1.0])
        return float(p[0] / p[2]), float(p[1] / p[2])

    def table_to_pixel(self, x: float, y: float) -> tuple[float, float]:
        p = self.Hinv @ np.array([x, y, 1.0])
        return float(p[0] / p[2]), float(p[1] / p[2])

    def reprojection_error_cm(self) -> float:
        errs = [np.hypot(*(np.array(self.pixel_to_table(*px)) - np.array(tb)))
                for px, tb in zip(self.pixels, self.table)]
        return float(np.mean(errs))

    # ------------------------------------------------------------ io
    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(
            {"pixels": self.pixels, "table_cm": self.table, "source": self.source}, indent=2))

    @classmethod
    def load(cls, path: str | Path | None) -> "Calibration":
        if path and Path(path).exists():
            d = json.loads(Path(path).read_text())
            return cls(d["pixels"], d["table_cm"], d.get("source", "file"))
        return cls(DEFAULT_PIXELS, DEFAULT_TABLE, "default-sim")
