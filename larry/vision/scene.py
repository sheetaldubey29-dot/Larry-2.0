"""Procedural renderer for Larry's INERT mock training device.

The prop (as planned in the 'Robots in defense industry' research chat) is a
plain box with coloured jumper wires ending in grab-tabs/beads, a toggle
switch, a push button and a 'clue card' whose colour says which wire is the
correct one to pull. Nothing here models a real explosive device.

Used for:
  * the synthetic training/validation/test dataset (ml/generate_dataset.py)
  * the live simulated camera feed in the dashboard (larry/sim/world.py)

All images produced here are SYNTHETIC. A model trained only on them has not
been validated on real camera images (see docs/MODEL_CARD.md).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import CLASSES, WIRE_COLOURS

W, H = 640, 480

BGR = {
    "red": (40, 40, 205),
    "blue": (190, 95, 30),
    "yellow": (40, 205, 225),
    "green": (55, 160, 60),
    "orange": (20, 120, 240),
    "purple": (150, 50, 130),
    "white": (225, 225, 225),
    "black": (30, 30, 30),
}


@dataclass
class Wire:
    colour: str
    anchor: tuple[float, float]          # terminal point on the device
    tab: tuple[float, float]             # bead/tab centre (grab point)
    ctrl: tuple[float, float]            # bezier control point
    radius: float
    attached: bool = True


@dataclass
class Decoy:
    kind: str                            # block | bead | pen | paper
    colour: str
    centre: tuple[float, float]
    size: tuple[float, float]
    angle: float


@dataclass
class SceneSpec:
    seed: int
    table_bgr: tuple[int, int, int]
    table_noise: float
    device_centre: tuple[float, float]
    device_size: tuple[float, float]
    device_angle: float
    device_bgr: tuple[int, int, int]
    wires: list[Wire]
    switch: tuple[float, float] | None
    switch_on: bool
    button: tuple[float, float] | None
    button_bgr: tuple[int, int, int]
    clue: tuple[float, float] | None
    clue_colour: str | None
    decoys: list[Decoy] = field(default_factory=list)
    # photometric
    gain: float = 1.0
    cast: tuple[float, float, float] = (1.0, 1.0, 1.0)
    noise: float = 4.0
    blur: int = 0
    jpeg: int = 90
    shadow: bool = False
    light_dir: float = 0.0


def _jitter(rng, c, amt=18):
    return tuple(int(np.clip(v + rng.integers(-amt, amt + 1), 0, 255)) for v in c)


def random_spec(seed: int, difficulty: str = "normal") -> SceneSpec:
    """Random scene. difficulty: 'normal' (train/val/test) or 'shift' (held-out domain shift)."""
    rng = np.random.default_rng(seed)
    shift = difficulty == "shift"
    table = [(70, 90, 120), (90, 90, 90), (60, 75, 85), (120, 130, 140), (40, 50, 60), (110, 150, 180)]
    table_bgr = _jitter(rng, table[rng.integers(len(table))], 20)

    dw, dh = rng.uniform(240, 340), rng.uniform(160, 220)
    cx = rng.uniform(dw / 2 + 30, W - dw / 2 - 30)
    cy = rng.uniform(dh / 2 + 40, H - dh / 2 - 30)
    ang = rng.uniform(-18, 18)
    dev_cols = [(80, 80, 80), (60, 110, 140), (45, 45, 45), (70, 95, 85), (150, 150, 150)]
    dev_bgr = _jitter(rng, dev_cols[rng.integers(len(dev_cols))], 15)

    def local(px, py):
        a = math.radians(ang)
        return (cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a))

    n_w = int(rng.integers(2, 5))
    colours = list(rng.permutation(WIRE_COLOURS)[:n_w])
    wires = []
    for i, col in enumerate(colours):
        ax = -dw * 0.38 + i * dw * 0.14
        anchor = local(ax, -dh * 0.34)
        tx = -dw * 0.40 + rng.uniform(0, dw * 0.55)
        ty = rng.uniform(-dh * 0.05, dh * 0.38)
        tab = local(tx, ty)
        ctrl = local((ax + tx) / 2 + rng.uniform(-50, 50), rng.uniform(-dh * 0.3, dh * 0.3))
        wires.append(Wire(col, anchor, tab, ctrl, float(rng.uniform(12, 18))))
    # separate overlapping tabs
    for _ in range(30):
        moved = False
        for i in range(len(wires)):
            for j in range(i + 1, len(wires)):
                a, b = np.array(wires[i].tab), np.array(wires[j].tab)
                d = np.linalg.norm(a - b)
                if d < 40:
                    push = (a - b) / (d + 1e-6) * (40 - d) / 2
                    wires[i].tab = tuple(a + push)
                    wires[j].tab = tuple(b - push)
                    moved = True
        if not moved:
            break

    switch = local(dw * 0.30, -dh * 0.18) if rng.random() < 0.85 else None
    button = local(dw * 0.30, dh * 0.22) if rng.random() < 0.85 else None
    clue_col = str(rng.choice(colours)) if rng.random() < 0.8 else None
    clue = None
    if clue_col:
        clue = local(dw * 0.05, -dh * 0.62) if rng.random() < 0.5 else local(dw * 0.62, rng.uniform(-dh * 0.3, dh * 0.3))

    decoys = []
    n_dec = int(rng.integers(3, 8) if shift else rng.integers(0, 5))
    for _ in range(n_dec):
        for _try in range(20):
            p = (rng.uniform(20, W - 20), rng.uniform(20, H - 20))
            # keep decoys off the device
            a = math.radians(-ang)
            lx = (p[0] - cx) * math.cos(a) - (p[1] - cy) * math.sin(a)
            ly = (p[0] - cx) * math.sin(a) + (p[1] - cy) * math.cos(a)
            if abs(lx) > dw / 2 + 25 or abs(ly) > dh / 2 + 25:
                break
        kind = str(rng.choice(["block", "bead", "pen", "paper"], p=[0.35, 0.3, 0.2, 0.15]))
        col = str(rng.choice(["red", "blue", "yellow", "green", "orange", "purple", "white"]))
        size = (rng.uniform(14, 40), rng.uniform(10, 30)) if kind != "pen" else (rng.uniform(60, 110), rng.uniform(5, 8))
        decoys.append(Decoy(kind, col, p, size, float(rng.uniform(0, 180))))

    if shift:
        gain = rng.uniform(0.35, 0.6)
        cast = tuple(rng.uniform(0.75, 1.25, 3))
        noise = rng.uniform(8, 16)
        blur = int(rng.choice([3, 5, 7]))
        jpeg = int(rng.integers(35, 65))
    else:
        gain = rng.uniform(0.7, 1.25)
        cast = tuple(rng.uniform(0.9, 1.1, 3))
        noise = rng.uniform(1, 7)
        blur = int(rng.choice([0, 0, 0, 3]))
        jpeg = int(rng.integers(70, 96))

    return SceneSpec(
        seed=seed, table_bgr=table_bgr, table_noise=float(rng.uniform(4, 14)),
        device_centre=(cx, cy), device_size=(dw, dh), device_angle=ang, device_bgr=dev_bgr,
        wires=wires, switch=switch, switch_on=bool(rng.random() < 0.5), button=button,
        button_bgr=(40, 40, 200) if rng.random() < 0.6 else (35, 35, 35),
        clue=clue, clue_colour=clue_col, decoys=decoys,
        gain=gain, cast=cast, noise=noise, blur=blur, jpeg=jpeg,
        shadow=bool(rng.random() < (0.7 if shift else 0.3)), light_dir=float(rng.uniform(0, 360)),
    )


# ---------------------------------------------------------------- drawing
def _bezier(p0, p1, p2, n=24):
    t = np.linspace(0, 1, n)[:, None]
    pts = (1 - t) ** 2 * np.array(p0) + 2 * (1 - t) * t * np.array(p1) + t ** 2 * np.array(p2)
    return pts.astype(np.int32)


def _rot_rect(img, centre, size, angle, colour, thickness=-1):
    box = cv2.boxPoints(((float(centre[0]), float(centre[1])), (float(size[0]), float(size[1])), float(angle)))
    cv2.drawContours(img, [box.astype(np.int32)], 0, colour, thickness, lineType=cv2.LINE_AA)
    return box


def _clip_box(x1, y1, x2, y2):
    return (max(0.0, x1), max(0.0, y1), min(float(W - 1), x2), min(float(H - 1), y2))


def render(spec: SceneSpec, frame_rng: np.random.Generator | None = None,
           overlay_fn=None) -> tuple[np.ndarray, list[tuple[int, tuple]], list[tuple]]:
    """Render the scene.

    Returns (image BGR uint8, labels [(class_id, (x1,y1,x2,y2))], decoy boxes [(x1,y1,x2,y2)]).
    overlay_fn(img) is called before photometric effects (used to draw the sim gripper).
    """
    rng = frame_rng or np.random.default_rng(spec.seed + 999)
    img = np.empty((H, W, 3), np.float32)
    img[:] = spec.table_bgr
    tex = np.random.default_rng(spec.seed).normal(0, spec.table_noise, (H // 8, W // 8, 1)).astype(np.float32)
    img += cv2.resize(tex, (W, H), interpolation=cv2.INTER_CUBIC)[..., None]
    img = np.clip(img, 0, 255).astype(np.uint8)

    labels: list[tuple[int, tuple]] = []
    decoy_boxes: list[tuple] = []

    # decoys first (on the table)
    for d in spec.decoys:
        col = BGR[d.colour]
        if d.kind == "bead":
            r = int(d.size[0] / 2)
            cv2.circle(img, tuple(map(int, d.centre)), r, col, -1, cv2.LINE_AA)
            cv2.circle(img, (int(d.centre[0] - r / 3), int(d.centre[1] - r / 3)), max(2, r // 4), (240, 240, 240), -1)
            bx = (d.centre[0] - r, d.centre[1] - r, d.centre[0] + r, d.centre[1] + r)
        else:
            box = _rot_rect(img, d.centre, d.size, d.angle, col)
            if d.kind == "paper":
                cv2.drawContours(img, [box.astype(np.int32)], 0, (200, 200, 200), 1)
            bx = (box[:, 0].min(), box[:, 1].min(), box[:, 0].max(), box[:, 1].max())
        decoy_boxes.append(_clip_box(*bx))

    # device body with drop shadow
    sh = (spec.device_centre[0] + 8, spec.device_centre[1] + 10)
    shadow_layer = img.copy()
    _rot_rect(shadow_layer, sh, spec.device_size, spec.device_angle, (15, 15, 15))
    img = cv2.addWeighted(shadow_layer, 0.45, img, 0.55, 0)
    _rot_rect(img, spec.device_centre, spec.device_size, spec.device_angle, spec.device_bgr)
    _rot_rect(img, spec.device_centre, spec.device_size, spec.device_angle,
              tuple(int(c * 0.6) for c in spec.device_bgr), 3)
    inner = (spec.device_size[0] * 0.92, spec.device_size[1] * 0.88)
    _rot_rect(img, spec.device_centre, inner, spec.device_angle,
              tuple(min(255, int(c * 1.12)) for c in spec.device_bgr), 1)
    # terminal strip
    if spec.wires:
        a0, a1 = spec.wires[0].anchor, spec.wires[-1].anchor
        mid = ((a0[0] + a1[0]) / 2, (a0[1] + a1[1]) / 2)
        length = math.dist(a0, a1) + 40
        _rot_rect(img, mid, (length, 18), spec.device_angle, (25, 25, 25))
        for w in spec.wires:
            cv2.circle(img, tuple(map(int, w.anchor)), 5, (170, 170, 170), -1, cv2.LINE_AA)

    # switch
    if spec.switch:
        _rot_rect(img, spec.switch, (34, 22), spec.device_angle, (35, 35, 35))
        off = 7 if spec.switch_on else -7
        a = math.radians(spec.device_angle)
        lever = (spec.switch[0] + off * math.cos(a), spec.switch[1] + off * math.sin(a))
        _rot_rect(img, lever, (10, 16), spec.device_angle, (200, 200, 200))
        labels.append((CLASSES.index("switch"), _clip_box(spec.switch[0] - 22, spec.switch[1] - 18,
                                                          spec.switch[0] + 22, spec.switch[1] + 18)))
    # button
    if spec.button:
        c = tuple(map(int, spec.button))
        cv2.circle(img, c, 17, (60, 60, 60), -1, cv2.LINE_AA)
        cv2.circle(img, c, 12, spec.button_bgr, -1, cv2.LINE_AA)
        cv2.circle(img, (c[0] - 4, c[1] - 4), 3, (230, 230, 230), -1)
        labels.append((CLASSES.index("button"), _clip_box(c[0] - 18, c[1] - 18, c[0] + 18, c[1] + 18)))
    # clue card
    if spec.clue and spec.clue_colour:
        box = _rot_rect(img, spec.clue, (56, 38), spec.device_angle, (235, 235, 235))
        _rot_rect(img, spec.clue, (44, 26), spec.device_angle, BGR[spec.clue_colour])
        cv2.putText(img, "!", (int(spec.clue[0] - 4), int(spec.clue[1] + 7)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (20, 20, 20), 2, cv2.LINE_AA)
        labels.append((CLASSES.index("clue_card"), _clip_box(box[:, 0].min(), box[:, 1].min(),
                                                             box[:, 0].max(), box[:, 1].max())))
    # wires + tabs
    for w in spec.wires:
        col = BGR[w.colour]
        if w.attached:
            pts = _bezier(w.anchor, w.ctrl, w.tab)
        else:  # pulled loose: short dangling wire next to the tab
            pts = _bezier(w.tab, (w.tab[0] + 18, w.tab[1] - 10), (w.tab[0] + 34, w.tab[1] + 6), 12)
        cv2.polylines(img, [pts], False, tuple(int(c * 0.55) for c in col), 7, cv2.LINE_AA)
        cv2.polylines(img, [pts], False, col, 4, cv2.LINE_AA)
        c = tuple(map(int, w.tab))
        r = int(w.radius)
        cv2.circle(img, (c[0] + 3, c[1] + 4), r, (20, 20, 20), -1, cv2.LINE_AA)
        cv2.circle(img, c, r, col, -1, cv2.LINE_AA)
        cv2.circle(img, c, r, tuple(int(v * 0.6) for v in col), 2, cv2.LINE_AA)
        cv2.circle(img, (c[0] - r // 3, c[1] - r // 3), max(2, r // 4), (245, 245, 245), -1, cv2.LINE_AA)
        labels.append((CLASSES.index(f"tab_{w.colour}"), _clip_box(c[0] - r - 2, c[1] - r - 2, c[0] + r + 2, c[1] + r + 2)))

    if overlay_fn is not None:
        overlay_fn(img)

    # ---- photometric effects
    f = img.astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = math.radians(spec.light_dir)
    grad = ((xx - W / 2) * math.cos(a) + (yy - H / 2) * math.sin(a)) / max(W, H)
    f *= (1.0 + 0.35 * grad)[..., None]
    if spec.shadow:
        poly = np.array([[rng.uniform(0, W), 0], [rng.uniform(0, W), 0], [rng.uniform(0, W), H], [rng.uniform(0, W), H]], np.int32)
        mask = np.zeros((H, W), np.uint8)
        cv2.fillPoly(mask, [poly], 1)
        mask = cv2.GaussianBlur(mask.astype(np.float32), (41, 41), 0)
        f *= (1 - 0.4 * mask)[..., None]
    f *= spec.gain
    f *= np.array(spec.cast, np.float32)
    f += rng.normal(0, spec.noise, f.shape).astype(np.float32)
    out = np.clip(f, 0, 255).astype(np.uint8)
    if spec.blur:
        out = cv2.GaussianBlur(out, (spec.blur, spec.blur), 0)
    ok, enc = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, spec.jpeg])
    out = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return out, labels, decoy_boxes


def correct_wire(spec: SceneSpec) -> str | None:
    """Training-prop rule: the clue card's colour names the wire to pull."""
    if spec.clue_colour and any(w.colour == spec.clue_colour for w in spec.wires):
        return spec.clue_colour
    return None
