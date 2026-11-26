"""Follow ONE chosen spot in the camera image (the selected wire), not 'any wire of
that colour'. Multi-scale template matching: it also measures how much bigger the
spot looks, which tells Larry how much closer he has moved."""
from __future__ import annotations

import cv2
import numpy as np


class PatchTracker:
    def __init__(self, patch: int = 64, search: int = 160, min_score: float = 0.45,
                 scales=(0.9, 1.0, 1.1, 1.22)):
        self.patch, self.search, self.min_score, self.scales = patch, search, min_score, scales
        self.template = None
        self.centre = None
        self.scale = 1.0          # cumulative: how much bigger the spot looks than when first locked
        self.score = 0.0

    def _crop(self, gray, centre, size):
        h, w = gray.shape
        half = max(8, int(round(size / 2)))
        x, y = int(round(centre[0])), int(round(centre[1]))
        x0, y0, x1, y1 = x - half, y - half, x + half, y + half
        if x0 < 0 or y0 < 0 or x1 > w or y1 > h:
            return None
        return cv2.resize(gray[y0:y1, x0:x1], (self.patch, self.patch))

    def lock(self, img: np.ndarray, centre) -> bool:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        t = self._crop(gray, centre, self.patch)
        if t is None:
            return False
        self.template, self.centre, self.scale, self.score = t, (float(centre[0]), float(centre[1])), 1.0, 1.0
        self.template_scale = 1.0    # scale at which the current template was cut
        return True

    def update(self, img: np.ndarray):
        """Returns (centre, cumulative_scale) or None if the spot was not found."""
        if self.template is None:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape
        cx, cy = self.centre
        best = (-1.0, None, 1.0)
        for s in self.scales:
            size = int(round(self.patch * s))
            tpl = cv2.resize(self.template, (size, size))
            x0, y0 = max(0, int(cx - self.search - size / 2)), max(0, int(cy - self.search - size / 2))
            x1, y1 = min(w, int(cx + self.search + size / 2)), min(h, int(cy + self.search + size / 2))
            region = gray[y0:y1, x0:x1]
            if region.shape[0] < size or region.shape[1] < size:
                continue
            res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            if mx > best[0]:
                best = (mx, (x0 + loc[0] + size / 2, y0 + loc[1] + size / 2), s)
        score, centre, s = best
        self.score = float(score)
        if centre is None or score < self.min_score:
            return None
        self.centre = centre
        # s is relative to the CURRENT template, so the total is template_scale * s
        # (never multiply onto the previous total, or repeated calls would double-count)
        self.scale = self.template_scale * s
        t = self._crop(gray, centre, self.patch * s)
        if t is not None and score > 0.6:
            self.template, self.template_scale = t, self.scale   # refresh so the next comparison is local
        return centre, self.scale
