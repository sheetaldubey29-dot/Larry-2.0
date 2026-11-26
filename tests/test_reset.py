import time

from larry.runtime import LarryRuntime


def test_reset_larry_clears_estop_and_task(cfg, tmp_path):
    cfg["vision"]["mount"] = "arm"
    cfg["vision"]["detector"] = "hsv"
    rt = LarryRuntime(cfg, trials_path=tmp_path / "t.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "find_defuse"})["ok"]
        time.sleep(1.0)
        assert not rt.command({"cmd": "set_mode", "mode": "manual"})["ok"]   # busy: other commands refused
        rt.command({"cmd": "estop"})
        assert rt.sup.state == "ESTOP"
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "reset_larry"})["ok"]
        assert rt.sup.state == "NOMINAL" and rt.auto.phase == "IDLE" and rt.mission.plan is None
        assert all(rt.arm.targets[s] == v for s, v in rt.scan_pose.items() if s != 1)
    finally:
        rt.stop()
