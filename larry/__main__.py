"""Start the Larry 2.0 control station.

    python -m larry                 # uses config/larry.yaml
    python -m larry --source webcam # real camera instead of the simulator
    python -m larry --arm sim       # force simulated arm
    python -m larry --source webcam --cam 1 --weights models/larry_yolo_real.pt
"""
from __future__ import annotations

import argparse
import logging

import uvicorn

from .config import load_config
from .runtime import LarryRuntime
from .server.app import create_app


def main() -> None:
    ap = argparse.ArgumentParser(prog="larry")
    ap.add_argument("--config")
    ap.add_argument("--source", choices=["sim", "webcam"])
    ap.add_argument("--arm", choices=["auto", "xarm", "sim"])
    ap.add_argument("--detector", choices=["auto", "yolo", "hsv", "wires"],
                    help="wires = jumper-wire connector finder for the real prop on a white sheet")
    ap.add_argument("--weights", help="YOLO weights file, e.g. models/larry_yolo_real.pt")
    ap.add_argument("--cam", type=int, help="webcam index (0 = built-in, 1 = first USB camera)")
    ap.add_argument("--mount", choices=["overhead", "arm"], help="where the camera is mounted")
    ap.add_argument("--rehearsal", type=float, metavar="CM",
                    help="lift every planned move by CM (first tests on the real arm: 8)")
    ap.add_argument("--port", type=int)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    if args.source:
        cfg["vision"]["source"] = args.source
    if args.arm:
        cfg["arm"]["backend"] = args.arm
    if args.detector:
        cfg["vision"]["detector"] = args.detector
    if args.weights:
        cfg["vision"]["weights"] = args.weights
    if args.rehearsal is not None:
        cfg["workspace"]["rehearsal_offset_cm"] = args.rehearsal
    if args.mount:
        cfg["vision"]["mount"] = args.mount
    if args.cam is not None:
        cfg["vision"]["webcam_index"] = args.cam
    rt = LarryRuntime(cfg)
    app = create_app(rt)
    port = args.port or cfg["server"]["port"]
    print(f"\n  Larry 2.0 control station:  http://{cfg['server']['host']}:{port}\n")
    try:
        # the MJPEG stream never ends on its own, so don't let an open dashboard
        # block shutdown (Stop/Rerun in PyCharm, Ctrl+C) for more than 2 s
        uvicorn.run(app, host=cfg["server"]["host"], port=port, log_level="warning",
                    timeout_graceful_shutdown=2)
    finally:
        rt.stop()


if __name__ == "__main__":
    main()
