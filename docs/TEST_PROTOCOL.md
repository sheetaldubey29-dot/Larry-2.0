# Test protocol: collecting Larry's real numbers

Neither published paper reported measured results. These are the tests from
the Larry 2.0 doc, written so they can be repeated. Record **hardware**
results here. Simulator numbers go in a separate section and are always
labelled SIM.

## 0. Setup checks (before any test)
- [ ] `python -m larry.tools.hw_check`: all 6 servos report positions; battery V = ____
- [ ] `--wiggle` each of servos 3–6; set `joint_invert` where + moves the "wrong" way
- [ ] Measure link lengths (cm, joint centre to joint centre) and update `config/larry.yaml`:
      base ____ upper ____ fore ____ tool (wrist→fingertip) ____
- [ ] Gripper: closed value that holds a bead firmly without straining = ____
- [ ] Camera fixed; `python -m larry.tools.calibrate` with ≥6 points; reprojection error ____ cm

## 1. Payload at reach (short / medium / full)
Theory (doc): 25 kg·cm ÷ reach. 11 cm → 2.27 kg (5 lb) *before* the arm's own weight.

Procedure: hold the arm horizontal at the reach shown, hang a bag and add mass in
50 g steps until the shoulder can't hold position (position error > 30 units
or visible droop). Do it 3 times per reach.

| Reach (cm) | Theory (kg) | Trial 1 | Trial 2 | Trial 3 | Mean |
|---|---|---|---|---|---|
| 11 (short) | 2.27 − self | | | | |
| 20 (medium) | 1.25 − self | | | | |
| full ____ | | | | | |

## 2. Grasp success rate (~20 attempts per mode)
Prop: the cardboard training box, wires with beads/tabs, clue card.
For each trial press **START TRIAL** in the dashboard (it records time and inputs).
Shuffle the wire positions between trials.

| Mode | n | Made safe | Buzzer (wrong wire) | Missed grasp | Success % |
|---|---|---|---|---|---|
| Manual jog | 20 | | | | |
| Assisted click-to-act | 20 | | | | |

## 3. Recognition accuracy on REAL images
Capture 200–500 photos (`capture_real`), label them, and keep a test split of ≥ 50
photos that is never used for training. Report precision/recall per class at
conf 0.35, and add dim-light and clutter subsets.

| Class | Precision | Recall | Notes |
|---|---|---|---|
| tab_red … clue_card | | | |

## 4. Time from spotting to grabbing
From the trial CSV: `duration_s` for successful trials, and the median per mode.
Also note the number of operator inputs per trial (the `operator_inputs` column).

## 5. Safety behaviour checks
- [ ] Close the dashboard tab mid-task → SAFE HOLD within 1.5 s, grip kept
- [ ] Cover the target while approaching → SAFE HOLD
- [ ] Hold a joint by hand (gently) during a move → "servo not reaching target"
- [ ] E-STOP button and Space key → arm freezes; RESUME doesn't clear it; RESET E-STOP does

---
## Simulator results (SIM, not hardware)
Fill in from `data/trials/trials.csv` rows with `platform = sim`.
