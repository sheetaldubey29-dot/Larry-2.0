"""Simulated camera mounted on Larry's hand (looking along the gripper).

The work cell is flat (the table plane), so the view from any camera pose is
a homography of the overhead render: table (cm) -> image. This lets the
find / look / touch behaviour be tested in simulation exactly the way it runs
on the real arm-mounted camera. SIMULATED - geometry is idealised.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

W, H = 640, 480
F = 457.0                       # ~70 deg horizontal field of view
BACK_CM, UP_CM = 8.0, 2.5       # camera sits 8 cm behind and 2.5 cm above the fingertips


def camera_pose(tip, yaw_deg: float, pitch_deg: float):
    """Camera centre and rotation (rows = image right, image down, forward)."""
    p, y = math.radians(pitch_deg), math.radians(yaw_deg)
    d = np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])
    n = np.array([-math.sin(p) * math.cos(y), -math.sin(p) * math.sin(y), math.cos(p)])
    c = np.array(tip, float) - BACK_CM * d + UP_CM * n
    right = np.cross(d, n)
    right /= np.linalg.norm(right)
    down = np.cross(d, right)
    return c, np.vstack([right, down, d])


def finger_pixel() -> tuple[float, float]:
    """Where the fingertips project in the image (target point for touching)."""
    return W / 2, H / 2 + F * UP_CM / BACK_CM


def table_to_image(tip, yaw_deg, pitch_deg) -> np.ndarray:
    c, R = camera_pose(tip, yaw_deg, pitch_deg)
    K = np.array([[F, 0, W / 2], [0, F, H / 2], [0, 0, 1.0]])
    t = -R @ c
    return K @ np.column_stack([R[:, 0], R[:, 1], t])


def render_arm_view(overhead: np.ndarray, pixel_to_table: np.ndarray, tip, yaw_deg, pitch_deg,
                    table_bgr=(90, 100, 110)) -> np.ndarray:
    M = table_to_image(tip, yaw_deg, pitch_deg) @ pixel_to_table
    view = cv2.warpPerspective(overhead, M, (W, H), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=table_bgr)
    # part of the image that looks above the horizon: plain wall colour
    Hinv = np.linalg.inv(table_to_image(tip, yaw_deg, pitch_deg))
    ys, xs = np.mgrid[0:H:8, 0:W:8]
    pts = np.stack([xs.ravel(), ys.ravel(), np.ones(xs.size)])
    w = (Hinv @ pts)[2].reshape(ys.shape)
    sky = cv2.resize((w <= 0).astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST).astype(bool)
    view[sky] = (200, 200, 205)
    # gripper fingers at the bottom edge (they touch the edge, like the real camera)
    for s in (-1, 1):
        cv2.rectangle(view, (int(W / 2 + s * 55 - 18), H - 70), (int(W / 2 + s * 55 + 18), H), (25, 25, 25), -1)
    return view
