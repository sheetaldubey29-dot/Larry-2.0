# Work log — 2026-11-25

## Context gathered
- **Larry 2.0 doc** (Google Docs, school account): problem statement, requirements,
  constraints, two papers (IJERT 2015 gesture arm; JCHPS 2017 drone arm), the gaps
  Larry should fill, payload torque analysis, business-model notes.
- **"Robots in defense industry" chat** (research notes; the conversation
  meant by "Robotics in Defense"): picked the camera-guided EOD training robot with a mock
  device, human-in-the-loop, manual-vs-assisted measurement, and the Jetson Nano as
  a later step.
- **Existing code:** `OneDrive\Desktop\jetson-jcc` (speech_demo, ai_solution, ai_template,
  rockpaperscissors) and Classroom "Jetson Robotics Code" (colour_bead_text,
  colour_detector, follow_demo). Copied unchanged into `legacy/`; originals not modified.

## Environment (verified 2026-11-25)
- Lenovo 21KH, Intel i7-1355U (10 cores / 12 threads), 16 GB RAM, 684 GB free on C:
- GPU: Intel Iris Xe only. **No NVIDIA GPU or CUDA.** Intel GNA present (unused)
- Python 3.13.7 (only interpreter). IDEs: PyCharm 2025.2.2, VS Code 1.134, NetBeans 31.
  **IntelliJ IDEA is not installed** (the request asked for it; nothing to inspect)
- Git: only bundled with GitHub Desktop (2.56.1); no existing repositories
- Devices: integrated webcam + IR camera; Bluetooth serial ports. **xArm not connected**
  (`xarm.Controller('USB')` → "open failed"). No wheels or ultrasonic hardware found
- Larry2 venv: torch 2.15 CPU, ultralytics 8.4, opencv 5.1, fastapi 0.165, xarm 0.0.4

## Completed
- [x] Repo `PycharmProjects/Larry2` with its own `.venv`; Git checkpoints
- [x] Hardware abstraction: xArm USB driver + simulated arm
- [x] Kinematics (IK/FK) reusing the legacy servo mapping; calibration; payload model
- [x] Safety supervisor (SAFE HOLD keeps grip, latched E-STOP, link/target/stall/battery triggers)
- [x] Mission controller with reach-checked plans and expiring approvals
- [x] Synthetic mock-device renderer and 1,500-image dataset (train/val/test + domain shift)
- [x] HSV baseline (team's approach) + YOLO11n training and evaluation pipeline
- [x] Tracker with confirmation + filtering (Paper 1)
- [x] Simulated work cell with grasp/pull model and prop outcome
- [x] Trial recorder (manual vs assisted, SIM/HW tagged)
- [x] Control-station dashboard
- [x] Tools: hw_check, calibrate, capture_real
- [x] 21 automated tests passing
- [x] Docs: README, architecture + diagram, decisions, model card, test protocol

## Bugs found and fixed while testing
1. **HSV baseline recall 14% on clean scenes.** Beads merged with their same-coloured
   wires into one non-circular blob. Fixed with an 11 px elliptical opening (recall
   on the unit-test scenes went to 64%).
2. **The team's HSV ranges matched the device body.** With saturation floors of 60/100,
   olive and tan boxes counted as green/yellow and swallowed the beads. Raised to 130.
   *This matters for the real prop too: avoid green or yellow boxes, or re-tune.*
3. **Stalled servo not detected.** The sim reported a faulted servo as "not moving", so
   the mission advanced and the stall timer reset every step. The sim now reports it
   as still moving; the supervisor catches it 1.5 s after the move should have finished.
4. **Gripper counted as closed at home** (500 > midpoint), which logged a phantom
   "closed on nothing". The threshold is now 80% of the closed value.
5. **Flaky end-to-end test.** The selected track's confirmation can flicker between
   frames. `start_trial` now accepts a fixed `seed`, and the test retries selection.
6. **Training time.** The 40-epoch plan was ~2.5 h on CPU, so it was restarted at 15 epochs (D12).

## 2026-11-26 — first session on the real arm
- xArm found after replugging into another USB port (0483:5750). Battery 8.03 V, all 6 servos report.
- **Safety bug fixed:** driver targets defaulted to 500, so the first jog would have jumped the
  elbow from 711 to ~525. Targets now start at the measured positions (regression test added).
- Joint nudge test (+40 and back on S6, S5, S4, S3) via Larry's MANUAL mode: all joints moved
  and returned, supervisor stayed NOMINAL.
- Camera (icspring USB, index 1) is on the arm. With the arm upright it looked at the ceiling.
  Wrist S3 + tilts the camera toward the table: S3 487 -> 842 brought the wires into view.
  Saved as `arm.scan_pose`.
- **Not yet resolved:** joint directions vs the IK convention. S3 "+" tilted the camera *down*,
  while the IK treats "+" as tilt *up*, and FK puts the tool behind the base. `joint_invert`
  and `links_cm` are still unverified, so **ASSISTED mode is not safe on hardware yet**.
- YOLO (synthetic-trained) finds nothing on the real jumper wires. Added `WireEndDetector`
  ("wires"): finds black Dupont connectors on a white sheet and names them by wire colour.
  Tuned on 2 frames only; it still mislabels some points on the dark blue wire and fires
  everywhere on cluttered backgrounds. Supervised demos only; not a validated detector.

## Unresolved / needs the user or hardware
- Run on the real xArm: measure link lengths, joint directions, gripper values.
- Real camera calibration and **real labelled images**. No real-image accuracy exists yet.
- Manual vs assisted trials with a human operator (sim and hardware). The trial CSV starts empty.
- Wheels/ultrasonic and Jetson Nano deployment (no hardware here).
- Browser background-tab throttling can delay heartbeats; a hidden dashboard tab may
  trigger SAFE HOLD. That's the safe failure direction, but it can surprise you. Keep the station tab visible.
- IntelliJ IDEA isn't installed, so there were no IntelliJ projects to inspect.

## 2026-11-26 (afternoon) — demo on the Arduino-car prop
- Prop: an inert Arduino robot car with a breadboard and many coloured jumper wires.
- **First automatic-aiming run flipped the hand the wrong way** (untaught wire → IK with
  wrong wrist direction and fake calibration). Fixed: automatic aiming off on the real arm,
  wrist (S3) inverted, E-STOP cancels the task, no trial start mid-task, gripper stop not a
  fault, gripper opens to 120 (real limit ≈ 84), slower 3 s big moves.
- The arm dropped off USB / stopped answering several times. The camera stayed fine, so
  the fault is on the arm side (power, battery around 7.8–8.0 V under load, or the
  connector). Driver now auto-reconnects and SAFE HOLDs while lost.
- **FIND & TOUCH WIRE** built: search, pick and label the trigger wire, ask approval,
  camera-guided reach. On the real arm: search and decision work; the reach has not yet
  completed a touch (the first try was interrupted by other button presses, which are now
  blocked while it runs).
- Tried a green-marker variant (needs tape on the wire); now off by default in favour of
  patch locking.
- Added Teach & Repeat **GRIP** action, the **RESET LARRY** button, the on-screen
  **TRIGGER WIRE · REMOVE** label, and an auto-reconnecting video feed.
- Simulator gained an arm-camera view so the behaviour can be tested without hardware.

### Still open
- Teach the trigger wire on the real prop and test GRIP end to end.
- Tune and verify the FIND & TOUCH reach on the real arm (`autonomy.finger_px`,
  `touch_scale` in config/larry.yaml).
- Charge the battery or use the power adapter; check the arm's USB connector.
- Measure link lengths and joint directions and calibrate the camera before re-enabling
  automatic aiming.
