import numpy as np

from larry.control.calibration import Calibration
from larry.sim.world import SimWorld
from larry.vision import CLASSES
from larry.vision.detection import HSVBaseline, iou
from larry.vision.scene import H, W, random_spec, render


def test_render_labels_in_bounds():
    for seed in range(20):
        img, labels, decoys = render(random_spec(seed))
        assert img.shape == (H, W, 3) and img.dtype == np.uint8
        assert labels
        for cid, (x1, y1, x2, y2) in labels:
            assert 0 <= cid < len(CLASSES)
            assert 0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H


def test_render_deterministic():
    a, la, _ = render(random_spec(5), np.random.default_rng(0))
    b, lb, _ = render(random_spec(5), np.random.default_rng(0))
    assert np.array_equal(a, b) and la == lb


def test_hsv_baseline_finds_tabs_on_clean_scene():
    hits = total = 0
    base = HSVBaseline()
    for seed in range(30):
        spec = random_spec(seed)
        spec.decoys, spec.shadow, spec.gain, spec.cast, spec.blur = [], False, 1.0, (1, 1, 1), 0
        img, labels, _ = render(spec)
        dets = base.detect(img)
        for cid, box in labels:
            if not CLASSES[cid].startswith("tab_"):
                continue
            total += 1
            hits += any(d.cls == CLASSES[cid] and iou(d.box, box) > 0.3 for d in dets)
    assert hits / total > 0.7


def test_sim_world_grasp_and_pull():
    w = SimWorld(Calibration.load(None))
    colour = w.spec.wires[0].colour
    x, y = w.tab_table_xy(colour)
    w.update((x, y, 1.0), False)
    assert w.update((x, y, 1.0), True) == [f"gripper closed on {colour} tab"]
    msgs = w.update((x, y - 5.0, 2.0), True)
    assert w.prop.pulled == [colour]
    expected = "made_safe" if colour == w.answer else "buzzer"
    assert w.prop.outcome == expected and msgs
