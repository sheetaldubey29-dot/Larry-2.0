"""Evaluate a model on your REAL labelled photos (YOLO format).

    python ml/evaluate_real.py --data data/real/data.yaml --weights models/larry_yolo_real.pt

Uses the dataset's 'test' split if it has one, otherwise 'val'. Keep the test
photos out of training, or the numbers mean nothing. Writes
reports/eval_real.json and plots to reports/val_real/.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "real" / "data.yaml"))
    ap.add_argument("--weights", default=str(ROOT / "models" / "larry_yolo_real.pt"))
    ap.add_argument("--imgsz", type=int, default=416)
    args = ap.parse_args()

    from ultralytics import YOLO

    split = "test" if "test" in yaml.safe_load(Path(args.data).read_text()) else "val"
    m = YOLO(args.weights).val(data=args.data, split=split, imgsz=args.imgsz, device="cpu", plots=True,
                               project=str(ROOT / "reports"), name="val_real", exist_ok=True)
    names = m.names
    out = {
        "kind": "REAL camera images",
        "data": args.data, "split": split, "weights": args.weights,
        "mAP50": round(float(m.box.map50), 3), "mAP50_95": round(float(m.box.map), 3),
        "precision": round(float(m.box.mp), 3), "recall": round(float(m.box.mr), 3),
        "ap50_per_class": {names[int(c)]: round(float(a), 3) for c, a in zip(m.box.ap_class_index, m.box.ap50)},
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "eval_real.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
