# Larry 2.0 — Hardware, camera, training and GitHub guide

This guide takes Larry from **simulation** to the **real arm and a real camera**,
then shows how to publish the project on GitHub. Work through it in order. Each
part ends with a check, so you know it worked before moving on.

| Part | What you get | Time |
|---|---|---|
| 1. How the pieces fit | The big picture | 5 min |
| 2. Connect the arm | Larry moving the real xArm | 30–60 min |
| 3. Set up the camera | An overhead camera mapped to the table | 30 min |
| 4. Build the training prop | A real object for the camera to learn | an afternoon |
| 5. Teach the camera your prop | A model trained on your own photos | 2–3 sessions |
| 6. Run a real trial | Manual vs assisted numbers | ongoing |
| 7. Publish on GitHub | A shareable repository | 30 min |

---

## 1. How the pieces fit

```
 laptop ──USB──► xArm controller board ──► 6 bus servos
   │
   ├──USB──► webcam (overhead, looking down at the table)
   │
   └── Larry 2.0 (python -m larry) ──► dashboard in your browser
```

**Larry and Jetson Infinity Labspace are two separate programs that both talk to
the same arm over the same USB cable.** Larry doesn't go *through* Labspace; it
uses the `xarm` Python library directly, exactly like your team's
`speech_demo.py` and `colour_bead_text.py`.

> **Only one program can hold the arm's USB connection at a time.**
> Use Labspace *or* Larry, not both. Close Labspace before starting Larry.

Labspace is still useful as a hardware tester and pose finder (see 2.3).

The **Jetson Nano** isn't needed for any of this. Larry runs on the laptop, as
the original research plan recommended ("run the model on the lab PC first").
See the note at the end of part 5.

---

## 2. Connect the arm

### 2.1 Plug in and power on
1. Connect the arm's USB cable to the laptop.
2. **Switch the arm's power on** and make sure the battery is charged (or the
   power supply is plugged in). USB alone does not power the servos.
