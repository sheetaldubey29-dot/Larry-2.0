import time

from larry.control.taught import TaughtPoses
from larry.runtime import LarryRuntime


def _wait(pred, timeout=10.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_taught_pull_replays_exact_poses(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "trials.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        rt.command({"cmd": "set_mode", "mode": "manual"})
        # teach 'above' at the current pose, then jog the elbow and teach 'grasp'
        assert rt.command({"cmd": "teach_pose", "name": "above_red"})["ok"]
        above = rt.taught.get("above_red")
        assert rt.command({"cmd": "jog", "servo": 4, "delta": 100})["ok"]
        assert _wait(lambda: abs(rt.arm.status().servos[3].position - (above[4] + 100)) < 3)
        assert rt.command({"cmd": "teach_pose", "name": "grasp_red"})["ok"]
        assert rt.taught.ready_colours() == ["red"]

        # taught plans run in ASSISTED mode and still need approval
        rt.command({"cmd": "set_mode", "mode": "assisted"})
        assert rt.command({"cmd": "run_taught", "colour": "red"})["ok"]
        assert rt.mission.phase == "AWAITING_APPROVAL"
        steps = rt.mission.plan.steps
        assert steps[1].servos[4] == above[4] + 100          # 'lower to wire' = taught grasp
        assert steps[3].servos[4] == above[4]                # 'pull' returns to taught above
        assert steps[2].servos[1] == cfg["arm"]["gripper_closed"]
        assert rt.command({"cmd": "approve"})["ok"]
        rt.command({"cmd": "heartbeat"})
        assert _wait(lambda: (rt.command({"cmd": "heartbeat"}) and rt.mission.phase == "COMPLETE"), 25)
    finally:
        rt.stop()


def test_taught_plan_requires_both_poses(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "trials.csv")
    try:
        rt.command({"cmd": "heartbeat"})
        rt.command({"cmd": "teach_pose", "name": "above_blue"})
        assert not rt.command({"cmd": "run_taught", "colour": "blue"})["ok"]
        assert "grasp" in rt.mission.last_reject
    finally:
        rt.stop()


def test_taught_store_persists(tmp_path):
    p = tmp_path / "t.json"
    TaughtPoses(p).save("bin", {1: 0, 2: 500, 3: 400, 4: 600, 5: 500, 6: 300})
    assert TaughtPoses(p).get("bin")[6] == 300
