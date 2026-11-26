"""Taught poses: record real arm positions by jogging, then replay them.

This is the "teach and repeat" method used by industrial and EOD robots (and
by the kit's Labspace "Add Pos"). It does not depend on the inverse
kinematics, so it works before link lengths / joint directions are measured.

Pose names used by the pull-a-wire demo:
    above_<colour>   gripper open, a few cm above the wire's grab point
    grasp_<colour>   gripper open, fingers around the wire end / connector
    bin              where pulled wires are dropped (optional)
    grip_closed      only servo 1 matters: how far to close the gripper
"""
from __future__ import annotations

import json
import time
from pathlib import Path

COLOURS = ["red", "blue", "yellow", "green", "white", "black"]


class TaughtPoses:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.poses: dict[str, dict] = {}
        if self.path.exists():
            self.poses = json.loads(self.path.read_text())

    def save(self, name: str, servos: dict[int, int]) -> None:
        self.poses[name] = {"servos": {str(k): int(v) for k, v in servos.items()},
                            "saved": time.strftime("%Y-%m-%d %H:%M:%S")}
        self._write()

    def delete(self, name: str) -> bool:
        if self.poses.pop(name, None) is None:
            return False
        self._write()
        return True

    def get(self, name: str) -> dict[int, int] | None:
        p = self.poses.get(name)
        return None if p is None else {int(k): int(v) for k, v in p["servos"].items()}

    def ready_colours(self) -> list[str]:
        return [c for c in COLOURS if f"above_{c}" in self.poses and f"grasp_{c}" in self.poses]

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.poses, indent=2))

    def snapshot(self) -> dict:
        return {"poses": {k: {"servos": v["servos"], "saved": v["saved"]} for k, v in self.poses.items()},
                "ready": self.ready_colours()}
