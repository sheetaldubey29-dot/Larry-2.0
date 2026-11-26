"""Safety supervisor.

Implements the fallback the multi-rotor paper (Manoranjan et al., 2017)
proposed but never built: if something goes wrong, Larry FREEZES IN PLACE
AND KEEPS ITS GRIP instead of moving unpredictably.

States
  NOMINAL    motion allowed (still subject to operator approval)
  SAFE_HOLD  arm frozen, grip kept; operator must resume or abort
  ESTOP      latched emergency stop; operator must explicitly reset

Triggers for SAFE_HOLD
  * operator link lost (no heartbeat for link_timeout_s)
  * target lost while approaching it
  * battery below critical voltage (hardware reading)
  * servo not reaching its commanded position (stall / obstruction)
"""
from __future__ import annotations

import time
import uuid

from ..events import EventLog

NOMINAL, SAFE_HOLD, ESTOP = "NOMINAL", "SAFE_HOLD", "ESTOP"


class Supervisor:
    def __init__(self, cfg: dict, events: EventLog, clock=time.monotonic):
        s = cfg["safety"]
        self.link_timeout = float(s["link_timeout_s"])
        self.approval_ttl = float(s["approval_ttl_s"])
        self.batt_warn = float(s["battery_warn_v"])
        self.batt_crit = float(s["battery_critical_v"])
        self.pos_err_units = float(s["position_error_units"])
        self.pos_err_s = float(s["position_error_s"])
        self.events = events
        self.clock = clock
        self.state = NOMINAL
        self.reason: str | None = None
        self.last_heartbeat: float | None = None
        self.link_ok = False
        self._approval: tuple[str, float] | None = None
        self._pos_err_since: dict[int, float] = {}
        self._batt_warned = False

    # ------------------------------------------------------------ operator link
    def heartbeat(self) -> None:
        self.last_heartbeat = self.clock()
        if not self.link_ok:
            self.link_ok = True
            self.events.add("ok", "SAFETY", "operator link established")

    # ------------------------------------------------------------ transitions
    def estop(self, reason: str = "operator E-STOP") -> None:
        if self.state != ESTOP:
            self.state, self.reason = ESTOP, reason
            self._approval = None
            self.events.add("alert", "SAFETY", f"EMERGENCY STOP latched: {reason}")

    def reset_estop(self) -> bool:
        if self.state != ESTOP:
            return False
        if not self.link_ok:
            self.events.add("warn", "SAFETY", "E-STOP reset refused: operator link not healthy")
            return False
        self.state, self.reason = NOMINAL, None
        self.events.add("info", "SAFETY", "E-STOP reset by operator")
        return True

    def safe_hold(self, reason: str) -> None:
        if self.state == NOMINAL:
            self.state, self.reason = SAFE_HOLD, reason
            self._approval = None
            self.events.add("alert", "SAFETY", f"SAFE HOLD - freezing, grip kept: {reason}")

    def resume(self) -> bool:
        if self.state != SAFE_HOLD:
            return False
        if not self.link_ok:
            self.events.add("warn", "SAFETY", "resume refused: operator link not healthy")
            return False
        self.state, self.reason = NOMINAL, None
        self.events.add("info", "SAFETY", "SAFE HOLD cleared by operator")
        return True

    @property
    def motion_allowed(self) -> bool:
        return self.state == NOMINAL

    # ------------------------------------------------------------ approvals
    def issue_approval_request(self) -> str:
        token = uuid.uuid4().hex[:8]
        self._approval = (token, self.clock())
        return token

    def approval_pending(self) -> str | None:
        if self._approval and self.clock() - self._approval[1] <= self.approval_ttl:
            return self._approval[0]
        return None

    def approval_age(self) -> float | None:
        return None if not self._approval else self.clock() - self._approval[1]

    def consume_approval(self, token: str) -> bool:
        if not self.motion_allowed:
            return False
        if not self._approval or self._approval[0] != token:
            return False
        if self.clock() - self._approval[1] > self.approval_ttl:
            self.events.add("warn", "SAFETY", "approval expired - reselect the target")
            self._approval = None
            return False
        self._approval = None
        return True

    # ------------------------------------------------------------ periodic checks
    def check(self, arm_status, executing: bool, settled_expected: bool = False) -> None:
        """settled_expected: the current motion's commanded duration has elapsed,
        so measured positions should now be at their targets."""
        now = self.clock()
        if self.last_heartbeat is not None and now - self.last_heartbeat > self.link_timeout:
            if self.link_ok:
                self.link_ok = False
                self.events.add("alert", "SAFETY", f"operator link lost (> {self.link_timeout:.1f}s)")
            self.safe_hold("operator link lost")
        if arm_status is not None:
            p = arm_status.power
            if p and p.voltage is not None:
                if p.voltage < self.batt_crit:
                    self.safe_hold(f"battery critical {p.voltage:.2f} V")
                elif p.voltage < self.batt_warn and not self._batt_warned:
                    self._batt_warned = True
                    self.events.add("warn", "SAFETY", f"battery low {p.voltage:.2f} V")
            if executing and settled_expected:
                for s in arm_status.servos:
                    # the gripper (S1) is EXPECTED to stop short when it closes on a wire
                    # or hits its mechanical limit - that is not a fault
                    if s.position is None or s.servo_id == 1:
                        continue
                    if abs(s.position - s.target) > self.pos_err_units:
                        t0 = self._pos_err_since.setdefault(s.servo_id, now)
                        if now - t0 > self.pos_err_s:
                            self.safe_hold(f"servo {s.servo_id} ({s.name}) not reaching target")
                    else:
                        self._pos_err_since.pop(s.servo_id, None)
            else:
                self._pos_err_since.clear()

    def snapshot(self) -> dict:
        now = self.clock()
        return {
            "state": self.state,
            "reason": self.reason,
            "link_ok": self.link_ok,
            "heartbeat_age_s": None if self.last_heartbeat is None else round(now - self.last_heartbeat, 2),
            "link_timeout_s": self.link_timeout,
            "approval_pending": self.approval_pending(),
            "approval_ttl_s": self.approval_ttl,
            "approval_age_s": None if self.approval_age() is None else round(self.approval_age(), 1),
        }
