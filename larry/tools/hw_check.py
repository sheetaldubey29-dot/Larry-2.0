"""Hardware bring-up check for the xArm (run with the arm plugged in and powered).

    python -m larry.tools.hw_check            # read-only: positions + battery
    python -m larry.tools.hw_check --wiggle 6 # also nudge one servo by +-30 units

Use this before anything else on hardware: it confirms the USB link, that
every servo reports a position, the battery voltage, and (with --wiggle)
which direction a servo moves, so config 'joint_invert' can be set.
"""
from __future__ import annotations

import argparse
import time

from ..config import load_config
from ..hardware.xarm_driver import XArmDriver


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wiggle", type=int, help="servo id to nudge (+30 then back)")
    args = ap.parse_args()
    cfg = load_config()
    drv = XArmDriver(cfg)
    if not drv.connect():
        raise SystemExit(f"FAIL: {drv._error}\nCheck: USB cable, arm power switch, battery, hidapi installed.")
    st = drv.status()
    print(f"connected: {st.connected}   battery: {st.power.voltage} V")
    for s in st.servos:
        print(f"  servo {s.servo_id} ({s.name:<11}) position {s.position}")
    missing = [s.servo_id for s in st.servos if s.position is None]
    if missing:
        print(f"WARNING: no position from servos {missing}")
    if args.wiggle:
        sid = args.wiggle
        start = next(s.position for s in st.servos if s.servo_id == sid)
        input(f"About to move servo {sid} from {start} to {start + 30} and back. Clear the area, press Enter...")
        drv.move({sid: start + 30}, 600)
        time.sleep(1.0)
        mid = drv.status()
        print(f"  servo {sid} now {next(s.position for s in mid.servos if s.servo_id == sid)}")
        drv.move({sid: start}, 600)
        time.sleep(1.0)
        print("done - note which way the joint moved for a + command")


if __name__ == "__main__":
    main()
