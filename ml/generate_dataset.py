"""Generate the synthetic mock-device dataset in YOLO format, plus an
inspection report (class counts, box sizes, sample mosaic).

    python ml/generate_dataset.py --train 900 --val 200 --test 200 --shift 200

Splits use disjoint seed ranges, so no scene appears in two splits.
'shift' is a held-out domain-shift test set (dim light, colour cast, blur,
heavy clutter) that the model never trains on.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from larry.vision import CLASSES  # noqa: E402
from larry.vision.scene import H, W, random_spec, render  # noqa: E402

SPLITS = {"train": (0, "normal"), "val": (100_000, "normal"), "test": (200_000, "normal"), "shift": (300_000, "shift")}


def write_split(out: Path, name: str, n: int, base_seed: int, difficulty: str) -> dict:
    img_dir, lbl_dir = out / "images" / name, out / "labels" / name
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)
    counts, sizes, decoys = Counter(), [], {}
    for i in range(n):
        seed = base_seed + i
        spec = random_spec(seed, difficulty)
        img, labels, decoy_boxes = render(spec)
        stem = f"{name}_{seed:06d}"
        cv2.imwrite(str(img_dir / f"{stem}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        lines = []
        for cid, (x1, y1, x2, y2) in labels:
            cx, cy, bw, bh = (x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H
            lines.append(f"{cid} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
            counts[CLASSES[cid]] += 1
            sizes.append(((x2 - x1) * (y2 - y1)) ** 0.5)
        (lbl_dir / f"{stem}.txt").write_text("\n".join(lines))
        decoys[stem] = [list(map(float, b)) for b in decoy_boxes]
    (out / f"decoys_{name}.json").write_text(json.dumps(decoys))
    return {"images": n, "difficulty": difficulty, "instances": dict(counts),
            "box_side_px": {"min": float(np.min(sizes)), "median": float(np.median(sizes)), "max": float(np.max(sizes))},
            "decoy_objects": int(sum(len(v) for v in decoys.values()))}


def mosaic(out: Path, split: str, path: Path, n: int = 12) -> None:
    files = sorted((out / "images" / split).glob("*.jpg"))[:n]
    tiles = []
    for f in files:
        img = cv2.imread(str(f))
        for line in (out / "labels" / split / (f.stem + ".txt")).read_text().splitlines():
            c, cx, cy, bw, bh = line.split()
            cx, cy, bw, bh = float(cx) * W, float(cy) * H, float(bw) * W, float(bh) * H
            p1, p2 = (int(cx - bw / 2), int(cy - bh / 2)), (int(cx + bw / 2), int(cy + bh / 2))
            cv2.rectangle(img, p1, p2, (80, 220, 230), 2)
            cv2.putText(img, CLASSES[int(c)], (p1[0], p1[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 220, 230), 1)
        tiles.append(cv2.resize(img, (320, 240)))
    rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
    cv2.imwrite(str(path), np.vstack(rows))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "synthetic"))
    ap.add_argument("--train", type=int, default=900)
    ap.add_argument("--val", type=int, default=200)
    ap.add_argument("--test", type=int, default=200)
    ap.add_argument("--shift", type=int, default=200)
    args = ap.parse_args()
    out = Path(args.out)
    report = {"generator": "larry.vision.scene (procedural, synthetic)", "classes": CLASSES, "image_size": [W, H], "splits": {}}
    for name, (base, diff) in SPLITS.items():
        n = getattr(args, name)
        print(f"[dataset] {name}: {n} images ({diff})")
        report["splits"][name] = write_split(out, name, n, base, diff)
    (out / "dataset.yaml").write_text(
        f"path: {out.as_posix()}\ntrain: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n" + "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "dataset_report.json").write_text(json.dumps(report, indent=2))
    mosaic(out, "train", reports / "dataset_samples_train.jpg")
    mosaic(out, "shift", reports / "dataset_samples_shift.jpg")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
