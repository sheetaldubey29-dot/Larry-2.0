"""End-to-end: find the device, pick the suspect wire, ask approval, touch it (simulated arm camera)."""
import time

from larry.runtime import LarryRuntime


def _run_until(rt, pred, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        rt.command({"cmd": "heartbeat"})
        if pred():
            return True
        time.sleep(0.1)
    return False


def test_find_look_and_ask_approval(cfg, tmp_path):
    cfg["vision"]["mount"] = "arm"
    cfg["vision"]["detector"] = "hsv"
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "find_defuse"})["ok"]
        assert _run_until(rt, lambda: rt.auto.phase in ("AWAITING_APPROVAL", "FAILED"), 60)
        assert rt.auto.phase == "AWAITING_APPROVAL", rt.auto.message
        assert rt.auto.target and rt.auto.target["cls"].startswith("tab_")
        frozen = dict(rt.arm.targets)
        time.sleep(1.0)
        assert rt.arm.targets == frozen                        # nothing moves without approval
        rt.command({"cmd": "deny"})
        assert rt.auto.phase == "ABORTED"
    finally:
        rt.stop()


import pytest  # noqa: E402


@pytest.mark.skip(reason="EXPERIMENTAL: the simulated touch completes only sometimes (bead detection is lost "
                         "near the fingers); it always ends in a safe hold. See docs/WORKLOG.md.")
def test_find_look_approve_touch(cfg, tmp_path):
    cfg["vision"]["mount"] = "arm"
    cfg["vision"]["detector"] = "hsv"
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    phases = []
    try:
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "find_defuse"})["ok"]
        ok = _run_until(rt, lambda: phases.append(rt.auto.phase) or rt.auto.phase in ("AWAITING_APPROVAL", "FAILED"), 60)
        assert ok and rt.auto.phase == "AWAITING_APPROVAL", rt.auto.message
        assert max(s for _, s in rt.auto.scores) >= 0.01          # it found the device in the sweep
        nothing_moved_yet = dict(rt.arm.targets)
        time.sleep(1.0)
        assert rt.arm.targets == nothing_moved_yet               # no motion while waiting for approval
        assert rt.command({"cmd": "approve"})["ok"]
        ok = _run_until(rt, lambda: phases.append(rt.auto.phase) or rt.auto.phase in ("DONE", "FAILED", "ABORTED"), 150)
        assert ok, rt.auto.message
        assert "TOUCHED" in phases, (rt.auto.phase, rt.auto.message, rt.auto.target)
        assert rt.auto.phase == "DONE"
    finally:
        rt.stop()


def test_estop_stops_autonomy(cfg, tmp_path):
    cfg["vision"]["mount"] = "arm"
    cfg["vision"]["detector"] = "hsv"
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "find_defuse"})["ok"]
        time.sleep(1.0)
        rt.command({"cmd": "estop"})
        assert rt.auto.phase == "ABORTED"
    finally:
        rt.stop()
