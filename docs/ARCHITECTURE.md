# Larry 2.0 — Technical architecture

## 1. Purpose

Larry 2.0 is a **human-supervised** EOD *training* robot. It closes the three
gaps found in the Larry 2.0 research doc, where neither reviewed paper
delivered:

| Gap (from the doc) | Paper | What Larry 2.0 does | Where |
|---|---|---|---|
| Robot can't see / recognise what it handles | both | Trained detector finds wire tabs, switch, button, clue card; pixel→table mapping gives grasp positions | `larry/vision`, `larry/control/calibration.py` |
| Shaky input moves the arm | Paper 1 (gesture arm) | Moving-average + dead-band filter and 3-of-5-frame confirmation before a detection is selectable | `control/filters.py`, `vision/tracker.py` |
| No safety fallback | Paper 2 (drone arm) proposed it, never built it | Safety supervisor: SAFE HOLD freezes and **keeps the grip**; latched E-STOP | `control/safety.py` |
| No measured results | both | Trial recorder (time, operator inputs, outcome), synthetic model evaluation, payload-at-reach protocol | `metrics/trials.py`, `ml/evaluate.py`, `TEST_PROTOCOL.md` |
| Stability: heavy parts low | Paper 2 | Hardware guidance only (see roadmap); the payload-vs-reach rings on the map make the torque limit visible | `control/payload.py` |

## 2. Data flow

```
camera/sim render ──► detector (YOLO | HSV) ──► tracker (confirm + filter) ──► tracks (pixel + table cm)
                                                                              │
operator click ──► MissionController.select ──► plan (IK waypoints, reach-checked) ──► approval token
operator APPROVE ─────────────────────────────────────────────────────────────┘
                                   │
         control loop 20 Hz:  arm.step → status → FK tip → Supervisor.check → Mission.tick → arm.move
                                   │
                         WebSocket 10 Hz telemetry ──► dashboard
```

Two threads: **vision** (12 fps target; detection, tracking, frame encoding)
and **control** (20 Hz; arm, safety, mission, sim world). They share state
under one re-entrant lock. The web server reads snapshots from them.

## 3. Components

### Hardware abstraction (`larry/hardware`)
`ArmBackend` has two implementations with the same interface:
- `XArmDriver` uses the `xarm` USB library, the same `xarm.Controller('USB')` as the
  team's legacy scripts. It reads servo positions and battery voltage back from
  the bus servos (tagged `hardware`). Temperature isn't exposed by the library
  and is reported as *n/a*, not invented.
- `SimArm`: rate-limited servos, fault injection (stall), and a synthetic
  battery and temperature model (tagged `sim`).

`open_arm()` with `backend: auto` tries USB and falls back to the simulator,
then logs which one it picked.

### Kinematics (`control/kinematics.py`)
Base yaw + shoulder/elbow/wrist pitch. The IK searches tool pitch from
-90° (pointing down) upwards until the joint solution fits within servo
limits. The angle→servo mapping is taken from `follow_demo.py`
(`transformAngelAdaptArm`, 4.16 units/°). Link lengths default to
Hiwonder's published values for this arm family and **must be measured**.
FK∘IK round-trips are unit tested.

### Calibration (`control/calibration.py`, `tools/calibrate.py`)
A homography from image pixels to table-plane cm, fitted from ≥4 clicked
marker positions. The simulator uses a built-in default. The reprojection
error is shown on the dashboard.

### Perception (`larry/vision`)
- **Classes:** `tab_red`, `tab_blue`, `tab_yellow`, `tab_green`, `switch`, `button`, `clue_card`.
- **HSV baseline:** the team's original colour-threshold approach, made fair
  by stripping the wires off with morphological opening and raising the saturation floor.
  It can only find tabs.
- **YOLO11n:** fine-tuned on the synthetic dataset. See `MODEL_CARD.md`.
- **Tracker:** a detection is *confirmed* only after it appears in 3 of the last 5
  frames. Its centre is smoothed by a moving average plus dead band. Only
  confirmed tracks can be selected.
- **Clue-card rule:** the card's dominant colour → suggested wire. It's shown
  as a suggestion, never acted on automatically.

### Mission controller (`control/mission.py`)
```
IDLE ─select─► AWAITING_APPROVAL ─approve(token, <10 s)─► EXECUTING ─► COMPLETE
   ▲  (REJECTED if any waypoint unreachable)   │ deny            │ supervisor not NOMINAL
   └──────────────────────────────────────────┘                  ▼
                                               PAUSED ─resume─► EXECUTING
                                                  └─abort─► ABORTED (retreat home, grip kept)
```
Actions are limited to training-prop interactions: **pull a wire tab** (to a
safe bin), **flip the switch**, or **press the button**. The clue card can't be acted on.

### Safety supervisor (`control/safety.py`)
| Trigger | Response |
|---|---|
| Operator heartbeat missing > 1.5 s | SAFE HOLD |
| Target not visible for 15 frames while approaching | SAFE HOLD |
| Servo > 120 units from target 1.5 s after its move should have finished | SAFE HOLD |
| Battery below critical voltage | SAFE HOLD (warn below the warning voltage) |
| Operator E-STOP | ESTOP (latched) |

SAFE HOLD re-commands the measured positions, so the servos stay powered and
**the gripper keeps hold of the object**. Resume and E-STOP reset both require a
healthy operator link. Approvals expire after 10 s and are cleared by any
safety event.

