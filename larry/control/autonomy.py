"""FIND -> LOOK -> PICK THE SUSPECT WIRE -> ASK APPROVAL -> TOUCH IT.

Larry's autonomous behaviour for the inert training device, using the
camera on his hand. It does NOT rely on the (unverified) arm kinematics:

  SEARCH    sweep the base (head) through a set of angles, score each camera
            view for "device-ness" (density of coloured wires), go to the best.
  LOOK      read the detections; choose the suspect wire (clue card + rule,
            otherwise the configured priority order). Ask the operator.
  PROBE     after approval: nudge each joint a little and WATCH how the wire
            moves in the image. That measures which way each joint really
            turns, from the camera, every time (uncalibrated visual servoing).
  SERVO     repeat small steps: centre the wire between the fingertips, then
            move a little closer; stop when the wire is big and centred at
            the fingertips (= touching).
  RETREAT   back off the way it came, then return to the watch pose.

Every move is small and slow, motion stops on any safety-supervisor event,
and nothing approaches the wire without the operator's approval.
"""
from __future__ import annotations

import time

import cv2
import numpy as np

from ..vision.detection import WIRE_HSV, find_marker, read_card_colour
from ..vision.patch_tracker import PatchTracker

IDLE, SEARCHING, LOOKING, AWAITING, PROBING, SERVOING, TOUCHED, RETREATING, DONE, FAILED, ABORTED = (
    "IDLE", "SEARCHING", "LOOKING", "AWAITING_APPROVAL", "PROBING", "SERVOING", "TOUCHED", "RETREATING",
    "DONE", "FAILED", "ABORTED")
ACTIVE = (SEARCHING, LOOKING, PROBING, SERVOING, TOUCHED, RETREATING)


def device_score(img: np.ndarray) -> float:
    """How much of the view is coloured wire (the 'device' is a nest of coloured wires)."""
    if img is None:
        return 0.0
    hsv = cv2.cvtColor(img[: int(img.shape[0] * 0.85)], cv2.COLOR_BGR2HSV)   # skip the fingers
    total = np.zeros(hsv.shape[:2], np.uint8)
    for ranges in WIRE_HSV.values():
        for lo, hi in ranges:
            total |= cv2.inRange(hsv, np.array(lo), np.array(hi))
    return float(cv2.countNonZero(total)) / total.size


