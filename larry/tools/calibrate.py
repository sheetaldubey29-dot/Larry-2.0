"""Camera -> table calibration for the REAL setup.

1. Fix the camera above the work area (it must not move afterwards).
2. Put a small marker at a known table position, measured in cm from the
   arm's base: x to the right, y forward.
3. Run:  python -m larry.tools.calibrate
   Click the marker in the window, then type its x,y in the terminal.
   Repeat for at least 4 (better 6-8) spread-out positions. Press S to save.

Writes config/calibration.json, which the runtime then uses instead of the
simulator default. Reports the mean reprojection error in cm.
"""
from __future__ import annotations

import sys

import cv2

from ..config import load_config, resolve
from ..control.calibration import Calibration
from ..vision.camera import open_camera


def main() -> None:
    cfg = load_config()
    cap, _ = open_camera(int(cfg["vision"].get("webcam_index", 0)))
    if cap is None:
        sys.exit("No webcam found (try webcam_index 1 in config/larry.yaml for a USB camera).")
    pixels, table = [], []
    click = {}

    def on_mouse(ev, x, y, *_):
        if ev == cv2.EVENT_LBUTTONDOWN:
            click["p"] = (x, y)

    cv2.namedWindow("calibrate")
    cv2.setMouseCallback("calibrate", on_mouse)
    print(__doc__)
    while True:
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.resize(frame, (cfg["vision"]["width"], cfg["vision"]["height"]))
        for (u, v), (x, y) in zip(pixels, table):
            cv2.circle(frame, (int(u), int(v)), 5, (0, 220, 255), -1)
            cv2.putText(frame, f"{x:.0f},{y:.0f}", (int(u) + 6, int(v) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 220, 255), 1)
        cv2.putText(frame, f"points: {len(pixels)}  (click marker, S=save, Q=quit)", (8, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        cv2.imshow("calibrate", frame)
        k = cv2.waitKey(20) & 0xFF
        if "p" in click:
            u, v = click.pop("p")
            raw = input(f"pixel ({u},{v}) -> table x,y in cm: ").strip()
            try:
                x, y = (float(s) for s in raw.split(","))
                pixels.append((u, v))
                table.append((x, y))
            except ValueError:
                print("expected two numbers like: -5.5,18")
        if k in (ord("s"), ord("S")):
            if len(pixels) < 4:
                print("need at least 4 points")
                continue
            cal = Calibration(pixels, table, source="measured")
            path = resolve(cfg["workspace"]["calibration_file"])
            cal.save(path)
            print(f"saved {path}  mean reprojection error {cal.reprojection_error_cm():.2f} cm")
            break
        if k in (ord("q"), 27):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
