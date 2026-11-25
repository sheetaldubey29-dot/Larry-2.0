"""Open a webcam robustly on Windows.

OpenCV has several Windows capture backends and which one works depends on
the camera and OpenCV build (on this PC DirectShow refused the built-in
camera). Try each until one returns a real frame.
"""
from __future__ import annotations

import logging

import cv2

log = logging.getLogger(__name__)

BACKENDS = [("MSMF", cv2.CAP_MSMF), ("DSHOW", cv2.CAP_DSHOW), ("ANY", cv2.CAP_ANY)]


def open_camera(index: int = 0) -> tuple[cv2.VideoCapture | None, str | None]:
    for name, api in BACKENDS:
        cap = cv2.VideoCapture(index, api)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                log.info("camera %d opened with %s backend", index, name)
                return cap, name
        cap.release()
    return None, None
