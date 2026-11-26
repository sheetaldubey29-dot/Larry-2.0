from larry.control.kinematics import ArmKinematics
from larry.control.mission import MissionController
from larry.control.safety import Supervisor
from larry.events import EventLog


def test_rehearsal_lifts_every_waypoint(cfg, clock):
    ev = EventLog()
    kin = ArmKinematics(cfg)
    normal = MissionController(cfg, kin, Supervisor(cfg, ev, clock), ev, clock)
    cfg["workspace"]["rehearsal_offset_cm"] = 8.0
    rehearse = MissionController(cfg, kin, Supervisor(cfg, ev, clock), ev, clock)
    for xy in [(0.0, 16.0), (-4.0, 15.0), (5.0, 18.0)]:
        a = normal.build_plan("tab_red", xy, 1)
        b = rehearse.build_plan("tab_red", xy, 1)
        for sa, sb in zip(a.steps[:-1], b.steps[:-1]):          # last step = home, unchanged
            assert abs(sb.tip_cm[2] - sa.tip_cm[2] - 8.0) < 1e-9
        assert min(s.tip_cm[2] for s in b.steps[:-1]) >= 9.0    # never below 9 cm in rehearsal
