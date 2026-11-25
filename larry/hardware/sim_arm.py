"""Simulated arm. All outputs are tagged source="sim".

Servo motion: each servo slews toward its target at a bounded rate.
Battery and temperature use simple synthetic models so the dashboard
has something to display; they are NOT calibrated to real hardware.
"""
from __future__ import annotations

from .base import ArmBackend, ArmStatus, PowerReading, ServoReading


class SimArm(ArmBackend):
    kind = "sim"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.positions: dict[int, float] = {k: float(v) for k, v in self.targets.items()}
        self.rates: dict[int, float] = {k: 0.0 for k in self.targets}
        self.max_rate = float(cfg["arm"].get("max_units_per_s", 900))
        self.voltage = 8.2          # synthetic 2S pack, full charge
        self.temps = {k: 28.0 for k in self.targets}
        self.faults: dict[int, str] = {}   # servo_id -> "stall"
        self._connected = False

    def connect(self) -> bool:
        self._connected = True
        return True

    @property
    def connected(self) -> bool:
        return self._connected

    def move(self, targets: dict[int, int], duration_ms: int) -> None:
        for sid, val in targets.items():
            tgt = self.clamp(sid, val)
            self.targets[sid] = tgt
            dist = abs(tgt - self.positions[sid])
            rate = dist / max(duration_ms / 1000.0, 1e-3)
            self.rates[sid] = min(rate, self.max_rate) if dist > 0 else 0.0

    def hold(self) -> None:
        for sid in self.targets:
            self.targets[sid] = int(round(self.positions[sid]))
            self.rates[sid] = 0.0

    def inject_fault(self, servo_id: int | None) -> None:
        """Simulate a stalled servo (for testing diagnostics). None clears."""
        if servo_id is None:
            self.faults.clear()
        else:
            self.faults[servo_id] = "stall"

    def step(self, dt: float) -> None:
        moving_load = 0.0
        for sid, pos in self.positions.items():
            tgt = self.targets[sid]
            err = tgt - pos
            if sid in self.faults or abs(err) < 0.5:
                if sid in self.faults and abs(err) > 0.5:
                    self.temps[sid] = min(80.0, self.temps[sid] + 4.0 * dt)
                continue
            rate = self.rates[sid] or self.max_rate
            delta = max(-rate * dt, min(rate * dt, err))
            self.positions[sid] = pos + delta
            moving_load += abs(delta)
            self.temps[sid] = min(70.0, self.temps[sid] + 0.0006 * abs(delta))
        for sid in self.temps:
            self.temps[sid] = max(28.0, self.temps[sid] - 0.15 * dt)
        # synthetic battery drain: idle draw + motion draw
        self.voltage = max(6.0, self.voltage - dt * 0.00012 - moving_load * 0.0000035)

    def status(self) -> ArmStatus:
        servos = [
            ServoReading(
                servo_id=sid,
                name=self.servo_cfg[sid]["name"],
                position=int(round(self.positions[sid])),
                target=self.targets[sid],
                temperature_c=round(self.temps[sid], 1),
                source="sim",
            )
            for sid in sorted(self.positions)
        ]
        # a stalled servo still counts as 'not arrived' - that is what lets the
        # supervisor's position-error check catch it
        moving = any(abs(self.targets[s] - self.positions[s]) > 2 for s in self.positions)
        pct = max(0.0, min(100.0, (self.voltage - 6.4) / (8.4 - 6.4) * 100))
        return ArmStatus(
            kind=self.kind,
            connected=self._connected,
            servos=servos,
            power=PowerReading(voltage=round(self.voltage, 2), source="sim", percent=round(pct, 1)),
            moving=moving,
        )
