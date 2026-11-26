import cv2
import numpy as np

from larry.vision.detection import WireEndDetector


def _scene():
    """White sheet, two jumper wires ending in black connectors, plus an X-shaped
    crossing of a dark wire (which must NOT be reported as a connector)."""
    img = np.full((480, 640, 3), 230, np.uint8)
    cv2.line(img, (100, 300), (300, 300), (40, 40, 220), 4)          # red wire (BGR)
    cv2.rectangle(img, (300, 295), (335, 305), (10, 10, 10), -1)     # its connector
    cv2.line(img, (400, 100), (400, 300), (40, 200, 220), 4)         # yellow wire
    cv2.rectangle(img, (395, 300), (405, 336), (10, 10, 10), -1)     # its connector
    cv2.line(img, (450, 380), (520, 450), (15, 15, 15), 7)           # dark wire crossing itself
    cv2.line(img, (450, 450), (520, 380), (15, 15, 15), 7)
    return img


def test_finds_connectors_and_names_colours():
    dets = WireEndDetector().detect(_scene())
    found = sorted((d.cls, round(d.centre[0] / 10), round(d.centre[1] / 10)) for d in dets)
    assert ("tab_red", 32, 30) in found
    assert ("tab_yellow", 40, 32) in found


def test_ignores_wire_crossing():
    dets = WireEndDetector().detect(_scene())
    assert not any(440 < d.centre[0] < 530 and 370 < d.centre[1] < 460 for d in dets)
