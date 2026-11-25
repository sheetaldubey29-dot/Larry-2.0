import time

from larry.runtime import LarryRuntime


def _wait(pred, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_arm_mounted_camera_requires_scan_pose(cfg, tmp_path):
    cfg["vision"]["mount"] = "arm"
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        assert _wait(lambda: any(t.confirmed and t.cls.startswith("tab_") for t in rt.tracks))
        tr = next(t for t in rt.tracks if t.confirmed and t.cls.startswith("tab_"))
        # home pose is not the scan pose -> selection refused
        res = rt.command({"cmd": "select", "track_id": tr.track_id})
        assert not res["ok"] and "SCAN POSE" in res["error"]
        assert rt.command({"cmd": "scan_pose"})["ok"]
        assert _wait(rt.at_scan_pose, timeout=5)
        assert _wait(lambda: rt.command({"cmd": "select", "track_id": tr.track_id})["ok"] or
                     rt.mission.phase == "AWAITING_APPROVAL")
        # the plan ends back at the scan pose, not at home
        last = rt.mission.plan.steps[-1].servos
        assert all(last[s] == v for s, v in cfg["arm"]["scan_pose"].items())
        assert rt.telemetry()["vision"]["mount"] == "arm"
    finally:
        rt.stop()
