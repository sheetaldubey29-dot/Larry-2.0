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

## Status (2026-11-26)

| Component | Status |
|---|---|
| Control software, safety supervisor, mission state machine | **Working**, 45 automated tests |
| Monitoring dashboard | **Working** with live data, on the real arm and in the simulator |
| xArm driver (`xarm` USB) | **Working on the real arm**: positions and battery read back; auto-reconnects if the controller stops answering |
| Arm-mounted camera (USB, camera 1) | **Working**, live in the dashboard |
| FIND & TOUCH: search → pick trigger wire → label → approve | **Working on the real arm** |
| FIND & TOUCH: camera-guided reach to touch the wire | **Experimental.** Built and runs, but has **not yet completed a touch on the real arm**; in simulation it only sometimes finishes. Always ends in a safe hold if it loses the wire |
| Teach & Repeat with GRIP (touch, grip, hold, release; never pulls) | **Working** (tested in simulation). Needs a wire taught on the real prop |
| Automatic aiming (camera → arm maths) | **Off on the real arm** until link lengths, joint directions and camera calibration are measured |
| Object detectors | YOLO11n trained on **synthetic images only** (not validated on real photos). Real prop uses the classical "wire ends" detector, which is noisy on a busy board |
| Battery and temperature | Battery measured on hardware. Temperature **sim only**, because the xArm library doesn't report it |
| Wheels, ultrasonic sensor, Jetson Nano deployment | **Not built** (Larry is a fixed arm) |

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

**Buttons that matter most**

| Button | What it does |
|---|---|
| **FIND & TOUCH WIRE** | Larry sweeps his head to find the device, picks the trigger wire, labels it **TRIGGER WIRE · REMOVE**, says why, and asks for approval. After **APPROVE** he reaches for it, guided by the camera (experimental) |
| **DEFUSE (TAUGHT)** | Larry reads a coloured clue card in the **CLUE CARD ZONE**, applies the rule in `config/larry.yaml`, and **grips the wire at the position you taught** (needs teaching first) |
| **GRIP <COLOUR> WIRE** | Runs the taught grip for that wire (after approval) |
| **APPROVE PLAN / DENY** | Nothing moves toward a wire without approval; it expires after 10 s |
| **E-STOP** (or Space) | Freezes the arm and **cancels** the task. Resetting it never resumes the old task |
| **RESET LARRY** | Stops everything, clears E-STOP / SAFE HOLD, slowly returns to the watch pose |

While FIND & TOUCH is running, every other button is ignored except APPROVE, DENY,
ABORT, E-STOP and RESET LARRY.

**Teaching a wire (Teach & Repeat panel, MANUAL mode)**
1. Choose the wire colour.
2. Jog the open pincers 3–5 cm above the wire, then **1 · SAVE ABOVE**.
3. Lower until the fingers are around the wire, then **2 · SAVE TOUCH POINT**.
4. Close S1 until it just holds the wire, then **3 · SAVE GRIP CLOSED**.

Keep the prop in exactly the same place afterwards: taught poses are fixed positions.

**Other modes**
- **ASSISTED**: click a confirmed box in the camera view. On the real arm this only
  works for wires you have taught.
- **MANUAL**: jog each joint (step size 10/25/50/100), toggle grip, home.
- **START TRIAL** records time, operator inputs and outcome to `data/trials/trials.csv`.
- **SAFE HOLD** (link lost, target lost, servo stall, low battery, arm not answering)
  freezes the arm and keeps the grip until RESUME, ABORT or RESET LARRY.

**PyCharm run options** (top-right run menu): 1 simulator · 2 arm check (read-only) ·
3 real arm + arm camera, rehearsal · 4 real arm + arm camera · 5 tests.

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
