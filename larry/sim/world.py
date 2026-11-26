"""Simulated work cell: the inert mock device on the table, seen by a
simulated overhead camera, plus a very simple grasp model.

Grasp model (deliberately simple, and SIMULATED):
  * if the gripper closes while the tool tip is within GRASP_RADIUS_CM of a
    tab and below GRASP_HEIGHT_CM, the tab is held
  * a held tab follows the tool tip; once it has moved more than
    pull_distance from where it started, its wire counts as pulled
  * pulling the wrong wire (per the clue card) triggers the prop's
    simulated 'buzzer' = task failure; the right wire = 'made safe' LED
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from ..control.calibration import Calibration
from ..vision.scene import SceneSpec, correct_wire, random_spec, render

GRASP_RADIUS_CM = 1.8
GRASP_HEIGHT_CM = 3.0


@dataclass
class PropState:
    outcome: str | None = None    # None | "made_safe" | "buzzer"
    pulled: list[str] | None = None


class SimWorld:
    def __init__(self, calib: Calibration, pull_distance_cm: float = 4.0, seed: int = 4242):
        self.calib = calib
        self.pull_distance = pull_distance_cm
        self.frame_rng = np.random.default_rng(1)
        self.new_scene(seed)

    def new_scene(self, seed: int) -> None:
        # keep the device inside the arm's comfortable reach band in the sim image
        for s in range(seed, seed + 500):
            spec = random_spec(s)
            ok = True
            for w in spec.wires:
                x, y = self.calib.pixel_to_table(*w.tab)
                if not (9.0 <= math.hypot(x, y) <= 24.0 and y > 7.0):
                    ok = False
            if ok and len(spec.wires) >= 3 and spec.clue_colour:
                break
        spec.decoys = spec.decoys[:3]
        # steady 'camera' for the live view: no per-frame random shadow or blur
        spec.shadow, spec.blur, spec.noise, spec.gain, spec.jpeg = False, 0, 3.0, 1.0, 85
        spec.cast = (1.0, 1.0, 1.0)
        self.spec: SceneSpec = spec
        self.seed = spec.seed
        self.start_tabs = {w.colour: w.tab for w in spec.wires}
        self.held: str | None = None
        self.prop = PropState(pulled=[])
        self.tip_px: tuple[float, float] | None = None
        self.tip_z = 30.0
        self.gripper_closed = False

    @property
    def answer(self) -> str | None:
        return correct_wire(self.spec)

    def tab_table_xy(self, colour: str) -> tuple[float, float] | None:
        for w in self.spec.wires:
            if w.colour == colour:
                return self.calib.pixel_to_table(*w.tab)
        return None

    def update(self, tip_xyz: tuple[float, float, float] | None, gripper_closed: bool) -> list[str]:
        """Advance the grasp model. Returns human-readable sim events."""
        events: list[str] = []
        if tip_xyz is None:
            return events
        x, y, z = tip_xyz
        self.tip_px = self.calib.table_to_pixel(x, y)
        self.tip_z = z
        if gripper_closed and not self.gripper_closed and self.held is None:
            for w in self.spec.wires:
                tx, ty = self.calib.pixel_to_table(*w.tab)
                if math.hypot(tx - x, ty - y) <= GRASP_RADIUS_CM and z <= GRASP_HEIGHT_CM:
                    self.held = w.colour
                    events.append(f"gripper closed on {w.colour} tab")
                    break
            else:
                events.append("gripper closed on nothing")
        if not gripper_closed and self.gripper_closed and self.held:
            events.append(f"released {self.held} tab")
            self.held = None
        self.gripper_closed = gripper_closed
        if self.held:
            for w in self.spec.wires:
                if w.colour == self.held:
                    w.tab = self.tip_px
                    sx, sy = self.calib.pixel_to_table(*self.start_tabs[w.colour])
                    if w.attached and math.hypot(x - sx, y - sy) >= self.pull_distance:
                        w.attached = False
                        self.prop.pulled.append(w.colour)
                        if self.prop.outcome is None:
                            if w.colour == self.answer:
                                self.prop.outcome = "made_safe"
                                events.append(f"{w.colour} wire pulled - prop LED: MADE SAFE (training)")
                            else:
                                self.prop.outcome = "buzzer"
                                events.append(f"{w.colour} wire pulled - prop BUZZER: wrong wire (training)")
        return events

    def _draw_tool(self, img: np.ndarray) -> None:
        if self.tip_px is None:
            return
        u, v = self.tip_px
        if not (-50 < u < 690 and -50 < v < 530):
            return
        # gripper shadow grows with height; jaws open/closed
        r = int(10 + max(0.0, self.tip_z) * 0.9)
        overlay = img.copy()
        cv2.circle(overlay, (int(u + 6 + self.tip_z * 0.4), int(v + 8 + self.tip_z * 0.4)), r, (20, 20, 20), -1, cv2.LINE_AA)
        cv2.addWeighted(overlay, 0.35, img, 0.65, 0, img)
        gap = 6 if self.gripper_closed else 16
        for s in (-1, 1):
            cv2.rectangle(img, (int(u + s * gap - 4), int(v - 14)), (int(u + s * gap + 4), int(v + 6)), (175, 175, 180), -1)
            cv2.rectangle(img, (int(u + s * gap - 4), int(v - 14)), (int(u + s * gap + 4), int(v + 6)), (90, 90, 95), 1)
        cv2.rectangle(img, (int(u - gap - 6), int(v - 24)), (int(u + gap + 6), int(v - 14)), (120, 120, 125), -1)

    def render(self, arm_camera_pose=None) -> np.ndarray:
        """Overhead view, or (arm_camera_pose = (tip_xyz, yaw_deg, pitch_deg)) the view
        from a camera mounted on Larry's hand."""
        if arm_camera_pose is None:
            img, _, _ = render(self.spec, self.frame_rng, overlay_fn=self._draw_tool)
            return img
        from .arm_camera import render_arm_view

        overhead, _, _ = render(self.spec, self.frame_rng)
        tip, yaw, pitch = arm_camera_pose
        return render_arm_view(overhead, self.calib.H, tip, yaw, pitch, self.spec.table_bgr)
