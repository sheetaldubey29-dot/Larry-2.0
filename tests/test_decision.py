import time

import cv2
import numpy as np

from larry.runtime import LarryRuntime

POSE_A = {1: 0, 2: 500, 3: 600, 4: 650, 5: 500, 6: 480}
POSE_G = {1: 0, 2: 500, 3: 700, 4: 700, 5: 520, 6: 480}


def _frame_with_card(colour_bgr):
    img = np.full((480, 640, 3), 225, np.uint8)
    cv2.rectangle(img, (30, 30), (140, 120), colour_bgr, -1)      # inside the default clue zone
    return img


def _decide(rt, frame, timeout=3.0):
    rt.last_frame = frame
    assert rt.start_defuse()["ok"]
    t0 = time.time()
    while rt.decision["stage"] == "looking" and time.time() - t0 < timeout:
        rt.arm.step(0.05)
        rt._status = rt.arm.status()
        rt._decision_step(rt._status)
        time.sleep(0.05)
    return rt.decision


def test_larry_decides_wire_from_clue_card_and_rule(cfg, tmp_path):
    cfg["defuse"]["rules"] = {"red": "yellow"}                     # puzzle rule: red card -> yellow wire
    rt = LarryRuntime(cfg, start=False, trials_path=tmp_path / "t.csv")
    rt.sup.heartbeat()
    rt.taught.save("above_yellow", POSE_A)
    rt.taught.save("grasp_yellow", POSE_G)
    d = _decide(rt, _frame_with_card((40, 40, 220)))               # red card (BGR)
    assert d["clue"] == "red" and d["wire"] == "yellow"
    assert d["stage"] == "awaiting_approval"
    assert rt.mission.phase == "AWAITING_APPROVAL"
    assert rt.mission.plan.target_cls == "tab_yellow"
    assert any(e["source"] == "LARRY" and "yellow wire" in e["message"] for e in rt.events.recent(10))


def test_no_card_means_no_decision(cfg, tmp_path):
    rt = LarryRuntime(cfg, start=False, trials_path=tmp_path / "t.csv")
    rt.sup.heartbeat()
    d = _decide(rt, np.full((480, 640, 3), 225, np.uint8))
    assert d["stage"] == "no_clue" and rt.mission.phase == "IDLE"


def test_untaught_wire_is_not_attempted(cfg, tmp_path):
    rt = LarryRuntime(cfg, start=False, trials_path=tmp_path / "t.csv")
    rt.sup.heartbeat()
    d = _decide(rt, _frame_with_card((200, 100, 30)))              # blue card, nothing taught
    assert d["clue"] == "blue" and d["stage"] == "not_taught"
    assert rt.mission.plan is None
