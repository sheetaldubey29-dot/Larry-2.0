"""Train the YOLO detector on the synthetic dataset (CPU).

    python ml/train.py --epochs 40

Fixed seed + deterministic mode for reproducibility. The run's arguments,
library versions and git commit are written to runs/<name>/meta.json, and the
best weights are copied to models/larry_yolo.pt for the runtime.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git_commit() -> str | None:
    git = Path.home() / "AppData/Local/GitHubDesktop"
    exe = next(iter(sorted(git.glob("app-*/resources/app/git/cmd/git.exe"))), None) if git.exists() else None
    try:
        return subprocess.check_output([str(exe or "git"), "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "synthetic" / "dataset.yaml"))
    ap.add_argument("--model", default="yolo11n.pt", help="pretrained COCO checkpoint to fine-tune")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--imgsz", type=int, default=416)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--name", default="larry_yolo11n")
    ap.add_argument("--out", default="models/larry_yolo.pt",
                    help="where to copy the best weights (use a new name to keep the old model)")
    args = ap.parse_args()

    import torch
    import ultralytics
    from ultralytics import YOLO

    t0 = time.time()
    model = YOLO(args.model)
    model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch, seed=args.seed,
                deterministic=True, device="cpu", workers=2, project=str(ROOT / "runs"), name=args.name,
                exist_ok=True, patience=15, plots=True, verbose=True,
                # colour augmentation kept modest: hue IS the class for wire tabs
                hsv_h=0.005, hsv_s=0.4, hsv_v=0.4, fliplr=0.5, mosaic=1.0)
    run_dir = ROOT / "runs" / args.name
    best = run_dir / "weights" / "best.pt"
    out = Path(args.out) if Path(args.out).is_absolute() else ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, out)
    meta = {"args": vars(args), "train_seconds": round(time.time() - t0, 1), "git_commit": git_commit(),
            "python": sys.version.split()[0], "torch": torch.__version__, "ultralytics": ultralytics.__version__,
            "platform": platform.platform(), "processor": platform.processor(), "device": "cpu"}
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