class FindAndTouch:
    def __init__(self, rt, cfg: dict):
        self.rt = rt
        a = cfg.get("autonomy", {})
        self.sweep = int(a.get("search_sweep_units", 150))
        self.sweep_step = int(a.get("search_step_units", 50))
        self.min_score = float(a.get("min_device_score", 0.01))
        self.centre_tol = float(a.get("centre_tolerance_px", 28))
        self.max_step = int(a.get("max_step_units", 30))
        self.probe = int(a.get("probe_units", 20))
        self.approach_step = int(a.get("approach_step_units", 15))
        self.max_iters = int(a.get("max_servo_steps", 70))
        self.max_travel = int(a.get("max_approach_travel_units", 350))
        self.order = list(a.get("wire_priority", ["red", "yellow", "blue", "green"]))
        self.move_ms = int(a.get("step_move_ms", 450))
        self.touch_size = a.get("touch_size_px", {"sim": 70, "webcam": 110})
        self.finger_px = a.get("finger_px", {"sim": [320, 383], "webcam": [345, 360]})
        # Trigger-wire marker (e.g. green tape flag). On a busy real prop the wire detector
        # jumps between look-alike wires; a unique marker gives a steady target to home in on.
        self.marker = a.get("marker_colour", {}).get("webcam") if isinstance(a.get("marker_colour"), dict) \
            else a.get("marker_colour")
        self.touch_scale = float(a.get("touch_scale", 2.4))
        self.patch = PatchTracker()
        self.centre_joints = (6, 3)        # base swings view sideways, wrist tilts it up/down
        self.approach_joints = (4, 5)      # elbow / shoulder: candidates for "move closer"
        self.reset()

    # ------------------------------------------------------------ state
    def reset(self) -> None:
        self.phase = IDLE
        self.message = ""
        self.target: dict | None = None
        self.scores: list = []
        self.iters = 0
        self.J = None
        self.approach = None              # (joint, sign)
        self.travel = {4: 0, 5: 0, 6: 0, 3: 0}
        self._wait_until = 0.0
        self._seq_mark = None
        self._token = None
        self._probe_plan: list = []
        self._probe_data: dict = {}
        self._lost = 0
        self._last_err = None
        self._worse = 0
        self._hold_until = 0.0
        self._last_move = None
        self._prev_size = None
        self._flips = 0
        self._away = 0

    @property
    def active(self) -> bool:
        return self.phase in ACTIVE or self.phase == AWAITING

    def snapshot(self) -> dict:
        return {"phase": self.phase, "message": self.message, "target": self.target,
                "iterations": self.iters, "approach": self.approach,
                "search": [{"base": b, "score": round(s, 4)} for b, s in self.scores],
                "finger_px": self._finger()}

    def _src(self) -> str:
        return "sim" if self.rt.source == "sim" else "webcam"

    def _finger(self):
        return list(self.finger_px.get(self._src(), [320, 380]))

    def _say(self, text: str, level: str = "info") -> None:
        self.message = text
        self.rt.events.add(level, "LARRY", text)

    # ------------------------------------------------------------ motion helpers
    def _move(self, deltas: dict[int, int], ms: int | None = None) -> None:
        tgt = {j: self.rt.arm.targets[j] + int(d) for j, d in deltas.items() if d}
        if tgt:
            self.rt.arm.move(tgt, ms or self.move_ms)
        self._wait_until = time.time() + (ms or self.move_ms) / 1000 + 0.15
        self._seq_mark = None

    def _goto(self, servos: dict[int, int], ms: int) -> None:
        self.rt.arm.move(dict(servos), ms)
        self._wait_until = time.time() + ms / 1000 + 0.2
        self._seq_mark = None

    def _settled(self, status) -> bool:
        """Move finished AND at least two fresh camera frames since."""
        if time.time() < self._wait_until or status.moving:
            return False
        if self._seq_mark is None:
            self._seq_mark = self.rt.frame_seq
            return False
        return self.rt.frame_seq >= self._seq_mark + 2

    # ------------------------------------------------------------ operator API
    def start(self) -> dict:
        sup = self.rt.sup
        if self.active:
            return {"ok": False, "error": "already running"}
        if not sup.motion_allowed:
            return {"ok": False, "error": f"supervisor is {sup.state}"}
        self.reset()
        scan = dict(self.rt.scan_pose)
        scan.pop(1, None)
        base0 = int(scan.get(6, 500))
        lo, hi = self.rt.arm.servo_cfg[6]["min"], self.rt.arm.servo_cfg[6]["max"]
        self._search_bases = [b for b in range(base0 - self.sweep, base0 + self.sweep + 1, self.sweep_step)
                              if lo <= b <= hi]
        self._scan = scan
        self.phase = SEARCHING
        self._say("Searching for the device.")
        first = dict(scan)
        first[6] = self._search_bases[0]
        self._goto(first, self.rt.big_ms)
        return {"ok": True}

    def approve(self) -> bool:
        if self.phase != AWAITING or not self.rt.sup.consume_approval(self._token):
            return False
        self.rt.events.add("ok", "OPERATOR", f"touch APPROVED ({self.target['cls']})")
        self._start_probe([6, 3, 4, 5])
        self._say(f"Approved. Measuring how my joints move the view, then reaching for the {self.target['colour']} wire.")
        self._seq_mark, self._wait_until = None, time.time()
        return True

    def _probe_size(self, j: int) -> int:
        # shoulder/elbow swing the whole view a lot: nudge them half as far
        return max(8, self.probe // 2) if j in self.approach_joints else self.probe

    def _start_probe(self, joints) -> None:
        self.phase = PROBING
        self._probe_plan = list(joints)
        self._probe_data = {}
        self._undo = False

    def deny(self) -> None:
        if self.phase == AWAITING:
            self.phase = ABORTED
            self._say("Touch denied. Standing by.")

    def stop(self, why: str) -> None:
        if self.active:
            self.rt.arm.hold()
            self.phase = ABORTED
            self._say(f"Stopped: {why}.", "alert")

    # ------------------------------------------------------------ vision helpers
    def _find_target(self):
        """Current detection of the chosen wire, nearest to where it was last seen."""
        # Steering uses the RAW latest box, not the smoothed track centre: the smoothing
        # filter lags several frames, which would under-measure every nudge. A wire missed
        # for a frame or two (detector flicker) still counts as seen.
        if not self.target:
            return None
        if self.target.get("marker") and self._use_marker():
            mk = find_marker(self.rt.last_frame, self.marker)
            return None if mk is None else (np.array(mk[0], float), mk[1])
        if self.target.get("patch"):
            r = self.patch.update(self.rt.last_frame)
            if r is None:
                return None
            self.target["scale"] = round(r[1], 2)
            return np.array(r[0], float), self.target["base_size"] * r[1]
        lx, ly = self.target["px"]

        def raw(t):
            return ((t.box[0] + t.box[2]) / 2, (t.box[1] + t.box[3]) / 2)

        cands = [t for t in self.rt.tracks if t.cls == self.target["cls"] and t.missed <= 2]
        cands = [t for t in cands if (raw(t)[0] - lx) ** 2 + (raw(t)[1] - ly) ** 2 < 140 ** 2]
        if not cands:
            return None
        t = min(cands, key=lambda t: (t.missed, (raw(t)[0] - lx) ** 2 + (raw(t)[1] - ly) ** 2))
        size = max(t.box[2] - t.box[0], t.box[3] - t.box[1])
        return np.array(raw(t), float), float(size)

    def _use_marker(self) -> bool:
        return bool(self.marker) and self.rt.source != "sim"

    def _choose_target(self):
        if self._use_marker():
            mk = find_marker(self.rt.last_frame, self.marker)
            if mk is None:
                return None, None

            class _T:  # minimal stand-in for a track
                pass
            t = _T()
            t.cls, t.centre, t.box, t.conf = f"tab_{self.marker}", mk[0], mk[2], 1.0
            return t, f"it is tagged with the {self.marker} marker"
        tracks = [t for t in self.rt.tracks if t.confirmed and t.cls.startswith("tab_")]
        if not tracks:
            return None, None
        colours = {t.cls[4:] for t in tracks}
        dcfg = self.rt.defuse_cfg
        card = None
        if dcfg.get("use_clue_card_in_search", False):
            # off by default: on a busy prop (blue breadboard!) the corner zone reads as a 'card'
            card, _ = read_card_colour(self.rt.last_frame, dcfg["clue_zone"], float(dcfg.get("min_card_fraction", 0.18)))
        if card and dcfg.get("rules", {}).get(card, card) in colours:
            colour = dcfg.get("rules", {}).get(card, card)
            reason = f"the clue card is {card}, and the rule says the {colour} wire"
        else:
            colour = next((c for c in self.order if c in colours), sorted(colours)[0])
            reason = f"by the training rule the {colour} wire is the trigger wire"
        best = max((t for t in tracks if t.cls == f"tab_{colour}"), key=lambda t: t.conf)
        return best, reason

    # ------------------------------------------------------------ main loop (control thread)
    def tick(self, status) -> None:
        if not self.active:
            return
        if not self.rt.sup.motion_allowed:
            self.stop(f"safety supervisor {self.rt.sup.state}")
            return
        if self.phase == AWAITING or not self._settled(status):
            return
        getattr(self, f"_on_{self.phase.lower()}")()

    def _on_searching(self) -> None:
        base = self.rt.arm.targets[6]
        score = device_score(self.rt.last_frame)
        if self._use_marker() and find_marker(self.rt.last_frame, self.marker) is not None:
            score += 1.0                              # the tagged wire is in view: strongly prefer this angle
        self.scores.append((base, score))
        if len(self.scores) < len(self._search_bases):
            self._move({6: self._search_bases[len(self.scores)] - base})
            return
        best_base, best = max(self.scores, key=lambda bs: bs[1])
        if best < self.min_score:
            self.phase = FAILED
            self._say("I could not find the device. Put it in front of me and try again.", "warn")
            return
        pose = dict(self._scan)
        pose[6] = best_base
        self._goto(pose, self.rt.big_ms)
        self.phase = LOOKING
        self._looks = 0
        self._say("Device found. Looking at the wires.")

    def _on_looking(self) -> None:
        tr, reason = self._choose_target()
        if tr is None:
            self._looks += 1
            if self._looks > 8:
                self.phase = FAILED
                self._say(f"I can see the device but I cannot find the {self.marker} marker on the trigger wire."
                          if self._use_marker() else "I can see the device but I cannot pick out any wires.", "warn")
            self._seq_mark = None
            return
        colour = tr.cls[4:]
        self.target = {"cls": tr.cls, "colour": colour, "px": [float(v) for v in tr.centre], "reason": reason,
                       "marker": self._use_marker(),
                       "base_size": float(max(tr.box[2] - tr.box[0], tr.box[3] - tr.box[1]))}
        # Real camera, no marker: lock onto THIS spot of the picture (busy prop = many look-alike wires)
        if self.rt.source != "sim" and not self._use_marker() and self.patch.lock(self.rt.last_frame, tr.centre):
            self.target["patch"] = True
        self._token = self.rt.sup.issue_approval_request()
        self.phase = AWAITING
        self._say(f"I found the device. I have marked the {colour} wire as the trigger wire, because {reason}. "
                  f"It needs to be removed. Approve to let me touch it.", "ok")

    def _patient(self, seen) -> bool:
        """True = not seen yet but keep waiting (detector flicker): up to ~12 fresh frames."""
        if seen is not None:
            self._wait_more = 0
            return False
        self._wait_more = getattr(self, "_wait_more", 0) + 1
        if self._wait_more <= 6:
            self._seq_mark = None                    # wait for 2 more fresh frames
            return True
        self._wait_more = 0
        return False

    def _on_probing(self) -> None:
        seen = self._find_target()
        if self._patient(seen):
            return
        if seen is None:
            pend = self._probe_data.get("pending")
            if pend is not None:
                # the nudge pushed the wire out of view: undo it and try the other way
                j, p0, s0, sgn = self._probe_data.pop("pending")
                self._move({j: -sgn * self._probe_size(j)})
                if sgn > 0:
                    self._probe_plan.insert(0, (j, -1))
                elif j in self.approach_joints:
                    self._probe_data[j] = None       # can't use this joint to approach; try the other
                else:
                    self.phase = FAILED
                    self._say("Every nudge loses sight of the wire. Stopping.", "warn")
                return
            return self._lost_step()
        self._lost = 0
        p, size = seen
        self.target["px"] = p.tolist()
        if "pending" in self._probe_data:            # measure the effect of the last nudge
            j, p0, s0, sgn = self._probe_data.pop("pending")
            step = sgn * self._probe_size(j)
            self._probe_data[j] = ((p - p0) / step, (size - s0) / step)
            self._move({j: -step})                   # undo the nudge
            return
        if self._probe_plan:
            item = self._probe_plan.pop(0)
            j, sgn = item if isinstance(item, tuple) else (item, 1)
            self._probe_data["pending"] = (j, p, size, sgn)
            self._move({j: sgn * self._probe_size(j)})
            return
        # image Jacobian for centring: how base (S6) and wrist (S3) move the wire in the picture
        J = np.column_stack([self._probe_data[6][0], self._probe_data[3][0]])
        if abs(np.linalg.det(J)) < 1e-3:
            self.phase = FAILED
            self._say("My joints did not move the view enough to steer. Stopping.", "warn")
            return
        self.J = J
        if any(j in self._probe_data for j in self.approach_joints):
            gains = {j: self._probe_data[j][1] for j in self.approach_joints if self._probe_data.get(j)}
            if not gains:
                self.phase = FAILED
                self._say("Moving closer loses sight of the wire. Stopping.", "warn")
                return
            j = max(gains, key=lambda k: abs(gains[k]))
            if abs(gains[j]) >= 0.02:
                self.approach = (j, 1 if gains[j] > 0 else -1)
                self._sign_unsure = False
            else:
                # size barely changed: use the joint that moves the view least (that is the one
                # moving along the line of sight) and confirm the direction while approaching
                usable = [k for k in self.approach_joints if self._probe_data.get(k)]
                j = min(usable, key=lambda k: float(np.linalg.norm(self._probe_data[k][0])))
                self.approach = (j, 1)
                self._sign_unsure = True
            self._prev_size = None
            self._say(f"Reaching for the {self.target['colour']} wire.")
        self.phase = SERVOING

    def _lost_step(self) -> None:
        self._lost += 1
        self._seq_mark = None
        if self._lost >= 6:
            self.rt.arm.hold()
            self.phase = FAILED
            self._say("I lost sight of the wire. Holding position.", "alert")

    def _on_servoing(self) -> None:
        self.iters += 1
        if self.iters > self.max_iters:
            self.rt.arm.hold()
            self.phase = FAILED
            self._say("I could not reach the wire in time. Holding position.", "warn")
            return
        seen = self._find_target()
        if self._patient(seen):
            self.iters -= 1                          # waiting is not a step
            return
        if seen is None:
            was_approach = bool(self._last_move and self.approach and self.approach[0] in self._last_move)
            touch = float(self.touch_size.get(self._src(), 100))
            close = (self.patch.scale >= 0.75 * self.touch_scale) if self.target.get("patch") \
                else self.target.get("size", 0) >= 0.7 * touch
            if (was_approach and close
                    and self.target.get("err_px", 1e9) <= 2 * self.centre_tol):
                # In the last centimetre the fingers hide the wire: it was big and
                # centred at the fingertips one step ago, so this is contact.
                self.phase = TOUCHED
                self._hold_until = time.time() + 2.5
                self._say(f"Touching the {self.target['colour']} wire. This is the trigger wire. It needs to be removed.", "ok")
                return
            if was_approach:
                self._approach_losses = getattr(self, "_approach_losses", 0) + 1
                if self._approach_losses >= 3:
                    self.rt.arm.hold()
                    self.phase = FAILED
                    self._say("I keep losing the wire when I move closer. Holding position.", "warn")
                    return
            if self._last_move and self._lost == 0:
                # the last step lost the wire: step back once, then look again
                self._move({j: -d for j, d in self._last_move.items()})
                for j, d in self._last_move.items():
                    if self.approach and j == self.approach[0]:
                        self.travel[j] -= d
                self._last_move = None
                self._lost = 1
                return
            return self._lost_step()
        self._lost = 0
        p, size = seen
        self.target["px"] = p.tolist()
        self.target["size"] = round(size, 1)
        err = np.array(self._finger(), float) - p
        self.target["err_px"] = round(float(np.linalg.norm(err)), 1)
        if np.linalg.norm(err) > self.centre_tol:
            if self._last_err is not None and np.linalg.norm(err) > self._last_err * 1.05:
                self._worse += 1
            self._last_err = float(np.linalg.norm(err))
            if self._worse >= 3:                        # the view model drifted: re-measure
                self._worse, self._last_err = 0, None
                self._start_probe([6, 3])
                return
            dq = np.linalg.pinv(self.J) @ err * 0.6
            dq = np.clip(dq, -self.max_step, self.max_step)
            self._last_move = {6: int(round(dq[0])), 3: int(round(dq[1]))}
            self._move(self._last_move)
            return
        self._last_err = None
        was_approach = bool(self._last_move and self.approach and self.approach[0] in self._last_move)
        if was_approach and getattr(self, "_prev_size", None) is not None:
            if size < self._prev_size * 0.93:          # that step moved us AWAY: reverse direction
                self._away = getattr(self, "_away", 0) + 1
                if self._away >= 1 and getattr(self, "_flips", 0) < 2:
                    j, sgn = self.approach
                    self.approach = (j, -sgn)
                    self._flips = getattr(self, "_flips", 0) + 1
                    self._away = 0
                    self.rt.events.add("info", "LARRY", "That moved me away from the wire - reversing.")
            elif size > self._prev_size * 1.03:
                self._away = 0
        self._prev_size = size
        touched = (self.patch.scale >= self.touch_scale) if self.target.get("patch") \
            else size >= float(self.touch_size.get(self._src(), 100))
        if touched:
            self.phase = TOUCHED
            self._hold_until = time.time() + 2.5
            self._say(f"Touching the {self.target['colour']} wire. This is the trigger wire. It needs to be removed.", "ok")
            return
        j, sgn = self.approach
        if abs(self.travel[j]) >= self.max_travel:
            self.rt.arm.hold()
            self.phase = FAILED
            self._say("I reached my safe travel limit before touching the wire. Holding position.", "warn")
            return
        self.travel[j] += sgn * self.approach_step
        self._last_move = {j: sgn * self.approach_step}
        self._move(self._last_move)

    def _on_touched(self) -> None:
        if time.time() < self._hold_until:
            return
        back = {j: -v for j, v in self.travel.items() if v}
        self.phase = RETREATING
        self._say("Backing away from the device.")
        self._move(back, self.rt.big_ms)

    def _on_retreating(self) -> None:
        self._goto(self._scan, self.rt.big_ms)
        self.phase = DONE
        self._say(f"Done. I touched the {self.target['colour']} wire and returned to my watch position.", "ok")
