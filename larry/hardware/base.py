"""Hardware abstraction for Larry's arm.

Every value carries a `source` so the dashboard can show whether it was
measured on hardware, simulated, or is only the last commanded value.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ServoReading:
    servo_id: int
    name: str
    position: int | None          # measured (hardware) or simulated position, 0-1000
    target: int                   # last commanded position
    temperature_c: float | None = None
    source: str = "sim"           # "hardware" | "sim"


@dataclass
class PowerReading:
    voltage: float | None
    source: str = "sim"
    percent: float | None = None


@dataclass
class ArmStatus:
    kind: str                     # "xarm" | "sim"
    connected: bool
    servos: list[ServoReading] = field(default_factory=list)
    power: PowerReading | None = None
    moving: bool = False
    error: str | None = None


class ArmBackend(ABC):
    kind: str = "abstract"

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.servo_cfg: dict[int, dict] = cfg["arm"]["servos"]
        self.targets: dict[int, int] = dict(cfg["arm"]["home"])

    # ---- limits --------------------------------------------------------
    def clamp(self, servo_id: int, value: float) -> int:
        lim = self.servo_cfg[servo_id]
        return int(max(lim["min"], min(lim["max"], round(value))))

    # ---- interface -----------------------------------------------------
    @abstractmethod
    def connect(self) -> bool: ...

    @property
    @abstractmethod
    def connected(self) -> bool: ...

    @abstractmethod
    def move(self, targets: dict[int, int], duration_ms: int) -> None:
        """Command servos. Non-blocking."""

    @abstractmethod
    def hold(self) -> None:
        """Freeze in place at the current measured position, keeping grip."""

    @abstractmethod
    def status(self) -> ArmStatus: ...

    def step(self, dt: float) -> None:
        """Advance simulation (no-op on hardware)."""

    def close(self) -> None:
        pass
