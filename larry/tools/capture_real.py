"""Collect REAL camera images of the mock training device for labelling.

    python -m larry.tools.capture_real --out data/real/raw

SPACE saves a frame, Q quits. The research plan calls for 200-500 photos:
vary lighting, angle, distance, wire positions, and add clutter/decoys.
Label them (e.g. in Roboflow) with the same class names as the synthetic
set: tab_red, tab_blue, tab_yellow, tab_green, switch, button, clue_card.
Export in YOLO format and fine-tune from models/larry_yolo.pt.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2

from ..config import load_config, resolve
from ..vision.camera import open_camera


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/real/raw")
    args = ap.parse_args()
    cfg = load_config()
    out = resolve(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cap, _ = open_camera(int(cfg["vision"].get("webcam_index", 0)))
    if cap is None:
        raise SystemExit("No webcam found (try webcam_index 1 in config/larry.yaml for a USB camera).")
    n = len(list(out.glob("*.jpg")))
    while True:
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.resize(frame, (cfg["vision"]["width"], cfg["vision"]["height"]))
        view = frame.copy()
        cv2.putText(view, f"saved: {n}   SPACE=save  Q=quit", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.imshow("capture", view)
        k = cv2.waitKey(10) & 0xFF
        if k == 32:
            cv2.imwrite(str(out / f"real_{int(time.time() * 1000)}.jpg"), frame)
            n += 1
        elif k in (ord("q"), 27):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
