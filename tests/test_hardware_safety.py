"""Regressions from the first real-arm session (2026-11-26)."""
import time

from larry.control.safety import NOMINAL, Supervisor
from larry.events import EventLog
from larry.hardware.sim_arm import SimArm
from larry.runtime import LarryRuntime


def _wait(pred, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.05)
    return False


def _confirmed_tab(rt):
    assert _wait(lambda: any(t.confirmed and t.cls.startswith("tab_") for t in rt.tracks))
    return next(t for t in rt.tracks if t.confirmed and t.cls.startswith("tab_"))


def test_estop_reset_does_not_resume_task(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        tr = _confirmed_tab(rt)
        assert _wait(lambda: rt.command({"cmd": "select", "track_id": tr.track_id})["ok"]
                     or rt.mission.phase == "AWAITING_APPROVAL")
        assert rt.command({"cmd": "approve"})["ok"]
        assert rt.mission.phase == "EXECUTING"
        rt.command({"cmd": "estop"})
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "reset_estop"})["ok"]
        time.sleep(0.5)
        assert rt.mission.phase == "ABORTED" and rt.mission.plan is None   # NOT resumed
    finally:
        rt.stop()


def test_real_arm_refuses_automatic_aiming_without_calibration(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.platform, rt.ik_allowed = "hardware", False          # behave like the real arm
        rt.command({"cmd": "heartbeat"})
        tr = _confirmed_tab(rt)
        res = rt.command({"cmd": "select", "track_id": tr.track_id})
        assert not res["ok"] and "taught" in res["error"]
        assert rt.mission.plan is None
    finally:
        rt.stop()


def test_cannot_start_trial_mid_task(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        tr = _confirmed_tab(rt)
        assert _wait(lambda: rt.command({"cmd": "select", "track_id": tr.track_id})["ok"]
                     or rt.mission.phase == "AWAITING_APPROVAL")
        assert not rt.command({"cmd": "start_trial"})["ok"]
    finally:
        rt.stop()


def test_gripper_stopping_short_is_not_a_fault(cfg, clock):
    sup = Supervisor(cfg, EventLog(), clock)
    sup.heartbeat()
    arm = SimArm(cfg)
    arm.connect()
    arm.inject_fault(1)                 # gripper blocked (holding a wire / at its limit)
    arm.move({1: 900}, 300)
    for _ in range(60):
        clock.advance(0.05)
        arm.step(0.05)
        sup.heartbeat()
        sup.check(arm.status(), executing=True, settled_expected=True)
    assert sup.state == NOMINAL
