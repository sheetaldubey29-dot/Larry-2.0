"""Export the detector to ONNX (for the Jetson Nano / TensorRT later).

    python ml/export_onnx.py

On an original Jetson Nano (JetPack 4.x) convert with trtexec:
    trtexec --onnx=larry_yolo.onnx --saveEngine=larry_yolo.engine --fp16
Not yet tested on the Nano.
"""
from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    path = YOLO(str(ROOT / "models" / "larry_yolo.pt")).export(format="onnx", imgsz=416, opset=12, simplify=False)
    print(path)
