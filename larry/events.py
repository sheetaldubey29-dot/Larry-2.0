"""Thread-safe event log shared by all subsystems."""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import asdict, dataclass


@dataclass
class Event:
    seq: int
    t: float
    level: str      # info | ok | warn | alert
    source: str     # SAFETY | MISSION | VISION | ARM | OPERATOR | SIM | SYSTEM
    message: str


class EventLog:
    def __init__(self, maxlen: int = 400):
        self._buf: deque[Event] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._seq = 0

    def add(self, level: str, source: str, message: str) -> Event:
        with self._lock:
            self._seq += 1
            ev = Event(self._seq, time.time(), level, source, message)
            self._buf.append(ev)
            return ev

    def since(self, seq: int) -> list[dict]:
        with self._lock:
            return [asdict(e) for e in self._buf if e.seq > seq]

    def recent(self, n: int = 100) -> list[dict]:
        with self._lock:
            return [asdict(e) for e in list(self._buf)[-n:]]
