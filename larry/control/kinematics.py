"""Inverse/forward kinematics for Larry's arm (base yaw + 3 pitch joints + gripper).

Replaces Hiwonder's ArmIK package (used by follow_demo.py but not installed
here). Angle -> servo mapping reuses follow_demo.py's transformAngelAdaptArm
convention (4.16 units per degree, 500 = neutral):

    servo5 (shoulder) = 500 - (90 - shoulder_deg) * k     shoulder from horizontal, 90 = vertical
    servo4 (elbow)    = 500 + elbow_deg * k               relative, 0 = straight
    servo3 (wrist)    = 500 + wrist_deg * k               relative
    servo6 (base)     = (30 + yaw_deg) * k                yaw 90 deg = straight ahead (+y)

Coordinates are in cm in the base frame: x right, y forward, z up from the table.
Link lengths and joint directions MUST be measured/verified on the real arm
(see config 'links_cm' and 'joint_invert').
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class JointAngles:
    yaw: float       # deg
    shoulder: float  # deg from horizontal
    elbow: float     # deg relative
    wrist: float     # deg relative

    @property
    def tool_pitch(self) -> float:
        return self.shoulder + self.elbow + self.wrist


class ArmKinematics:
    def __init__(self, cfg: dict):
        a = cfg["arm"]
        L = a["links_cm"]
        self.l_base = float(L["base"])
        self.l_up = float(L["upper"])
        self.l_fore = float(L["fore"])
        self.l_tool = float(L["tool"])
        self.k = float(a["servo_units_per_deg"])
        self.invert = {int(k): bool(v) for k, v in a.get("joint_invert", {}).items()}
        self.limits = {int(k): (v["min"], v["max"]) for k, v in a["servos"].items()}

    # ---------------------------------------------------------------- IK
    def solve(self, x: float, y: float, z: float, pitch: float) -> JointAngles | None:
        """IK for a fixed tool pitch (deg from horizontal, -90 = pointing down)."""
        yaw = math.degrees(math.atan2(y, x))
        r = math.hypot(x, y)
        a = math.radians(pitch)
        rw = r - self.l_tool * math.cos(a)
        zw = (z - self.l_base) - self.l_tool * math.sin(a)
        d2 = rw * rw + zw * zw
        u, f = self.l_up, self.l_fore
        c = (d2 - u * u - f * f) / (2 * u * f)
        if c < -1.0 or c > 1.0:
            return None
        elbow = -math.acos(c)  # elbow-up solution
        shoulder = math.atan2(zw, rw) - math.atan2(f * math.sin(elbow), u + f * math.cos(elbow))
        sh, el = math.degrees(shoulder), math.degrees(elbow)
        wr = pitch - sh - el
        return JointAngles(yaw=yaw, shoulder=sh, elbow=el, wrist=wr)

    def solve_any(self, x: float, y: float, z: float,
                  pitches: tuple[float, ...] = (-90, -80, -70, -60, -50, -40, -30, -20, -10, 0)
                  ) -> tuple[JointAngles, dict[int, int]] | None:
        """Try tool pitches from straight down upward; return first that is in servo limits."""
        for p in pitches:
            ja = self.solve(x, y, z, p)
            if ja is None:
                continue
            servos = self.to_servos(ja)
            if servos is not None:
                return ja, servos
        return None

    # ---------------------------------------------------------------- FK
    def forward(self, ja: JointAngles) -> tuple[float, float, float]:
        s = math.radians(ja.shoulder)
        e = math.radians(ja.shoulder + ja.elbow)
        t = math.radians(ja.tool_pitch)
        r = self.l_up * math.cos(s) + self.l_fore * math.cos(e) + self.l_tool * math.cos(t)
        z = self.l_base + self.l_up * math.sin(s) + self.l_fore * math.sin(e) + self.l_tool * math.sin(t)
        yaw = math.radians(ja.yaw)
        return r * math.cos(yaw), r * math.sin(yaw), z

    def joint_points(self, ja: JointAngles) -> list[tuple[float, float, float]]:
        """Base, shoulder, elbow, wrist, tip positions (for drawing)."""
        yaw = math.radians(ja.yaw)
        pts = [(0.0, 0.0), (0.0, self.l_base)]
        r, z = 0.0, self.l_base
        acc = 0.0
        for length, ang in ((self.l_up, ja.shoulder), (self.l_fore, ja.elbow), (self.l_tool, ja.wrist)):
            acc += ang
            r += length * math.cos(math.radians(acc))
            z += length * math.sin(math.radians(acc))
            pts.append((r, z))
        return [(rr * math.cos(yaw), rr * math.sin(yaw), zz) for rr, zz in pts]

    # ------------------------------------------------------- servo mapping
    def _inv(self, sid: int, v: float) -> float:
        return 1000 - v if self.invert.get(sid) else v

    def to_servos(self, ja: JointAngles) -> dict[int, int] | None:
        k = self.k
        raw = {
            5: 500 - (90 - ja.shoulder) * k,
            4: 500 + ja.elbow * k,
            3: 500 + ja.wrist * k,
            6: (30 + ja.yaw) * k,
        }
        out = {}
        for sid, v in raw.items():
            v = self._inv(sid, v)
            lo, hi = self.limits[sid]
            if v < lo or v > hi:
                return None
            out[sid] = int(round(v))
        return out

    def from_servos(self, pos: dict[int, int | None]) -> JointAngles | None:
        if any(pos.get(s) is None for s in (3, 4, 5, 6)):
            return None
        k = self.k
        p = {s: self._inv(s, float(pos[s])) for s in (3, 4, 5, 6)}
        return JointAngles(
            yaw=p[6] / k - 30,
            shoulder=90 + (p[5] - 500) / k,
            elbow=(p[4] - 500) / k,
            wrist=(p[3] - 500) / k,
        )

    def reach_cm(self) -> float:
        return self.l_up + self.l_fore + self.l_tool
