import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from larry.config import load_config  # noqa: E402


@pytest.fixture
def cfg():
    c = load_config()
    c["arm"]["backend"] = "sim"
    c["vision"]["source"] = "sim"
    c["vision"]["detector"] = "hsv"
    return c


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


@pytest.fixture
def clock():
    return FakeClock()
