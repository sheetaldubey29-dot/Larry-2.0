# Larry 2.0 — human-supervised EOD training robot

**Guardian Autonomous** · school robotics project · inert training props only

Larry is a 5-DOF robotic arm (Hiwonder xArm, Jetson Infinity kit) with a camera on
its hand. It **looks around, finds a mock "bomb" (an inert Arduino-car training
prop), works out which wire is the trigger wire, labels it, asks a human for
permission, and then reaches out to touch and grip it**. Everything is run and
watched from a browser control station.

> Scope and safety: every "bomb" here is an **inert training prop** (wires, a
> breadboard, a switch). There are no weapon, disruptor or targeting functions, and
> none should be added. A human approves every move toward the device.

## Demo videos

**🎬 [Watch the narrated demo film](media/demo/larry-2.0-demo-film.mp4)** (2:27, voice-over, music, real U.S. DoD EOD footage from DVIDS,
Guardians Autonomous branding: why it matters → the problem → find → identify → human approval →
teach and grip). Rebuild it with `python media/make_demo_film.py` (needs the source clips and the
offline Piper voice; see the top of the script).

**⚡ [Watch the 1-minute version](media/demo/larry-2.0-demo-film-60s.mp4)** (build it with
`python media/make_demo_film.py --short`).

**▶ [Watch the demo reel](media/demo/larry-demo-reel.mp4)** (2:06, captioned, no audio). The
full recordings are below. Rebuild the reel with `python media/make_reel.py`.

| Video | What it shows |
|---|---|
| [Find and label the trigger wire](media/demo/larry-find-and-label-trigger-wire.mp4) (3:47) | Larry searches with his head camera, finds the prop and marks **TRIGGER WIRE · REMOVE**; the control station during real-arm runs |
| [Teaching and the dashboard](media/demo/larry-teach-and-dashboard.mp4) (0:34) | Teaching Larry the wire's above / touch / grip positions; event log, trial results, model evaluation, architecture |
| [Control station tour](media/demo/larry-control-station-tour-short.mp4) (0:09) | Quick tour of the panels |

## The problem

Bomb-disposal (EOD) robots keep people away from dangerous objects, but:

1. **They can't tell what they're looking at.** The operator has to work out from a
   video feed what the object is and where to grab it, during the most dangerous part
   of the job.
2. **They're slow and awkward to control.** Most are driven joint by joint.
3. **They have no safe fallback.** If the link drops or something goes wrong, behaviour
   is unpredictable.
4. **The published research projects we reviewed never measured their results.**
   Both papers (a gesture-controlled arm, IJERT 2015, and a drone-mounted arm,
   JCHPS 2017) reported "it worked" without numbers.

## What Larry 2.0 does about it

| Gap | Larry 2.0 |
|---|---|
| Can't recognise the object | Camera + computer vision find the device and its wires; Larry **names the trigger wire and explains why** (out loud and on screen) |
| Slow, joint-by-joint control | One button: **FIND & TOUCH WIRE**, or click-to-act. Manual jog is kept as the comparison baseline |
| Shaky input moves the arm (Paper 1) | Detections are smoothed and must be confirmed over several frames before Larry acts |
| No safe fallback (Paper 2 proposed one, never built it) | **SAFE HOLD** freezes the arm and keeps its grip if the operator link drops, the target is lost, a joint stalls or the arm stops answering. **E-STOP** and **RESET LARRY** |
| Human must stay in charge | **Nothing moves toward the device without operator approval**, which expires after 10 s |
| No measured results | Trial recorder (time, operator inputs, outcome), model evaluation, test protocol, 45 automated tests |

## How it works

```
 arm camera ──► vision (wire detector, image-patch tracker) ──► decision (trigger-wire rule)
                                                                        │
 operator ◄── control station (browser) ◄── telemetry ◄─────────────────┤
    │  APPROVE / E-STOP / RESET                                          ▼
    └──────────────────────────────────────► safety supervisor ──► arm (xArm over USB)
```

1. **Find:** Larry sweeps his base, scores each camera view for "how much of this is
   coloured wire", and turns to the best one.
2. **Identify:** he picks the trigger wire (training rule, or a clue card) and **locks
   onto that exact spot in the picture**, so look-alike wires can't confuse him.
3. **Ask:** he says *"I have marked the red wire as the trigger wire… It needs to be
   removed. Approve to let me touch it."* and draws **TRIGGER WIRE · REMOVE** on the video.
4. **Act:** after approval, either
   - **Teach & Repeat (reliable):** he replays positions a person taught by jogging the
     arm: lower to the wire, close the pincers on it, hold, release, return; or
   - **Camera-guided reach (experimental):** he nudges each joint to learn how it moves
     the picture, then steps closer while keeping the wire centred on his fingertips.
5. **Stay safe:** the safety supervisor checks the arm 20 times a second and freezes it
   on any problem.

## Built with
Python 3.13 · OpenCV · PyTorch + Ultralytics YOLO11n (trained on a synthetic dataset) ·
FastAPI + WebSocket · plain HTML/CSS/JS dashboard · `xarm` USB library · pytest.

## Code map
| Folder | What's in it |
|---|---|
| `larry/hardware/` | Real xArm driver (auto-reconnect) and a simulated arm |
| `larry/control/` | Safety supervisor, mission planner, **FIND & TOUCH behaviour** (`autonomy.py`), taught poses, kinematics, calibration, filters |
| `larry/vision/` | Wire-end detector, image-patch tracker, YOLO / colour detectors, synthetic scene renderer |
| `larry/sim/` | Simulated work cell and simulated hand camera |
| `larry/server/` + `dashboard/` | Control station (web server + UI) |
| `ml/` | Dataset generation, training, evaluation |
| `tests/` | 45 automated tests |
| `docs/` | Architecture, decisions, model card, test protocol, hardware guide, work log |

## Results so far (honest)
- **Real arm:** search, trigger-wire identification, labelling and approval work.
  The taught grip is ready to demo once a wire is taught. The camera-guided reach has
  **not yet completed a touch on the real arm**.
- **Vision model:** 99.5% recall on *synthetic* test images, but it was never trained
  on real photos, so it doesn't recognise the real prop's jumper wires. The real prop
  uses a classical wire detector, which is noisy on a busy breadboard. See
  [docs/MODEL_CARD.md](docs/MODEL_CARD.md).
- **Safety bugs found and fixed during real-arm testing:** a wrong wrist direction
  flipped the hand, E-STOP reset resumed the old task, and a first jog jumped the elbow.
  See [docs/WORKLOG.md](docs/WORKLOG.md).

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
