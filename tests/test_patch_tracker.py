import cv2
import numpy as np

from larry.vision.patch_tracker import PatchTracker


def _scene(rng):
    img = (rng.random((480, 640, 3)) * 255).astype(np.uint8)
    return cv2.GaussianBlur(img, (9, 9), 0)


def test_follows_the_locked_spot_not_lookalikes():
    rng = np.random.default_rng(1)
    img = _scene(rng)
    tr = PatchTracker()
    assert tr.lock(img, (320, 240))
    moved = np.roll(np.roll(img, 25, axis=1), -15, axis=0)       # camera moved: content shifts
    c, s = tr.update(moved)
    assert abs(c[0] - 345) < 4 and abs(c[1] - 225) < 4 and abs(s - 1.0) < 0.15


def test_measures_getting_closer():
    rng = np.random.default_rng(2)
    img = _scene(rng)
    tr = PatchTracker()
    assert tr.lock(img, (320, 240))
    M = cv2.getRotationMatrix2D((320, 240), 0, 1.2)              # 20% closer
    closer = cv2.warpAffine(img, M, (640, 480))
    c, s = tr.update(closer)
    assert abs(c[0] - 320) < 6 and abs(c[1] - 240) < 6 and s > 1.1
