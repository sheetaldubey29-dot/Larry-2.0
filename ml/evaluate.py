"""Evaluate the trained detector and the HSV baseline on the held-out
synthetic test set and the domain-shift set.

    python ml/evaluate.py

Outputs (reports/):
  eval.json                       all numbers shown on the dashboard model card
  conf_hist_<split>.png           confidence of true vs false positives
  false_positives_<split>.jpg     gallery of the highest-confidence false positives
  val_<split>/...                 Ultralytics PR curves + confusion matrix

Every number here comes from SYNTHETIC images. None of it is a measure of
performance on the real camera; see docs/MODEL_CARD.md.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from larry.vision import CLASSES  # noqa: E402
from larry.vision.detection import Detection, HSVBaseline, iou  # noqa: E402
from larry.vision.scene import H, W  # noqa: E402

DATA = ROOT / "data" / "synthetic"
REPORTS = ROOT / "reports"
OP_CONF = 0.35
IOU_T = 0.5


def load_gt(split: str):
    items = []
    for img in sorted((DATA / "images" / split).glob("*.jpg")):
        boxes = []
        for line in (DATA / "labels" / split / f"{img.stem}.txt").read_text().splitlines():
            c, cx, cy, bw, bh = line.split()
            cx, cy, bw, bh = float(cx) * W, float(cy) * H, float(bw) * W, float(bh) * H
            boxes.append((CLASSES[int(c)], (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)))
        items.append((img, boxes))
    decoys = json.loads((DATA / f"decoys_{split}.json").read_text())
    return items, decoys


def _inside(box, region) -> float:
    x1, y1 = max(box[0], region[0]), max(box[1], region[1])
    x2, y2 = min(box[2], region[2]), min(box[3], region[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    a = (box[2] - box[0]) * (box[3] - box[1])
    return inter / a if a > 0 else 0


def match(dets: list[Detection], gts, decoys, classes):
    """Greedy matching at IoU>=0.5. Returns per-class tp/fp/fn and a typed FP list."""
    tp, fp, fn = Counter(), Counter(), Counter()
    fps, tps_conf, fps_conf = [], [], []
    used = set()
    for d in sorted(dets, key=lambda d: -d.conf):
        if d.cls not in classes:
            continue
        best, bi = 0.0, None
        for i, (gc, gb) in enumerate(gts):
            if i in used or gc != d.cls:
                continue
            v = iou(d.box, gb)
            if v > best:
                best, bi = v, i
        if bi is not None and best >= IOU_T:
            used.add(bi)
            tp[d.cls] += 1
            tps_conf.append(d.conf)
            continue
        fp[d.cls] += 1
        fps_conf.append(d.conf)
        if any(_inside(d.box, r) > 0.5 or iou(d.box, r) > 0.3 for r in decoys):
            kind = "decoy object"
        elif any(iou(d.box, gb) > 0.3 and gc != d.cls for gc, gb in gts):
            kind = "wrong class"
        elif any(iou(d.box, gb) > 0.1 and gc == d.cls for gc, gb in gts):
            kind = "poor localisation / duplicate"
        else:
            kind = "background"
        fps.append((kind, d))
    for i, (gc, _) in enumerate(gts):
        if i not in used and gc in classes:
            fn[gc] += 1
    return tp, fp, fn, fps, tps_conf, fps_conf


def prf(tp, fp, fn, classes):
    rows = {}
    for c in classes:
        p = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else None
        r = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else None
        f1 = 2 * p * r / (p + r) if p and r else None
        rows[c] = {"tp": tp[c], "fp": fp[c], "fn": fn[c], "precision": None if p is None else round(p, 3),
                   "recall": None if r is None else round(r, 3), "f1": None if f1 is None else round(f1, 3)}
    T, F, N = sum(tp[c] for c in classes), sum(fp[c] for c in classes), sum(fn[c] for c in classes)
    P = T / (T + F) if T + F else 0.0
    R = T / (T + N) if T + N else 0.0
    rows["_all"] = {"tp": T, "fp": F, "fn": N, "precision": round(P, 3), "recall": round(R, 3),
                    "f1": round(2 * P * R / (P + R), 3) if P + R else 0.0}
    return rows


def run_detector(name, fn, items, decoys, classes, split):
    tp, fp, fn_, fps_all = Counter(), Counter(), Counter(), []
    tconf, fconf, times = [], [], []
    for img_path, gts in items:
        img = cv2.imread(str(img_path))
        t0 = time.perf_counter()
        dets = fn(img)
        times.append((time.perf_counter() - t0) * 1000)
        a, b, c, fps, tc, fc = match(dets, gts, decoys.get(img_path.stem, []), classes)
        tp.update(a), fp.update(b), fn_.update(c)
        fps_all += [(k, d, img_path) for k, d in fps]
        tconf += tc
        fconf += fc
    return {
        "per_class": prf(tp, fp, fn_, classes),
        "false_positive_types": dict(Counter(k for k, _, _ in fps_all)),
        "latency_ms": {"mean": round(float(np.mean(times)), 1), "p95": round(float(np.percentile(times, 95)), 1)},
        "_fps": fps_all, "_tconf": tconf, "_fconf": fconf,
    }


def conf_hist(res, split):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 3.2), dpi=120)
    bins = np.linspace(OP_CONF, 1, 14)
    ax.hist(res["_tconf"], bins=bins, alpha=0.75, label=f"true positives (n={len(res['_tconf'])})", color="#7fa34a")
    ax.hist(res["_fconf"], bins=bins, alpha=0.75, label=f"false positives (n={len(res['_fconf'])})", color="#d99a2b")
    ax.set_xlabel("confidence")
    ax.set_ylabel("detections")
    ax.set_title(f"YOLO confidence, {split} set (synthetic)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(REPORTS / f"conf_hist_{split}.png")
    plt.close(fig)


def fp_gallery(res, split, n=12):
    fps = sorted(res["_fps"], key=lambda t: -t[1].conf)[:n]
    tiles = []
    for kind, d, path in fps:
        img = cv2.imread(str(path))
        x1, y1, x2, y2 = (int(v) for v in d.box)
        pad = 40
        crop = img[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad].copy()
        cv2.rectangle(crop, (min(pad, x1), min(pad, y1)), (min(pad, x1) + x2 - x1, min(pad, y1) + y2 - y1), (40, 170, 230), 2)
        crop = cv2.resize(crop, (200, 160))
        cv2.rectangle(crop, (0, 0), (200, 34), (20, 20, 20), -1)
        cv2.putText(crop, f"{d.cls} {d.conf:.2f}", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (230, 230, 230), 1)
        cv2.putText(crop, kind, (4, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (60, 180, 230), 1)
        tiles.append(crop)
    if not tiles:
        return
    while len(tiles) % 4:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
    cv2.imwrite(str(REPORTS / f"false_positives_{split}.jpg"), np.vstack(rows))


def main() -> None:
    from ultralytics import YOLO

    REPORTS.mkdir(exist_ok=True)
    weights = ROOT / "models" / "larry_yolo.pt"
    model = YOLO(str(weights))
    hsv = HSVBaseline()
    tab_classes = [c for c in CLASSES if c.startswith("tab_")]

    def yolo_fn(img):
        r = model.predict(img, imgsz=416, conf=OP_CONF, verbose=False, device="cpu")[0]
        return [Detection(r.names[int(b.cls)], float(b.conf), tuple(b.xyxy[0].tolist())) for b in r.boxes]

    meta_path = ROOT / "runs" / "larry_yolo11n" / "meta.json"
    out = {
        "disclaimer": ("All metrics are measured on SYNTHETIC rendered images of the mock training device. "
                       "They do not show real-world performance; the model has not been validated on real "
                       "camera images."),
        "operating_conf": OP_CONF, "iou_threshold": IOU_T, "classes": CLASSES,
        "weights": str(weights.relative_to(ROOT)),
        "training": json.loads(meta_path.read_text()) if meta_path.exists() else None,
        "splits": {},
    }
    for split in ("test", "shift"):
        print(f"[eval] {split}")
        yaml_p = DATA / f"eval_{split}.yaml"
        yaml_p.write_text(f"path: {DATA.as_posix()}\ntrain: images/train\nval: images/{split}\n"
                          "names:\n" + "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
        val_dir = REPORTS / f"val_{split}"
        if val_dir.exists():
            shutil.rmtree(val_dir)
        m = model.val(data=str(yaml_p), imgsz=416, batch=16, device="cpu", plots=True, verbose=False,
                      project=str(REPORTS), name=f"val_{split}", exist_ok=True)
        ap50 = {CLASSES[int(c)]: round(float(a), 3) for c, a in zip(m.box.ap_class_index, m.box.ap50)}
        items, decoys = load_gt(split)
        y = run_detector("yolo", yolo_fn, items, decoys, CLASSES, split)
        b = run_detector("hsv", hsv.detect, items, decoys, tab_classes, split)
        y_tabs = prf(*(Counter({c: y["per_class"][c][k] for c in tab_classes}) for k in ("tp", "fp", "fn")), tab_classes)["_all"]
        conf_hist(y, split)
        fp_gallery(y, split)
        out["splits"][split] = {
            "images": len(items),
            "yolo": {"mAP50": round(float(m.box.map50), 3), "mAP50_95": round(float(m.box.map), 3),
                     "ap50_per_class": ap50,
                     **{k: v for k, v in y.items() if not k.startswith("_")}},
            "hsv_baseline": {**{k: v for k, v in b.items() if not k.startswith("_")},
                             "note": "colour thresholds only; cannot detect switch/button/clue_card"},
            "tabs_only_comparison": {"yolo": y_tabs, "hsv_baseline": b["per_class"]["_all"]},
        }
        print(json.dumps(out["splits"][split]["tabs_only_comparison"], indent=2))
    (REPORTS / "eval.json").write_text(json.dumps(out, indent=2))
    print(f"wrote {REPORTS / 'eval.json'}")


if __name__ == "__main__":
    main()
