# Architectural decisions

**D1. The human approves every motion; vision is advisory.**
The model finds and locates parts, a person picks the target, and a motion plan
only runs after an explicit approval that expires after 10 s. This follows the
research conclusion ("AI finds and locates, human approves, robot executes")
and keeps the system non-autonomous.

**D2. Training props only; no disruptor or weapon functions.**
The doc lists a "water disruptor recoil" constraint. It is deliberately not
implemented. Hazard content is a colour-coded inert box rendered in the
simulator, and a physical cardboard prop for the hardware demo.

**D3. A simulator behind the same interfaces as the hardware.**
The arm was not connected while this was built, so `SimArm` and `SimWorld`
implement the same `ArmBackend` and camera roles. Everything simulated is
tagged `sim` end to end (telemetry, dashboard, trial CSV) so simulated
numbers can't be mistaken for hardware results.

**D4. Synthetic training data first, with an honest label.**
No real labelled photos exist yet. A procedural renderer produces unlimited
labelled images with controlled variation and a held-out *domain-shift* split.
This is good enough to build and test the pipeline, and it says nothing about
real-camera accuracy. The model card says so, and so does the dashboard.

**D5. YOLO11n (Ultralytics) on CPU.**
It's the smallest current YOLO, it fine-tunes from COCO weights in under an hour on a
laptop CPU, and it exports to ONNX/TensorRT for the Jetson later. Training is
seeded and deterministic, and each run writes its args, library versions and git
commit to `meta.json`.

**D6. Keep the team's HSV approach as the baseline.**
It's what the team already had (`colour_bead_text.py`), so comparing against it
shows what the trained model adds. Two fixes were needed to make it fair
(wire-stripping morphology and a higher saturation floor). They are documented in
the code and the work log.

**D7. Filter and confirm detections before they can drive the arm.**
This is Paper 1's moving-average + dead-band idea applied to camera targets,
plus 3-of-5-frame confirmation. Only confirmed tracks can be selected.

**D8. SAFE HOLD keeps the grip.**
This is Paper 2's proposed fallback: freeze in place without releasing. On the bus
servos that means re-commanding the measured position (servos stay powered),
not cutting power.

**D9. Reachability is checked before approval, not during motion.**
Every waypoint is solved by IK and checked against servo limits when the
plan is built. Unreachable targets are rejected with a reason.

**D10. A browser dashboard served by the robot process (FastAPI + plain JS).**
No build tooling (Node isn't installed), it works on any device on the network,
and the WebSocket gives a heartbeat for link-loss detection.

**D11. Git from GitHub Desktop's bundled binary.**
Git isn't on PATH on this PC. The repository uses
`%LOCALAPPDATA%\GitHubDesktop\app-*\resources\app\git\cmd\git.exe`, and it can be
opened directly in GitHub Desktop.

**D12. 15 training epochs instead of 40.**
On this i7-1355U a 416 px epoch takes about 4 minutes, so 40 epochs would take
~2.5 h. 15 epochs fit the session. More epochs can be run later with
`ml/train.py --epochs 40`.