### Simulated work cell (`sim/world.py`)
This renders the inert mock device from the overhead camera view and models grasping
(close within 1.8 cm of a tab, below 3 cm) and pulling (tab moved ≥ 4 cm).
The prop's training logic is: the right wire (per the clue card) gives "MADE SAFE";
any other wire sets off the "BUZZER". Trials in the simulator end automatically.

### Operator station (`dashboard/`)
A single page with no build step. The panels are supervision, trial recorder,
camera with overlays, perception table, model card, manipulator (with manual
jog), workspace map (payload-at-reach rings, camera footprint, safe bin, arm
projection, side elevation), power and diagnostics, event log, trial results,
and evaluation detail. Every simulated value carries a SIM tag, and a banner
lists what is simulated.

### FIND & TOUCH behaviour (`control/autonomy.py`)
Runs in the control thread, using the camera on Larry's hand:

| Phase | What happens |
|---|---|
| SEARCHING | Base sweeps ±150 units around the watch pose; each view is scored by how much of it is coloured wire; Larry turns to the best view |
| LOOKING | Picks the trigger wire (training priority order red → yellow → blue → green) and **locks onto that exact image patch** (`vision/patch_tracker.py`), so look-alike wires on a busy board can't confuse it |
| AWAITING_APPROVAL | Says the decision and draws **TRIGGER WIRE · REMOVE** on the camera view. Nothing moves until APPROVE (10 s expiry) |
| PROBING | Nudges each joint a little and measures how the wire moves in the picture. That learns the joint directions from the camera itself, so no arm maths is needed |
| SERVOING | Repeats: centre the wire on the fingertip point, then step closer. Closeness = how much bigger the locked patch looks. Reverses if a step makes the wire shrink |
| TOUCHED → RETREATING → DONE | Holds, announces the wire needs removing, backs off, returns to the watch pose |

Any safety event, E-STOP, lost wire or travel limit stops it in a hold.
**Status: the reach has not yet completed a touch on the real arm** (see WORKLOG).

### Teach & Repeat (`control/taught.py`)
Operator-taught servo poses per wire (`above_<colour>`, `grasp_<colour>`, `grip_closed`,
optional `bin`) are stored in `config/taught_poses.json`. The taught plan action is set by
`defuse.action`: **grip** (touch, close, hold, release, never pull), **touch**, or **pull**.
This is the reliable path for the real arm today.

### Real-arm safeguards added on 2026-11-26
- Automatic aiming (camera → IK) is disabled on hardware until `arm.ik_verified` is true
  and the camera calibration is measured.
- E-STOP cancels the task; resetting it never resumes the old plan.
- The driver starts from the measured servo positions (no jump on the first jog) and
  auto-reconnects if the controller stops answering (SAFE HOLD meanwhile).
- The gripper stopping on a wire is not treated as a stall.
- RESET LARRY: one button to stop, clear and return to the watch pose.

## 4. Feasibility on the current hardware

| Capability | Achievable now? | Notes |
|---|---|---|
| Arm control from Python | **Yes**, the legacy scripts already do it | Driver written; needs a hardware run (`hw_check`) |
| Position feedback | **Yes** | Bus servos report position |
| Camera + detection on the laptop | **Yes** | YOLO11n on CPU, roughly tens of ms per frame (see model card) |
| Click-to-act on the real arm | **Yes, after calibration** | Needs measured link lengths + camera calibration |
| Real-image accuracy | **Not yet** | Needs 200–500 labelled real photos (`capture_real`) |
| Onboard Jetson Nano | **Later** | The original Nano is stuck on JetPack 4 / Python 3.6. Run on the laptop first (as the research chat advised), then export ONNX/TensorRT |
| Wheels + ultrasonic approach | **Not now** | No hardware detected; would need a motor driver + HC-SR04 |
| Link-loss behaviour | **Yes** | Implemented as SAFE HOLD |
| Recoil-resistant joints for a disruptor | **Out of scope** | Excluded: no weapon or disruptor functions |

## 5. Requirements from the doc

| Requirement | Status |
|---|---|
| 1. Remote operation | Browser station over WebSocket (localhost now; LAN by changing `server.host`) |
| 2. 5–7 DOF | xArm: 5 DOF + gripper (hardware) |
| 3. Visual, sensor, camera, wheel | Camera + vision done; wheels and ultrasonic on the roadmap |
| 4. Responsive, low latency | Control loop 20 Hz, telemetry 10 Hz; link RTT, loop rate and inference time are shown live |
| 5. Modularity | Swappable backends (arm, camera, detector) behind interfaces; config-driven |
| 6. Durability | Hardware topic; not addressed in software |
| Constraint: minimal mechanical error | IK + calibration + position-error monitoring; measured with the test protocol |
| Constraint: human + remote control | Manual jog and assisted click-to-act, both remote |
| Constraint: terrain | Needs the wheeled base (roadmap) |
| Constraint: recoil | Out of scope (see above) |

## 6. Roadmap
1. Run `hw_check` and measure `links_cm`, `joint_invert` and the gripper values.
2. Calibrate the camera; run the payload and grasp-success protocol (TEST_PROTOCOL.md).
3. Capture and label 200–500 real photos, fine-tune from `models/larry_yolo.pt`,
   and report real-image metrics separately from the synthetic ones.
4. Run 20 manual and 20 assisted trials on hardware.
5. Mount the camera low and central (Paper 2 centre-of-gravity advice), then add
   the wheeled base + ultrasonic stop distance.
6. Export the model to ONNX for the Jetson Nano.
