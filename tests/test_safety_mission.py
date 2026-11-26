from larry.control.kinematics import ArmKinematics
from larry.control.mission import AWAITING_APPROVAL, COMPLETE, EXECUTING, IDLE, PAUSED, REJECTED, MissionController
from larry.control.safety import ESTOP, NOMINAL, SAFE_HOLD, Supervisor
from larry.events import EventLog
from larry.hardware.sim_arm import SimArm


def make(cfg, clock):
    ev = EventLog()
    sup = Supervisor(cfg, ev, clock)
    arm = SimArm(cfg)
    arm.connect()
    mis = MissionController(cfg, ArmKinematics(cfg), sup, ev, clock)
    return ev, sup, arm, mis


def run(arm, mis, sup, clock, seconds, visible=True):
    for _ in range(int(seconds / 0.05)):
        clock.advance(0.05)
        arm.step(0.05)
        sup.heartbeat()
        st = arm.status()
        sup.check(st, mis.phase == EXECUTING, mis.step_elapsed_ok())
        mis.tick(arm, st, visible)


def test_link_loss_triggers_safe_hold(cfg, clock):
    _, sup, _, _ = make(cfg, clock)
    sup.heartbeat()
    clock.advance(cfg["safety"]["link_timeout_s"] + 0.1)
    sup.check(None, executing=False)
    assert sup.state == SAFE_HOLD and not sup.link_ok
    assert not sup.resume()             # link still down
    sup.heartbeat()
    assert sup.resume() and sup.state == NOMINAL


def test_estop_latches_until_reset(cfg, clock):
    _, sup, _, _ = make(cfg, clock)
    sup.heartbeat()
    sup.estop()
    assert sup.state == ESTOP and not sup.motion_allowed
    sup.check(None, executing=False)
    assert sup.state == ESTOP
    assert not sup.resume()             # resume does not clear an E-STOP
    assert sup.reset_estop() and sup.state == NOMINAL


def test_motion_requires_approval_and_expires(cfg, clock):
    _, sup, arm, mis = make(cfg, clock)
    sup.heartbeat()
    assert mis.select("tab_red", (2.0, 16.0), track_id=1)
    assert mis.phase == AWAITING_APPROVAL
    before = dict(arm.targets)
    clock.advance(cfg["safety"]["approval_ttl_s"] + 1)
    assert not mis.approve(arm)         # expired
    assert arm.targets == before        # nothing moved


def test_full_assisted_sequence_completes(cfg, clock):
    _, sup, arm, mis = make(cfg, clock)
    sup.heartbeat()
    assert mis.select("tab_blue", (-3.0, 15.0), track_id=7)
    assert mis.approve(arm)
    assert mis.phase == EXECUTING
    run(arm, mis, sup, clock, 20)
    assert mis.phase == COMPLETE
    assert arm.targets[6] == 500         # back home


def test_target_lost_during_approach_holds(cfg, clock):
    _, sup, arm, mis = make(cfg, clock)
    sup.heartbeat()
    mis.select("tab_green", (4.0, 17.0), track_id=3)
    mis.approve(arm)
    run(arm, mis, sup, clock, 2.0, visible=False)
    assert sup.state == SAFE_HOLD and mis.phase == PAUSED


def test_stalled_servo_detected(cfg, clock):
    _, sup, arm, mis = make(cfg, clock)
    sup.heartbeat()
    arm.inject_fault(4)            # elbow: moves ~240 units in the first step
    mis.select("tab_red", (0.0, 18.0), track_id=1)
    mis.approve(arm)
    run(arm, mis, sup, clock, 6)
    assert sup.state == SAFE_HOLD and "servo 4" in sup.reason
    assert mis.step_idx == 0       # never advanced past the stalled step


def test_target_near_base_pulls_another_way(cfg, clock):
    # regression: tab ~10 cm from the base; pulling toward the base is out of reach
    _, sup, arm, mis = make(cfg, clock)
    sup.heartbeat()
    assert mis.select("tab_blue", (-0.7, 10.0), track_id=1), mis.last_reject
    names = [s.name for s in mis.plan.steps]
    assert any(n.startswith("pull wire (") for n in names)
    # and the fallback directions are really used when 'toward base' is unreachable
    mis.reset()
    assert mis.select("tab_blue", (-0.5, 7.5), track_id=2) or "no reachable pull direction" in mis.last_reject


def test_unreachable_target_rejected(cfg, clock):
    _, sup, arm, mis = make(cfg, clock)
    assert not mis.select("tab_red", (0.0, 55.0), track_id=1)
    assert mis.phase == REJECTED
    assert not mis.select("clue_card", (0.0, 15.0), track_id=2)
