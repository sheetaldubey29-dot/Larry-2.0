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

## Unresolved / needs the user or hardware
- Run on the real xArm: measure link lengths, joint directions, gripper values.
- Real camera calibration and **real labelled images**. No real-image accuracy exists yet.
- Manual vs assisted trials with a human operator (sim and hardware). The trial CSV starts empty.
- Wheels/ultrasonic and Jetson Nano deployment (no hardware here).
- Browser background-tab throttling can delay heartbeats; a hidden dashboard tab may
  trigger SAFE HOLD. That's the safe failure direction, but it can surprise you. Keep the station tab visible.
- IntelliJ IDEA isn't installed, so there were no IntelliJ projects to inspect.
