# Model card — Larry mock-device detector (YOLO11n)

> **Every number on this page comes from synthetic, computer-rendered images.**
> The model has **not** been tested on real camera photos. Expect real-world
> accuracy to be noticeably lower until it is fine-tuned on labelled real photos
> (see "Next steps").

## Purpose
This model finds the parts of Larry's **inert training prop** in the camera image so
an operator can select one with a click. It is advisory only: a person chooses
the target and approves every motion.

Classes: `tab_red`, `tab_blue`, `tab_yellow`, `tab_green` (grab-tabs on the jumper
wires), `switch`, `button`, `clue_card`.

## Data
- Generator: `larry/vision/scene.py`, a procedural renderer (OpenCV). Varies the table
  texture and colour, the device colour, pose and size, 2–4 wires with random routing,
  optional switch, button and clue card, 0–4 decoy objects of the same colours
  (beads, blocks, pens, paper), lighting gradient, shadows, colour cast, noise,
  blur and JPEG compression.
- Splits use disjoint seed ranges, so no scene appears twice:

| Split | Images | Notes |
|---|---|---|
| train | 900 | normal conditions |
| val | 200 | used for model selection |
| test | 200 | held out, same conditions as train |
| shift | 200 | **held out, never trained on**: dim light (gain 0.35–0.6), strong colour cast, blur 3–7 px, JPEG quality 35–65, 3–7 decoys |

- Instances are balanced: about 690–760 per class in train. Box side is 28–59 px (median 36) in 640×480 images.
- Inspection: `reports/dataset_report.json`, `reports/dataset_samples_*.jpg`.

## Training
YOLO11n (2.6 M params), fine-tuned from COCO weights. 15 epochs, image size 416,
batch 16, seed 7, deterministic, CPU only (i7-1355U), 38 min. Hue augmentation is
kept very small (0.005) because colour *is* the class for wire tabs.
Reproduce with `ml/generate_dataset.py`, then `ml/train.py --epochs 15`, then `ml/evaluate.py`.
The run metadata is in `runs/larry_yolo11n/meta.json` (local).

## Results (synthetic; operating point conf 0.35, IoU 0.5)

| | Test (in-distribution) | Shift (held out) |
|---|---|---|
| YOLO mAP50 | 0.995 | 0.995 |
| YOLO mAP50-95 | 0.963 | 0.911 |
| YOLO precision / recall (all classes) | 99.9% / 99.7% | 98.9% / 98.2% |
| **Wire tabs, YOLO** P / R | 99.8% / 99.5% | 98.5% / 97.4% |
| **Wire tabs, HSV baseline** P / R | 36.7% / 67.0% | 22.2% / 22.4% |
| YOLO false positives | 1 | 12 |
| HSV false positives (tabs only) | 679 | 484 |
| CPU latency per image, YOLO / HSV | ~40 ms / ~6 ms | ~37 ms / ~6 ms |

### False-positive analysis
- **YOLO, shift set:** 9 of 12 false positives are **wrong class**. A blue or yellow tab
  under a colour cast is called `tab_green`, and a dark `button` is called `switch`.
  The object is found but the colour is misread. **This is the most important failure
  mode**, because on the prop it means *pulling the wrong wire*.
  See `reports/false_positives_shift.jpg`.
- **HSV baseline:** most false positives are background regions and same-coloured
  decoys (beads and blocks off the device), plus the red clue card read as a red tab.
  It cannot tell context or shape, and under dim or colour-cast light its recall collapses
  (yellow recall 3.9%).
- Confidence distributions: `reports/conf_hist_test.png`, `reports/conf_hist_shift.png`.
  Confusion matrices: `reports/val_*/confusion_matrix_normalized.png`.

## Limitations (read before quoting numbers)
1. **Synthetic-to-real gap.** The renderer draws idealised circles, wires and boxes.
   Real beads, cables, reflections, motion blur and camera auto-exposure look
   different. Near-perfect synthetic scores mainly show that the *rendered* task is easy.
2. **Colour depends on lighting.** Colour casts already cause colour-class errors.
   A real camera's white balance will cause more.
3. **One prop design.** Other layouts, wire colours or tab shapes are not covered.
4. **Small objects.** Tabs are ~30–40 px. A camera further away will lose them.
5. **No occlusion by the gripper** in training, so detections near the gripper during
   motion are less reliable (the tracker and the safety "target lost" rule help).
6. **Not a hazard detector.** It recognises parts of this specific inert training
   prop. It makes no claim about real devices.

## Mitigations already in the system
- The operator must click and approve. The clue-card suggestion is advisory.
- 3-of-5-frame confirmation plus filtering before a detection is selectable.
- SAFE HOLD if the target disappears during the approach.

## Next steps
1. Capture 200–500 real photos (`python -m larry.tools.capture_real`) with varied light,
   angle, distance and clutter. Label them with the same classes.
2. Fine-tune from `models/larry_yolo.pt`. **Report real-image metrics in a separate table.**
3. Put a white/grey reference card in view, or lock the camera's white balance, to reduce
   colour-class errors.
4. Consider requiring the operator to confirm the colour for wire actions.
