# Larry 2.0 — human-supervised EOD training robot

**Guardian Autonomous** · school robotics project · inert training props only

Bomb-squad robots still leave the operator to work out what an object is and
where to grab it from a video feed, and the published projects we reviewed
never measured how well their robots worked. Larry 2.0 adds **perception**
(a trained detector finds the parts of a mock device), **safe movement**
(filtered targets, reachability checks, safe-hold fallback) and **real
measurement** (a trial recorder that compares manual control with
click-to-act).

The vision model only says *what* and *where*. A human picks or confirms
the target and **approves every motion plan** before Larry moves.

> Scope and safety: all hazard content is an **inert training prop**: a
> box with coloured jumper wires, a switch, a button and a "clue card". There
> are no weapon, disruptor or targeting functions, and none should be added.

![architecture](docs/architecture.svg)

## What's real and what's simulated (on this PC, today)

| Component | Status |
|---|---|
| Control software, safety supervisor, mission state machine, IK | **Working**, 21 automated tests |
| Monitoring dashboard | **Working**, live data from the runtime |
| xArm driver (`xarm` USB) | **Written, not yet run on hardware**: the arm was not plugged in. Runtime falls back to the simulated arm and labels it SIM |
| Camera | Laptop webcam detected. Default feed is a **synthetic render** of the mock device (labelled SIM) |
| Object detector (YOLO11n) | Trained on **synthetic images only**. Metrics are synthetic; **not validated on real photos** |
| Battery and temperature | Battery: measured on hardware, **synthetic model in sim**. Temperature: **sim only**, because the xArm library doesn't report it |
| Wheels, ultrasonic sensor, Jetson Nano deployment | **Not built.** No hardware was detected on this PC. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#roadmap) |

## Quick start (Windows PowerShell)

```powershell
cd C:\Users\sanja\PycharmProjects\Larry2
.\.venv\Scripts\python.exe -m larry
```
Open http://127.0.0.1:8765. Options: `--source webcam` (real camera),
`--arm sim|xarm|auto`, `--detector yolo|hsv|auto`.

Run the tests:
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
```

Rebuild the dataset, retrain and re-evaluate (CPU, ~1 h at 15 epochs):
```powershell
.\.venv\Scripts\python.exe ml\generate_dataset.py
.\.venv\Scripts\python.exe ml\train.py --epochs 15
.\.venv\Scripts\python.exe ml\evaluate.py
```

### Fresh setup on another machine
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Using the control station

1. **ASSISTED** mode: click a *confirmed* (solid) box in the camera view, then check
   the plan in the Supervision panel and press **APPROVE PLAN** within 10 s.
   The clue card's colour shows as a *suggestion* only.
2. **MANUAL** mode: jog each joint with ± and use TOGGLE GRIP / HOME. This is the
   comparison baseline, and every press counts as an operator input.
3. **START TRIAL** records time, operator inputs and outcome to
   `data/trials/trials.csv`. Do about 20 trials per mode, as the research plan says.
4. **E-STOP** (button or Space) latches until **RESET E-STOP**.
   **SAFE HOLD** (link lost, target lost, servo stall, low battery) freezes the
   arm and keeps the grip until you press RESUME or ABORT · RETREAT.

## Hardware bring-up (when the arm is connected)

```powershell
.\.venv\Scripts\python.exe -m larry.tools.hw_check              # positions + battery, read-only
.\.venv\Scripts\python.exe -m larry.tools.hw_check --wiggle 4   # check joint direction
.\.venv\Scripts\python.exe -m larry.tools.calibrate             # camera -> table cm
.\.venv\Scripts\python.exe -m larry.tools.capture_real          # photos for real-data labelling
.\.venv\Scripts\python.exe -m larry --source webcam --arm xarm
```
Before trusting any motion, measure and set `links_cm`, `joint_invert` and
`gripper_closed` in `config/larry.yaml`. See [docs/TEST_PROTOCOL.md](docs/TEST_PROTOCOL.md).

## Repository layout

```
larry/            runtime package
  hardware/       ArmBackend, xArm USB driver, simulated arm
  control/        filters (Paper 1), IK, calibration, payload, safety, mission
  vision/         mock-device renderer, HSV baseline + YOLO, tracker
  sim/            simulated work cell (grasp/pull model, prop outcome)
  metrics/        trial logger
  server/         FastAPI app (REST, WebSocket, MJPEG)
  tools/          hw_check, calibrate, capture_real
dashboard/        control station UI (HTML/CSS/JS, no build step)
ml/               generate_dataset, train, evaluate
config/           larry.yaml (all tunables; MEASURE = must measure on hardware)
docs/             architecture, decisions, model card, test protocol, work log
reports/          dataset + evaluation outputs (shown on the dashboard)
legacy/           untouched copies of the team's earlier scripts
tests/            pytest suite
```

## Documents
- **[HARDWARE_GUIDE](docs/HARDWARE_GUIDE.md): connect the real arm and camera, build the prop, train on your own photos, publish on GitHub**
- [ARCHITECTURE](docs/ARCHITECTURE.md): how it works, requirement mapping, feasibility, roadmap
- [DECISIONS](docs/DECISIONS.md): architectural decisions and why
- [MODEL_CARD](docs/MODEL_CARD.md): detector data, training, results and limitations
- [TEST_PROTOCOL](docs/TEST_PROTOCOL.md): how to collect the real numbers
- [WORKLOG](docs/WORKLOG.md): completed work, bugs found, open issues