3. Windows should recognise it within a few seconds. It shows up as a USB HID device
   with ID **0483:5750**. (Windows has seen this exact board on this PC before,
   so no driver install should be needed. It may oddly be listed as a "bar code
   badge reader", which is normal for this board.)

### 2.2 Make sure the arm works in Labspace (optional but recommended)
1. Open **Jetson Infinity Labspace** and press **Connect Arm**. The red dot should turn green.
2. Press **Read Positions**. The six boxes should show real numbers.
3. Move one servo a little with **Set** to confirm it responds.
4. **Close Labspace completely** (not just minimised) before moving on.

If Labspace can't connect either, the problem is the cable, the power or the battery,
not Larry.

### 2.3 Find good poses in Labspace (optional)
Labspace is quicker for finding positions by hand. Move the arm to a pose you
like (for example "safe bin" or "camera clear of the table"), press **Read
Positions**, and write down the six numbers. These use the same 0–1000 scale as Larry.

### 2.4 First contact from Larry (read-only, nothing moves)
```powershell
cd C:\Users\sanja\PycharmProjects\Larry2
.\.venv\Scripts\python.exe -m larry.tools.hw_check
```
✅ **Check:** "connected: True", a battery voltage, and a position for all 6 servos.
❌ "open failed" means Labspace is still open, the arm is off, or there's a cable issue. Fix that and retry.

### 2.5 Find which way each joint moves
Larry's maths assumes a direction for every joint. Check each one:
```powershell
.\.venv\Scripts\python.exe -m larry.tools.hw_check --wiggle 6
```
It asks you to press Enter, moves that servo by +30, then back. Do this for
servos **6 (base), 5 (shoulder), 4 (elbow) and 3 (wrist)**, and note the results:

| Servo | Expected for "+" | What it did | Set `joint_invert` to true if opposite |
|---|---|---|---|
| 6 base | rotate towards the **left** (seen from behind the arm) | | |
| 5 shoulder | lean **back / up** | | |
| 4 elbow | bend **upwards** | | |
| 3 wrist | tilt **upwards** | | |

Edit `config/larry.yaml` → `arm: joint_invert:` for any joint that went the other way.

### 2.6 Measure the arm
In `config/larry.yaml` → `arm: links_cm:` (measure joint centre to joint centre, in cm):
- `base`: table to shoulder axis
- `upper`: shoulder axis to elbow axis
- `fore`: elbow axis to wrist axis
- `tool`: wrist axis to the **tip of the closed gripper fingers**

Then the gripper (`gripper_closed`): in Labspace or with `--wiggle 1`, find the
servo-1 value where the fingers grip a tab firmly without the servo straining.

### 2.7 First run with the real arm (simulated camera)
```powershell
.\.venv\Scripts\python.exe -m larry --arm xarm
```
The dashboard's ARM badge now says **xARM USB** instead of SIM ARM.
**Keep a hand near the power switch for the first runs.** Try MANUAL mode first:
jog each joint and press HOME. Then try one ASSISTED pick on the *simulated*
camera image. The real arm will reach into empty air, which is exactly what
you want for a first test.

✅ **Check:** the tool position (TIP) on the dashboard roughly matches where the real
gripper is. If it's way off, recheck 2.5 and 2.6.

---

## 3. Set up the camera

### 3.0 Overhead or on the arm?
Larry supports both. Pick one and set `vision: mount:` in `config/larry.yaml`.

| | Overhead (`mount: overhead`) | On the arm (`mount: arm`) |
|---|---|---|
| Setup | stand or clamp above the table | small camera on the wrist or gripper |
| Calibration | once | once, **in the scan pose** |
| Sees the target while grabbing | yes | no (gripper/target out of view, or too close) |
| Moves with the robot (mobile base later) | no | **yes** |
| Easiest to get working | ✅ | needs a repeatable scan pose |

**If you're attaching the camera to the robot, follow 3A next, then 3.3–3.5.**

### 3A. Camera on the arm
How it works: an arm camera's view changes whenever the arm moves, so the
pixel → table mapping is only correct from **one fixed "scan pose"**. Larry:
1. moves to the scan pose (dashboard: **GO TO SCAN POSE**),
2. lets you select a target **only while it's in that pose**, and fixes the target's
   table position at that moment,
3. carries out the approved plan without needing to see the target (the "target lost"
   rule is switched off for arm cameras, because the target naturally leaves the
   view as the gripper closes in),
4. returns to the scan pose instead of home, ready to look again.

Steps:
1. **Camera:** a small, light USB camera (a mini USB "board camera" or the
   kit's own camera module). **Weight matters.** Every gram at the wrist uses up
   the shoulder's torque budget (see the payload rings on the dashboard map). Keep it
   under ~50 g.
2. **Mount** it on the wrist or gripper base, pointing **forward and down**, so the
   gripper fingers are at the bottom edge of the image or just out of view. Zip-tie
   or 3-D print a bracket, so it can't shift or rotate.
3. **Cable:** leave enough slack for the full base rotation and wrist movement. A
   tight cable can stall a servo (Larry will catch that as "servo not reaching target").
4. **Find the scan pose** in Labspace: move the arm up and back until the camera
   sees the whole work area, a bit tilted down is fine. Press **Read Positions**
   and copy the six numbers into `config/larry.yaml` → `arm: scan_pose:`. Close
   Labspace.
5. **Calibrate in the scan pose:** start Larry (`--mount arm`), press **GO TO SCAN
   POSE**, stop Larry, then run `python -m larry.tools.calibrate`. The servos hold
   position while powered. Never touch the arm between these steps.
6. **Take training photos from the scan pose** (part 5), because that's the view the
   model will see. Some photos from slightly different heights help too.
7. Run it:
   ```powershell
   .\.venv\Scripts\python.exe -m larry --source webcam --cam 1 --mount arm --arm xarm
   ```

✅ **Check:** the dashboard shows "AT SCAN POSE · camera mapping valid" and the camera
tag says ARM-MOUNTED. Clicking a target while not in the scan pose is refused.

### 3.1 Which camera (overhead option)
**Use a USB webcam mounted above the table, looking straight down.** The laptop's
built-in camera faces you, not the table, so it can't do this job. Any 720p/1080p
USB webcam works (e.g. Logitech C270 or C920).

> Note: when this guide was written, Windows had stopped listing the laptop's
> built-in camera (on Lenovo laptops that usually means the camera kill-switch key
> or slider is on). That doesn't matter for a USB webcam, but if no camera works at
> all, check that switch first.

### 3.2 Mounting
- Height: about **40–50 cm** above the table, pointing straight down.
- It must see the whole area in front of the arm where the prop will sit (about
  30 cm × 25 cm).
- Use a gooseneck clamp, a phone tripod with an overhead arm, or tape it to a shelf.
- **It must not move after calibration.** If it gets bumped, recalibrate.

### 3.3 Lighting (this matters most for colour)
- Use one steady desk lamp, not window light (which changes through the day).
- Avoid strong shadows from the arm.
- If your webcam software (e.g. Logitech) lets you, **turn off auto white balance**.
  The synthetic tests showed that colour tints are the model's main weakness: it
  called blue and yellow tabs "green".
- A white or grey card taped in a corner of the view helps you spot colour shifts.

### 3.4 Pick the right camera number
A USB webcam is usually camera **1** (the laptop camera is 0). Either edit
`config/larry.yaml` → `vision: webcam_index: 1`, or pass `--cam 1`.

### 3.5 Calibrate camera → table
Larry needs to know where each camera pixel is on the table, in cm from the arm's base.
1. Tape a **printed cm grid** or a sheet of paper on the table. Mark the point
   right under the base centre as (0, 0): **x to the right, y forward**, seen from behind the arm.
2. Run:
   ```powershell
   .\.venv\Scripts\python.exe -m larry.tools.calibrate
   ```
3. Put a small marker (a coin or bead) at a known spot, e.g. x = -10, y = 15.
   Click it in the window, then type `-10,15` in the terminal.
4. Repeat for **6–8 spots spread across the whole area**, then press **S**.

✅ **Check:** the tool prints the mean reprojection error. **Under 0.5 cm is good;
over 1 cm, redo it.** The dashboard's CALIBRATION field now says "measured".

---

## 4. Build the training prop

You don't need real "bomb" wires. The model needs **coloured things a gripper can
hold, on a plain box**. Everything here is inert.

### 4.1 Recommended parts

| Part | Use | Why | Avoid |
|---|---|---|---|
| Box | shoebox or plastic project box, **matte grey, black or white** | plain background | **green, yellow, olive or tan boxes**: testing showed these colours get mistaken for the green and yellow tabs |
| Wires | 22 AWG solid hookup wire, or Dupont jumper wires, in **red, blue, yellow, green** | cheap, bendable, stay in place | thin wires the camera can't see |
| Tabs (grab points) | **LEGO Duplo or 2×2 LEGO bricks** in matching colours, or **20–25 mm wooden beads** painted to match, glued to the wire ends | big, solid colour, easy to grip | anything smaller than ~2 cm (too small at 40–50 cm height) |
| Switch | large toggle or rocker switch glued to the box (no wiring needed) | | |
| Button | 30 mm arcade push button | | |
| Clue card | index card cut to ~5 × 3.5 cm, coloured in one of the 4 wire colours, white border, with a "!" | the "which wire" clue | |

**Size check:** at 45 cm height a 640-pixel-wide view covers about 48 cm, so a
2.5 cm tab is roughly 30–35 pixels across. That's about the size the model was trained on.

**Gripper check:** make sure a tab fits in the open gripper and is held when it
closes, *before* you take hundreds of photos.

### 4.2 Using different objects
If you'd rather use other things (cups, blocks), you can, but then **label them
with the same class names** so the rest of Larry still works:
`tab_red`, `tab_blue`, `tab_yellow`, `tab_green`, `switch`, `button`, `clue_card`.
Larry uses the `tab_` prefix to know something can be pulled, and `clue_card`
to read the suggestion.

### 4.3 Optional: a real "buzzer" outcome
Later, an Arduino can make the prop react: each wire connects an input pin to
ground, the Arduino notices which wire was pulled, and it lights a green LED for
the right one or sounds a buzzer for a wrong one. Not needed for the camera work;
ask if you want the sketch.

---

## 5. Teach the camera your prop

**Why retrain?** The current model learned from computer-drawn pictures. Real
photos look different (shine, shadows, real colours, blur), so it will probably
work *somewhat* on your prop, but you can't trust or quote its accuracy until it has
been trained **and tested** on real photos. You're not starting from zero: you
fine-tune the existing model, so a few hundred photos go a long way.

### 5.1 First, see what the current model does
```powershell
.\.venv\Scripts\python.exe -m larry --source webcam --cam 1
```
Put the prop under the camera and watch the boxes. This tells you which classes
need the most work. It is **not** a measurement.

### 5.2 Take photos (aim for 200–500)
```powershell
.\.venv\Scripts\python.exe -m larry.tools.capture_real --out data/real/raw
```
Press **SPACE** to save a photo and **Q** to quit. Change something between shots:
- move the wires and tabs around; rotate and slide the box
- dim light, bright light, lamp from different sides
- different clue card colours; switch on and off
- add **decoys**: coloured objects off the box (a red pen, a green block). These
  teach the model what *not* to call a tab.
- some photos with the gripper partly in view

Keep people's faces out of the photos, especially if you'll publish the dataset.

### 5.3 Label the photos
Use **Roboflow** (free, in the browser) or Label Studio.
1. Create a project of type **Object Detection** and upload `data/real/raw`.
2. Draw a box around every tab, the switch, the button and the clue card. Use the
   class names exactly as in 4.2.
3. Split **70% train / 20% valid / 10% test**. **Never train on the test photos.**
4. Export as **YOLOv8** format and unzip into `data/real/`.
5. Open `data/real/data.yaml` and make the paths look like this:
   ```yaml
   path: C:/Users/sanja/PycharmProjects/Larry2/data/real
   train: train/images
   val: valid/images
   test: test/images
   ```
   (keep the `names:` list from the export)

### 5.4 Fine-tune (~1–1.5 h on this laptop)
```powershell
.\.venv\Scripts\python.exe ml\train.py --data data/real/data.yaml --model models/larry_yolo.pt --epochs 40 --name larry_real --out models/larry_yolo_real.pt
```
`--out` saves it as a **new** file, so the synthetic model is kept.

### 5.5 Measure it honestly
```powershell
.\.venv\Scripts\python.exe ml\evaluate_real.py --data data/real/data.yaml --weights models/larry_yolo_real.pt
```
This writes `reports/eval_real.json` (scored on the **test** photos only) plus a
confusion matrix in `reports/val_real/`. **These are your real numbers**; report
them separately from the synthetic ones in `docs/MODEL_CARD.md`.

### 5.6 Use the new model
```powershell
.\.venv\Scripts\python.exe -m larry --source webcam --cam 1 --arm xarm --weights models/larry_yolo_real.pt
```
or set `vision: weights:` in `config/larry.yaml` and use `start_larry_hardware.bat`.

### About the Jetson Nano
Larry is written for Python 3.10+ (it was tested on 3.13). The original Jetson Nano
(JetPack 4) only has Python 3.6, so Larry won't run there as-is. Realistic
options, from easiest:
1. Keep running Larry on the laptop (recommended for the project).
2. Export the model to ONNX (`ml/export_onnx.py`) and run only the detector on the
   Nano with NVIDIA's `jetson-inference`, sending detections to the laptop.
3. On a **Jetson Orin Nano** (JetPack 6, Python 3.10), Larry should run directly.
   This is untested.

---

## 6a. Presentation demo (Arduino-car prop)

Before you start:
- Charge the arm battery or use the adapter; plug the arm's USB **straight into the laptop**.
- Close Labspace. In PyCharm run **3 Larry - REAL ARM + arm camera, rehearsal +8cm**
  (or `start_larry_hardware.bat`), then open http://127.0.0.1:8765.
- Check the badges: **xARM USB** and **WEBCAM · ARM-MOUNTED**, and that the video shows.
- Put the car in front of the arm and don't move it once wires are taught.

**Reliable version (taught grip):**
1. Teach the trigger wire once (Teach & Repeat panel, see the README).
2. **DEFUSE (TAUGHT)**, or press **GRIP <COLOUR> WIRE**.
3. Larry states his decision → **APPROVE PLAN** → he lowers, grips the wire, holds, and
   says it needs to be removed → releases and returns.

**Autonomous version (experimental):**
1. **FIND & TOUCH WIRE**: he looks around, finds the car, labels the trigger wire.
2. **APPROVE PLAN** within 10 s, then **touch nothing else** while he reaches.
3. If anything looks wrong: **Space (E-STOP)**, then **RESET LARRY**.

## 6. Run a real trial

1. Double-click **`start_larry_hardware.bat`** (close Labspace first).
2. In the dashboard: wait for the confirmed (solid) boxes, choose MANUAL or ASSISTED,
   and press **START TRIAL**.
3. Assisted: click the tab → check the plan → **APPROVE**. Manual: jog the joints yourself.
4. On hardware, end each trial with **END: MADE SAFE / BUZZER / ABORT**.
   The trial is saved to `data/trials/trials.csv`, tagged **HW**.
5. Do ~20 trials per mode, shuffling the prop between trials. Record the payload
   and safety checks in `docs/TEST_PROTOCOL.md`.

**Safety habits:** keep the E-STOP (Space) within reach, keep hands out of the
arm's reach while it's executing, and keep the dashboard tab visible (a hidden tab
can delay the heartbeat and trigger SAFE HOLD; that's safe, just surprising).

---

## 7. Publish on GitHub

GitHub Desktop is already installed and the project is already a Git repository.

### 7.1 Before you publish — check these
1. **Code that isn't yours:** `legacy/classroom/` holds scripts from your
   class. **Ask
   before publishing them**, or delete that folder first. `legacy/jetson-jcc/`
   is the same situation.
2. **Your email:** the commits so far use your Gmail address, which becomes
   visible in a public repository. To hide it: GitHub → Settings → Emails → "Keep my
   email address private", and use the `@users.noreply.github.com` address in
   GitHub Desktop → File → Options → Git. Earlier commits keep the old address;
   ask if you want help rewriting them.
3. **Photos:** no faces or personal items in `data/real/` (or keep that folder out
   of the repository).
4. **License:** decide how others may use your code (MIT is the common simple choice).
   Add a `LICENSE` file.
5. Large files: `data/synthetic/` and `runs/` are already excluded by `.gitignore`.
   The model file (`models/larry_yolo.pt`, ~5 MB) is fine to include.

### 7.2 Publish
1. Open **GitHub Desktop** → **File → Add local repository** → choose
   `C:\Users\sanja\PycharmProjects\Larry2`.
2. Click **Publish repository**. Name it `larry-2.0`, and **leave "Keep this code
   private" ticked** for now.
3. Check it on github.com. When you and your team are happy, change it to public
   under Settings → General → Danger Zone → Change visibility.

From then on: make changes → in GitHub Desktop write a short summary → **Commit
to main** → **Push origin**.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `hw_check`: open failed | Labspace still open, arm off, bad cable | close Labspace, power on, try another USB port |
| ARM badge says SIM ARM | same as above (Larry falls back to the simulator) | check the event log for "xArm not available" |
| CAMERA badge says SIM CAMERA with `--source webcam` | camera not found or wrong index | try `--cam 0` / `--cam 1`; check the camera kill switch; close other apps using the camera |
| Arm goes to the wrong place | calibration or link lengths off, or a joint inverted | redo 2.5, 2.6 and 3.5 |
| Boxes flicker or tabs never become "confirmed" | lighting, or the model hasn't seen real photos | improve the light; do part 5 |
| Wrong colour detected | white balance / lighting | lock white balance; add dim and colour-tinted photos to training |
| SAFE HOLD "operator link lost" | dashboard tab hidden or closed | keep the tab visible, press RESUME |
| Dashboard won't open | server not running | run `start_larry.bat`, wait ~12 s |
