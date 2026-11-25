"""Start the Larry 2.0 control station.

    python -m larry                 # uses config/larry.yaml
    python -m larry --source webcam # real camera instead of the simulator
    python -m larry --arm sim       # force simulated arm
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
    ap.add_argument("--detector", choices=["auto", "yolo", "hsv"])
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
    rt = LarryRuntime(cfg)
    app = create_app(rt)
    port = args.port or cfg["server"]["port"]
    print(f"\n  Larry 2.0 control station:  http://{cfg['server']['host']}:{port}\n")
    try:
        uvicorn.run(app, host=cfg["server"]["host"], port=port, log_level="warning")
    finally:
        rt.stop()


if __name__ == "__main__":
    main()
