import cv2
import numpy as np

from larry.vision.detection import find_marker


def test_finds_green_tape_flag_among_other_wires():
    img = np.full((480, 640, 3), (90, 140, 190), np.uint8)              # wood-ish desk
    cv2.line(img, (50, 100), (600, 120), (40, 40, 220), 3)              # red wire
    cv2.line(img, (60, 300), (580, 260), (200, 100, 30), 3)             # blue wire
    cv2.rectangle(img, (400, 200), (430, 240), (60, 170, 60), -1)       # green tape flag
    c, size, box = find_marker(img, "green")
    assert abs(c[0] - 415) < 3 and abs(c[1] - 220) < 3 and size >= 39


def test_no_marker_means_none():
    img = np.full((480, 640, 3), (90, 140, 190), np.uint8)
    assert find_marker(img, "green") is None
