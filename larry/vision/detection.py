"""Detection types, the HSV colour baseline and the YOLO detector."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import CLASSES


@dataclass
class Detection:
    cls: str
    conf: float
    box: tuple[float, float, float, float]   # x1,y1,x2,y2 pixels

    @property
    def centre(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return ((x1 + x2) / 2, (y1 + y2) / 2)


# --------------------------------------------------------------- HSV baseline
# Ranges reused from the team's colour_bead_text.py / colour_detector.py,
# plus red and blue (red wraps around hue 0 in OpenCV's 0-180 hue scale).
HSV_RANGES = {
    "red": [((0, 110, 70), (8, 255, 255)), ((170, 110, 70), (180, 255, 255))],
    "blue": [((100, 120, 60), (125, 255, 255))],
    # Hue bands from colour_bead_text.py. Saturation floor raised from 100/60 to 130:
    # with the original values the olive and tan device bodies counted as
    # green/yellow and swallowed the beads (found while testing, see docs/WORKLOG.md).
    "yellow": [((20, 130, 100), (35, 255, 255))],
    "green": [((40, 130, 60), (85, 255, 255))],
}


class HSVBaseline:
    """The approach the team already had: threshold colours, find blobs.
    It knows nothing about shape or context, so any same-coloured object
    looks like a tab, and it cannot find switches, buttons or clue cards."""

    name = "hsv-baseline"

    def __init__(self, min_area: float = 250, max_area: float = 2200, min_circularity: float = 0.55):
        self.min_area, self.max_area, self.min_circ = min_area, max_area, min_circularity
        self.kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
        self.last_ms = 0.0

    def detect(self, img: np.ndarray) -> list[Detection]:
        t0 = time.perf_counter()
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        out: list[Detection] = []
        for colour, ranges in HSV_RANGES.items():
            mask = np.zeros(hsv.shape[:2], np.uint8)
            for lo, hi in ranges:
                mask |= cv2.inRange(hsv, np.array(lo), np.array(hi))
            # opening with a disk wider than a wire (~4-7 px) but smaller than a bead
            # (~24-36 px) strips same-coloured wires off the bead blobs
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
            cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cnts:
                area = cv2.contourArea(c)
                if not (self.min_area <= area <= self.max_area):
                    continue
                per = cv2.arcLength(c, True)
                circ = 4 * np.pi * area / (per * per + 1e-6)
                if circ < self.min_circ:
                    continue
                x, y, w, h = cv2.boundingRect(c)
                out.append(Detection(f"tab_{colour}", float(min(1.0, circ)), (x, y, x + w, y + h)))
        self.last_ms = (time.perf_counter() - t0) * 1000
        return out


# --------------------------------------------------------------- YOLO
class YoloDetector:
    name = "yolo"

    def __init__(self, weights: str | Path, conf: float = 0.35, imgsz: int = 416):
        from ultralytics import YOLO  # heavy import, only when needed

        self.model = YOLO(str(weights))
        self.conf = conf
        self.imgsz = imgsz
        self.weights = str(weights)
        self.last_ms = 0.0

    def detect(self, img: np.ndarray) -> list[Detection]:
        t0 = time.perf_counter()
        res = self.model.predict(img, imgsz=self.imgsz, conf=self.conf, verbose=False, device="cpu")[0]
        out = []
        names = res.names
        for b in res.boxes:
            cls = names[int(b.cls)]
            out.append(Detection(cls, float(b.conf), tuple(float(v) for v in b.xyxy[0].tolist())))
        self.last_ms = (time.perf_counter() - t0) * 1000
        return out


def make_detector(cfg: dict, root: Path):
    v = cfg["vision"]
    choice = v.get("detector", "auto")
    weights = Path(v["weights"])
    if not weights.is_absolute():
        weights = root / weights
    if choice in ("auto", "yolo") and weights.exists():
        return YoloDetector(weights, conf=v.get("conf_threshold", 0.35))
    if choice == "yolo":
        raise FileNotFoundError(f"YOLO weights not found: {weights}")
    return HSVBaseline()


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def dominant_colour(img: np.ndarray, box) -> str | None:
    """Which wire colour dominates a region (used to read the clue card)."""
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    roi = img[max(0, y1):y2, max(0, x1):x2]
    if roi.size == 0:
        return None
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    best, best_n = None, 0
    for colour, ranges in HSV_RANGES.items():
        m = np.zeros(hsv.shape[:2], np.uint8)
        for lo, hi in ranges:
            m |= cv2.inRange(hsv, np.array(lo), np.array(hi))
        n = int(cv2.countNonZero(m))
        if n > best_n:
            best, best_n = colour, n
    return best if best_n > 0.08 * roi.shape[0] * roi.shape[1] else None


__all__ = ["CLASSES", "Detection", "HSVBaseline", "YoloDetector", "make_detector", "iou", "dominant_colour"]
