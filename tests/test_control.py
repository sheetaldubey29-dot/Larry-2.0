import math

import pytest

from larry.control.calibration import Calibration
from larry.control.filters import Deadband, MovingAverage, TargetFilter
from larry.control.kinematics import ArmKinematics, JointAngles
from larry.control.payload import theoretical_payload_kg


def test_moving_average():
    ma = MovingAverage(3)
    assert ma.update([3]) == (3.0,)
    assert ma.update([6]) == (4.5,)
    assert ma.update([9]) == (6.0,)
    assert ma.update([12]) == (9.0,)  # oldest dropped


def test_deadband_holds_small_changes():
    db = Deadband(5)
    assert db.update([0, 0]) == (0, 0)
    assert db.update([3, 3]) == (0, 0)      # |d| = 4.2 < 5
    assert db.update([4, 4]) == (4, 4)      # |d| = 5.7 > 5


def test_target_filter_rejects_jitter():
    f = TargetFilter(5, 6)
    outs = [f.update([100 + (2 if i % 2 else -2), 200]) for i in range(20)]
    assert len(set(outs[2:])) == 1          # alternating +-2 px never moves the target


def test_ik_fk_roundtrip(cfg):
    kin = ArmKinematics(cfg)
    for x, y, z in [(0, 15, 5), (8, 14, 2), (-6, 18, 8), (3, 20, 1)]:
        sol = kin.solve_any(x, y, z)
        assert sol is not None, (x, y, z)
        ja, servos = sol
        fx, fy, fz = kin.forward(ja)
        assert math.dist((fx, fy, fz), (x, y, z)) < 1e-6
        # servo round trip
        back = kin.from_servos(servos)
        assert math.dist(kin.forward(back), (x, y, z)) < 0.6   # servo quantisation


def test_ik_rejects_out_of_reach(cfg):
    kin = ArmKinematics(cfg)
    assert kin.solve_any(0, 60, 0) is None


def test_home_pose_matches_legacy_neutral(cfg):
    kin = ArmKinematics(cfg)
    ja = kin.from_servos({3: 500, 4: 500, 5: 500, 6: 500})
    assert ja.shoulder == pytest.approx(90)    # arm straight up at all-500, as in the kit
    assert ja.yaw == pytest.approx(500 / 4.16 - 30)


def test_calibration_roundtrip(tmp_path):
    c = Calibration.load(None)
    for u, v in [(10, 10), (320, 240), (600, 400)]:
        x, y = c.pixel_to_table(u, v)
        uu, vv = c.table_to_pixel(x, y)
        assert abs(uu - u) < 1e-6 and abs(vv - v) < 1e-6
    assert c.reprojection_error_cm() < 1e-6
    c.save(tmp_path / "cal.json")
    assert Calibration.load(tmp_path / "cal.json").pixel_to_table(5, 5) == pytest.approx(c.pixel_to_table(5, 5))


def test_xarm_driver_starts_targets_at_measured_positions(cfg, monkeypatch):
    # regression: targets must not default to 500 on a real arm (first jog would jump)
    import sys, types
    from larry.hardware.xarm_driver import XArmDriver

    class FakeController:
        def __init__(self, _):
            self.pos = {1: 657, 2: 496, 3: 491, 4: 707, 5: 504, 6: 493}

        def getPosition(self, sid):
            return self.pos[sid]

        def getBatteryVoltage(self):
            return 8.0

    monkeypatch.setitem(sys.modules, "xarm", types.SimpleNamespace(Controller=FakeController))
    drv = XArmDriver(cfg)
    assert drv.connect()
    assert drv.targets == {1: 657, 2: 496, 3: 491, 4: 707, 5: 504, 6: 493}


def test_payload_matches_doc():
    # Doc: 25 kg*cm servo holds 5 lb (2.27 kg) only ~11 cm from the joint
    assert theoretical_payload_kg(11, 25.0) == pytest.approx(2.27, abs=0.01)
    assert theoretical_payload_kg(11, 25.0, 4.0) < 2.27
