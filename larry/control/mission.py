"""Human-supervised task execution: INSPECT -> IDENTIFY -> APPROVE -> ACT -> RETREAT.

The vision model only says what and where. A human chooses or confirms the
target and must APPROVE the motion plan before anything moves. Every plan
is checked for reachability (IK + servo limits) before approval is asked.
Training-prop actions only: pull a wire tab, flip the switch, press the button.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ..events import EventLog
from .kinematics import ArmKinematics
from .safety import Supervisor

IDLE, AWAITING_APPROVAL, EXECUTING, PAUSED, COMPLETE, ABORTED, REJECTED = (
    "IDLE", "AWAITING_APPROVAL", "EXECUTING", "PAUSED", "COMPLETE", "ABORTED", "REJECTED")


@dataclass
class Step:
    name: str
    servos: dict[int, int]
    duration_ms: int
    approach: bool = False     # target must stay visible during this step
    tip_cm: tuple[float, float, float] | None = None


@dataclass
class Plan:
    target_cls: str
    target_track: int | None
    target_xy_cm: tuple[float, float]
    steps: list[Step] = field(default_factory=list)
    token: str | None = None


class PlanError(Exception):
    pass


class MissionController:
    def __init__(self, cfg: dict, kin: ArmKinematics, supervisor: Supervisor, events: EventLog,
                 clock=time.monotonic):
        self.cfg, self.kin, self.sup, self.events, self.clock = cfg, kin, supervisor, events, clock
        w = cfg["workspace"]
        self.approach_h = float(w["approach_height_cm"])
        self.pull = float(w["pull_distance_cm"])
        self.bin_xy = tuple(w["safe_bin_xy_cm"])
        self.rehearsal = float(w.get("rehearsal_offset_cm", 0.0))
        self.g_open = int(cfg["arm"]["gripper_open"])
        self.g_closed = int(cfg["arm"]["gripper_closed"])
        self.home = dict(cfg["arm"]["home"])
        self.lost_limit = int(cfg["safety"]["target_lost_frames"])
        self.big_ms = int(cfg["arm"].get("big_move_ms", 1800))
        self.phase = IDLE
        self.plan: Plan | None = None
        self.step_idx = 0
        self.step_started = 0.0
        self.lost_frames = 0
        self.last_reject: str | None = None

    # ---------------------------------------------------------------- planning
    def _pose(self, name: str, x: float, y: float, z: float, grip: int, ms: int, approach=False) -> Step:
        z += self.rehearsal          # rehearsal mode: act the task out in mid-air
        sol = self.kin.solve_any(x, y, z)
        if sol is None:
            raise PlanError(f"'{name}' unreachable at ({x:.1f}, {y:.1f}, {z:.1f}) cm")
        _, servos = sol
        servos = dict(servos)
        servos[1] = grip
        servos[2] = 500
        return Step(name, servos, ms, approach, (x, y, z))

    def build_plan(self, cls: str, xy: tuple[float, float], track_id: int | None) -> Plan:
        x, y = xy
        o, c = self.g_open, self.g_closed
        plan = Plan(cls, track_id, xy)
        s = plan.steps
        if cls.startswith("tab_"):
            r = math.hypot(x, y)
            ux, uy = x / r, y / r
            d = self.pull + 1.0
            # Pull toward the base by default; if that point is out of reach (target
            # close to the base) try away from the base, then sideways.
            pull_pose = lift_pose = None
            for dx, dy, label in ((-ux, -uy, "toward base"), (ux, uy, "away from base"),
                                  (-uy, ux, "sideways"), (uy, -ux, "sideways")):
                px, py = x + dx * d, y + dy * d
                try:
                    pull_pose = self._pose(f"pull wire ({label})", px, py, 2.5, c, 1200)
                    lift_pose = self._pose("lift", px, py, 8.0, c, 800)
                    break
                except PlanError:
                    continue
            if pull_pose is None:
                raise PlanError(f"no reachable pull direction for target at ({x:.1f}, {y:.1f}) cm")
            s += [self._pose("approach above tab", x, y, self.approach_h, o, 1400, approach=True),
                  self._pose("descend to tab", x, y, 1.0, o, 900, approach=True),
                  self._pose("close gripper", x, y, 1.0, c, 600),
                  pull_pose,
                  lift_pose,
                  self._pose("move to safe bin", self.bin_xy[0], self.bin_xy[1], 10.0, c, 1500),
                  self._pose("release in bin", self.bin_xy[0], self.bin_xy[1], 10.0, o, 600)]
        elif cls == "switch":
            s += [self._pose("approach above switch", x, y, self.approach_h, c, 1400, approach=True),
                  self._pose("lower to switch", x - 1.5, y, 1.5, c, 900, approach=True),
                  self._pose("flip switch", x + 1.5, y, 1.5, c, 700),
                  self._pose("lift off", x + 1.5, y, self.approach_h, c, 700)]
        elif cls == "button":
            s += [self._pose("approach above button", x, y, self.approach_h, c, 1400, approach=True),
                  self._pose("press button", x, y, 0.5, c, 800, approach=True),
                  self._pose("release button", x, y, self.approach_h, c, 600)]
        else:
            raise PlanError(f"'{cls}' is information, not an actionable target")
        s.append(Step("retreat home", dict(self.home), 1500))
        return plan

    def build_taught_plan(self, colour: str, taught, track_id: int | None, action: str = "pull") -> Plan:
        """Sequence from TAUGHT servo poses (no inverse kinematics).
        action='touch': above -> touch point (slowly) -> hold -> lift off -> start. No grip, no pull.
        action='pull' : above -> grasp -> close -> pull up -> bin/release -> start."""
        above, grasp = taught.get(f"above_{colour}"), taught.get(f"grasp_{colour}")
        if above is None or grasp is None:
            raise PlanError(f"teach the ABOVE and TOUCH POINT poses for the {colour} wire first")
        if action == "grip":
            # touch with open pincers, close on the wire, hold, open again - never pulls
            closed = (taught.get("grip_closed") or {}).get(1, self.g_closed)
            a_open, g_open, g_closed = dict(above), dict(grasp), dict(grasp)
            a_open[1] = g_open[1] = self.g_open
            g_closed[1] = closed
            plan = Plan(f"tab_{colour}", track_id, (0.0, 0.0))
            plan.steps += [Step("open pincers above the wire (taught)", a_open, max(1800, self.big_ms)),
                           Step("lower to touch the wire (taught)", g_open, 2200),
                           Step("grip the wire", g_closed, 1000),
                           Step("hold the wire", g_closed, 2000),
                           Step("release", g_open, 800),
                           Step("lift off", a_open, 1500),
                           Step("return to start", dict(self.home), max(1800, self.big_ms))]
            return plan
        if action == "touch":
            plan = Plan(f"tab_{colour}", track_id, (0.0, 0.0))
            plan.steps += [Step("move above the wire (taught)", dict(above), max(1800, self.big_ms)),
                           Step("touch the wire (taught)", dict(grasp), 2200),
                           Step("hold on the wire", dict(grasp), 1500),
                           Step("lift off", dict(above), 1500),
                           Step("return to start", dict(self.home), max(1800, self.big_ms))]
            return plan
        closed = (taught.get("grip_closed") or {}).get(1, self.g_closed)
        opened = dict(above)
        opened[1] = self.g_open
        grasp_open = dict(grasp)
        grasp_open[1] = self.g_open
        grasp_closed = dict(grasp)
        grasp_closed[1] = closed
        above_closed = dict(above)
        above_closed[1] = closed
        plan = Plan(f"tab_{colour}", track_id, (0.0, 0.0))
        s = plan.steps
        s += [Step("open gripper above wire (taught)", opened, max(1800, self.big_ms)),
              Step("lower to wire (taught)", grasp_open, 1500),
              Step("close gripper", grasp_closed, 900),
              Step("pull wire up (taught)", above_closed, 1500)]
        bin_pose = taught.get("bin")
        if bin_pose is not None:
            b = dict(bin_pose)
            b[1] = closed
            s.append(Step("move to bin (taught)", b, 1800))
            b2 = dict(bin_pose)
            b2[1] = self.g_open
            s.append(Step("release wire", b2, 800))
        else:
            o = dict(above)
            o[1] = self.g_open
            s.append(Step("release wire", o, 800))
        s.append(Step("return to start", dict(self.home), max(1800, self.big_ms)))
        return plan

    def select_taught(self, colour: str, taught, track_id: int | None, action: str = "pull") -> bool:
        if self.phase in (EXECUTING, PAUSED):
            self.events.add("warn", "MISSION", "cannot select a new target while executing")
            return False
        try:
            plan = self.build_taught_plan(colour, taught, track_id, action)
        except PlanError as e:
            self.phase, self.plan, self.last_reject = REJECTED, None, str(e)
            self.events.add("warn", "MISSION", f"plan rejected: {e}")
            return False
        plan.token = self.sup.issue_approval_request()
        self.plan, self.phase, self.last_reject = plan, AWAITING_APPROVAL, None
        self.events.add("info", "MISSION", f"TAUGHT {action} of the {colour} wire - {len(plan.steps)} steps "
                                           f"awaiting operator approval")
        return True

    # ---------------------------------------------------------------- operator API
    def select(self, cls: str, xy: tuple[float, float], track_id: int | None) -> bool:
        if self.phase in (EXECUTING, PAUSED):
            self.events.add("warn", "MISSION", "cannot select a new target while executing")
            return False
        try:
            plan = self.build_plan(cls, xy, track_id)
        except PlanError as e:
            self.phase, self.plan, self.last_reject = REJECTED, None, str(e)
            self.events.add("warn", "MISSION", f"plan rejected: {e}")
            return False
        plan.token = self.sup.issue_approval_request()
        self.plan, self.phase, self.last_reject = plan, AWAITING_APPROVAL, None
        self.events.add("info", "MISSION",
                        f"target {cls} at ({xy[0]:.1f}, {xy[1]:.1f}) cm - plan of {len(plan.steps)} steps "
                        f"awaiting operator approval")
        return True

    def approve(self, arm) -> bool:
        if self.phase != AWAITING_APPROVAL or not self.plan:
            return False
        if not self.sup.consume_approval(self.plan.token):
            self.events.add("warn", "MISSION", "approval refused (expired, wrong token or not NOMINAL)")
            return False
        self.phase, self.step_idx, self.lost_frames = EXECUTING, 0, 0
        self.events.add("ok", "OPERATOR", f"plan APPROVED - executing ({self.plan.target_cls})")
        self._start_step(arm)
        return True

    def deny(self) -> None:
        if self.phase == AWAITING_APPROVAL:
            self.events.add("info", "OPERATOR", "plan denied by operator")
            self.phase, self.plan = IDLE, None

    def abort(self, arm) -> None:
        """Abort and retreat home slowly (grip kept). Allowed from PAUSED/SAFE_HOLD."""
        if self.phase in (EXECUTING, PAUSED, AWAITING_APPROVAL):
            self.events.add("warn", "OPERATOR", "task aborted - retreating home, grip kept")
            self.phase = ABORTED
            if self.sup.state != "ESTOP":
                home = dict(self.home)
                home.pop(1, None)
                arm.move(home, max(2500, self.big_ms))
            self.plan = None

    def cancel(self, reason: str) -> None:
        """Drop the current plan WITHOUT moving (used by E-STOP). A reset E-STOP
        must never resume an old task."""
        if self.phase in (EXECUTING, PAUSED, AWAITING_APPROVAL):
            self.events.add("warn", "MISSION", f"task cancelled: {reason}")
            self.phase, self.plan = ABORTED, None

    def reset(self) -> None:
        if self.phase in (COMPLETE, ABORTED, REJECTED, IDLE):
            self.phase, self.plan, self.last_reject = IDLE, None, None

    # ---------------------------------------------------------------- loop
    def _start_step(self, arm) -> None:
        st = self.plan.steps[self.step_idx]
        arm.move(st.servos, st.duration_ms)
        self.step_started = self.clock()
        self.events.add("info", "MISSION", f"step {self.step_idx + 1}/{len(self.plan.steps)}: {st.name}")

    def step_elapsed_ok(self) -> bool:
        if self.phase != EXECUTING or not self.plan:
            return False
        st = self.plan.steps[self.step_idx]
        return self.clock() - self.step_started >= st.duration_ms / 1000.0

    def tick(self, arm, arm_status, target_visible: bool | None) -> None:
        if self.phase == EXECUTING and not self.sup.motion_allowed:
            arm.hold()
            self.phase = PAUSED
            self.events.add("warn", "MISSION", "execution paused by safety supervisor")
            return
        if self.phase == PAUSED and self.sup.motion_allowed:
            self.phase = EXECUTING
            self.events.add("info", "MISSION", "execution resumed")
            self._start_step(arm)
            return
        if self.phase != EXECUTING or not self.plan:
            return
        st = self.plan.steps[self.step_idx]
        if st.approach and target_visible is not None:
            self.lost_frames = 0 if target_visible else self.lost_frames + 1
            if self.lost_frames >= self.lost_limit:
                self.sup.safe_hold("target lost during approach")
                return
        if self.step_elapsed_ok() and not arm_status.moving:
            self.step_idx += 1
            if self.step_idx >= len(self.plan.steps):
                self.phase = COMPLETE
                self.events.add("ok", "MISSION", "task complete - arm home")
            else:
                self._start_step(arm)

    def snapshot(self) -> dict:
        p = self.plan
        return {
            "phase": self.phase,
            "target": None if not p else {"cls": p.target_cls, "track": p.target_track,
                                          "xy_cm": [round(p.target_xy_cm[0], 1), round(p.target_xy_cm[1], 1)]},
            "steps": [] if not p else [{"name": s.name, "ms": s.duration_ms} for s in p.steps],
            "step_idx": self.step_idx,
            "reject_reason": self.last_reject,
            "rehearsal_offset_cm": self.rehearsal,
        }
