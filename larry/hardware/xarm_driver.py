"""Driver for the Hiwonder/LewanSoul xArm over USB, via the `xarm` package
(the same `xarm.Controller('USB')` used in the team's legacy scripts).

Positions and battery voltage are read back from the bus servos, so these
values are tagged source="hardware". The xarm library does not expose servo
temperature, so it is reported as None (not faked).
"""
from __future__ import annotations

import logging
import threading
import time

from .base import ArmBackend, ArmStatus, PowerReading, ServoReading
from .sim_arm import SimArm

log = logging.getLogger(__name__)


class XArmDriver(ArmBackend):
    kind = "xarm"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self._arm = None
        self._lock = threading.Lock()
        self._last_positions: dict[int, int | None] = {k: None for k in self.targets}
        self._last_voltage: float | None = None
        self._last_read = 0.0
        self._error: str | None = None

    def connect(self) -> bool:
        try:
            import xarm  # type: ignore

            self._arm = xarm.Controller("USB")
            self._error = None
            # Start from where the arm REALLY is. Otherwise targets default to the
            # home pose (500) and the first jog would jump a joint from its real
            # position to 500 +/- step - a large, sudden move.
            self._read(force=True)
            for sid, p in self._last_positions.items():
                if p is not None:
                    self.targets[sid] = int(p)
            return True
        except Exception as exc:  # device missing, hidapi missing, permission...
            self._arm = None
            self._error = f"xArm not available: {exc}"
            log.info(self._error)
            return False

    @property
    def connected(self) -> bool:
        return self._arm is not None

    def move(self, targets: dict[int, int], duration_ms: int) -> None:
        if not self._arm:
            self._error = "move ignored: arm not answering (reconnecting)"
            return
        cmd = []
        for sid, val in targets.items():
            v = self.clamp(sid, val)
            self.targets[sid] = v
            cmd.append([sid, v])
        try:
            with self._lock:
                self._arm.setPosition(cmd, int(duration_ms), wait=False)
        except Exception as exc:
            self._error = f"move failed: {exc}"
            log.warning(self._error)

    def hold(self) -> None:
        """Re-command the measured positions so the arm stops where it is.
        Servos stay powered, so the gripper keeps its grip."""
        self._read(force=True)
        hold = {sid: p for sid, p in self._last_positions.items() if p is not None}
        if hold:
            self.move(hold, 100)

    def _read(self, force: bool = False) -> None:
        now = time.monotonic()
        if self._arm is None:
            # lost the controller: try to reopen it every 2 s
            if now - self._last_read > 2.0:
                self._last_read = now
                self._reopen()
            return
        if not force and now - self._last_read < 0.2:
            return
        self._last_read = now
        try:
            with self._lock:
                for sid in self._last_positions:
                    self._last_positions[sid] = int(self._arm.getPosition(sid))
                self._last_voltage = float(self._arm.getBatteryVoltage())
            if self._error and self._error.startswith("read failed"):
                self._error = None
            self._fails = 0
        except Exception as exc:
            self._fails = getattr(self, "_fails", 0) + 1
            self._error = f"read failed: {exc}"
            if self._fails >= 3:                   # controller stopped answering: drop the handle
                log.warning("xArm not answering - will reconnect")
                self._arm = None

    def _reopen(self) -> None:
        try:
            import xarm  # type: ignore

            self._arm = xarm.Controller("USB")
            self._fails = 0
            with self._lock:
                for sid in self._last_positions:
                    self._last_positions[sid] = int(self._arm.getPosition(sid))
            for sid, p in self._last_positions.items():
                if p is not None:
                    self.targets[sid] = int(p)       # resume from where the arm really is
            self._error = None
            log.info("xArm reconnected")
        except Exception as exc:
            self._arm = None
            self._error = f"arm not answering - reconnecting ({exc})"

    def status(self) -> ArmStatus:
        self._read()
        servos = [
            ServoReading(
                servo_id=sid,
                name=self.servo_cfg[sid]["name"],
                position=self._last_positions.get(sid),
                target=self.targets[sid],
                temperature_c=None,
                source="hardware",
            )
            for sid in sorted(self.targets)
        ]
        moving = any(
            p is not None and abs(p - self.targets[s]) > 15 for s, p in self._last_positions.items()
        )
        return ArmStatus(
            kind=self.kind,
            connected=self.connected,
            servos=servos,
            power=PowerReading(voltage=self._last_voltage, source="hardware"),
            moving=moving,
            error=self._error,
        )

    def close(self) -> None:
        self._arm = None


def open_arm(cfg: dict) -> ArmBackend:
    """Return a connected backend according to cfg['arm']['backend']."""
    choice = cfg["arm"].get("backend", "auto")
    if choice in ("auto", "xarm"):
        drv = XArmDriver(cfg)
        if drv.connect():
            return drv
        if choice == "xarm":
            raise RuntimeError(drv._error or "xArm not found")
    sim = SimArm(cfg)
    sim.connect()
    return sim
