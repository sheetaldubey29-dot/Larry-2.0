"""Larry runtime: ties together arm, vision, safety, mission and trial logging.

Two threads:
  control  (cfg control.loop_hz) - arm stepping, safety checks, mission state machine
  vision   (cfg vision.fps)      - camera/sim frame, detection, tracking
"""
from __future__ import annotations

import logging
import math
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from .config import ROOT, resolve
from .control.calibration import Calibration
from .control.kinematics import ArmKinematics
from .control.mission import ABORTED, AWAITING_APPROVAL, COMPLETE, EXECUTING, IDLE, PAUSED, MissionController
from .control.payload import payload_table
from .control.safety import ESTOP, Supervisor
from .control.autonomy import FindAndTouch
from .control.taught import TaughtPoses
from .events import EventLog
from .hardware import open_arm
from .hardware.sim_arm import SimArm
from .metrics.trials import TrialLogger
from .sim.world import SimWorld
from .vision.camera import open_camera
from .vision.detection import HSVBaseline, WireEndDetector, dominant_colour, make_detector, read_card_colour
from .vision.tracker import Tracker

log = logging.getLogger(__name__)


class LarryRuntime:
    def __init__(self, cfg: dict, start: bool = True, trials_path: Path | None = None):
        self.cfg = cfg
        self.events = EventLog()
        self.t_start = time.time()
        self.lock = threading.RLock()

        self.arm = open_arm(cfg)
        self.platform = "hardware" if self.arm.kind == "xarm" else "sim"
        self.events.add("info", "ARM", f"arm backend: {self.arm.kind}"
                        + ("" if self.arm.kind == "xarm" else " (xArm not detected on USB - SIMULATED arm)"))
        self.kin = ArmKinematics(cfg)
        self.calib = Calibration.load(resolve(cfg["workspace"]["calibration_file"]))
        self.sup = Supervisor(cfg, self.events)
        self.mission = MissionController(cfg, self.kin, self.sup, self.events)
        self.trials = TrialLogger(trials_path or ROOT / "data" / "trials" / "trials.csv")
        self.taught = TaughtPoses((trials_path.parent / "taught_poses.json") if trials_path
                                  else ROOT / "config" / "taught_poses.json")
        # Larry's own decision: read the clue card, apply the defusal rule, pick a wire
        self.defuse_cfg = cfg.get("defuse", {"clue_zone": [0.02, 0.02, 0.26, 0.30], "min_card_fraction": 0.18,
                                             "rules": {}, "settle_s": 0.8})
        self.decision: dict = {"stage": "idle"}
        # On the real arm, automatic aiming needs verified kinematics AND a measured camera
        # calibration; otherwise only taught poses are used (see config arm.ik_verified).
        self.ik_allowed = bool(cfg["arm"].get("ik_verified", False)) and self.calib.source == "measured"
        self.big_ms = int(cfg["arm"].get("big_move_ms", 1800)) if self.platform == "hardware" else 1500
        if self.platform == "hardware" and not self.ik_allowed:
            self.events.add("warn", "ARM", "real arm: automatic aiming OFF (not calibrated) - only TAUGHT poses will be used")
        self.auto = FindAndTouch(self, cfg)
        self._decide_after: float | None = None
        self.last_frame = None
        self.mode = "assisted"

        v = cfg["vision"]
        self.source = v.get("source", "sim")
        # Camera on the arm: the pixel->table mapping is only valid from the scan
        # pose, so tasks start and end there and selection is refused elsewhere.
        self.mount = v.get("mount", "overhead")
        self.scan_pose = dict(cfg["arm"].get("scan_pose", cfg["arm"]["home"]))
        if self.platform == "sim" and "scan_pose_sim" in cfg["arm"]:
            self.scan_pose = dict(cfg["arm"]["scan_pose_sim"])   # the real arm's pose means nothing to the sim geometry
        self.scan_tol = int(cfg["arm"].get("scan_pose_tolerance", 20))
        if self.mount == "arm":
            self.mission.home = dict(self.scan_pose)
            self.events.add("info", "VISION", "camera mount: ARM - targets are selected from the scan pose")
        self.world: SimWorld | None = None
        self.cap = None
        if self.source == "webcam":
            self.cap, backend = open_camera(int(v.get("webcam_index", 0)))
            if self.cap is None:
                self.events.add("warn", "VISION", "webcam not available - falling back to simulated camera")
                self.source = "sim"
            else:
                self.events.add("ok", "VISION", f"webcam {v.get('webcam_index', 0)} opened ({backend})")
        if self.source == "sim":
            self.world = SimWorld(self.calib, cfg["workspace"]["pull_distance_cm"])
        # an arm camera sees tabs much larger when close, so allow bigger blobs there
        self.detectors = {"hsv": HSVBaseline(max_area=12000 if self.mount == "arm" else 2200),
                          "wires": WireEndDetector()}
        try:
            det = make_detector(cfg, ROOT)
            self.detectors[det.name] = det
            self.detector_name = det.name
        except Exception as exc:  # weights missing / ultralytics import error
            self.events.add("warn", "VISION", f"YOLO unavailable ({exc}); using HSV baseline")
            self.detector_name = "hsv"
        self.events.add("info", "VISION", f"camera: {self.source}  detector: {self.detector_name}")
        self.tracker = Tracker(v.get("target_filter_window", cfg["control"]["target_filter_window"]),
                               cfg["control"]["target_deadband_px"], v.get("confirm_frames", 3))
        self.tracks = []
        self.frame_jpeg: bytes | None = None
        self.frame_seq = 0
        self.clue_colour: str | None = None
        self.det_ms = 0.0
        self.vision_hz = 0.0
        self.control_hz = 0.0
        self.control_ms = 0.0
        self.tip_cm = None
        self.joint_angles = None
        self.gripper_closed = False
        self._status = self.arm.status()
        self._running = False
        self._threads: list[threading.Thread] = []
        if start:
            self.start()

    # ------------------------------------------------------------ threads
    def start(self) -> None:
        self._running = True
        for fn, name in ((self._control_loop, "control"), (self._vision_loop, "vision")):
            t = threading.Thread(target=fn, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._running = False
        for t in self._threads:
            t.join(timeout=2)
        if self.cap is not None:
            self.cap.release()
        self.arm.close()

    def _control_loop(self) -> None:
        period = 1.0 / float(self.cfg["control"]["loop_hz"])
        last = time.perf_counter()
        while self._running:
            t0 = time.perf_counter()
            dt = t0 - last
            last = t0
            try:
                self.control_step(dt)
            except Exception:
                log.exception("control step failed")
                self.sup.safe_hold("control loop exception")
            self.control_ms = (time.perf_counter() - t0) * 1000
            self.control_hz = 0.9 * self.control_hz + 0.1 * (1.0 / max(dt, 1e-3))
            time.sleep(max(0.0, period - (time.perf_counter() - t0)))

    def _vision_loop(self) -> None:
        period = 1.0 / float(self.cfg["vision"]["fps"])
        last = time.perf_counter()
        while self._running:
            t0 = time.perf_counter()
            try:
                self.vision_step()
            except Exception:
                log.exception("vision step failed")
            dt = time.perf_counter() - last
            last = time.perf_counter()
            self.vision_hz = 0.9 * self.vision_hz + 0.1 * (1.0 / max(dt, 1e-3))
            time.sleep(max(0.0, period - (time.perf_counter() - t0)))

    # ------------------------------------------------------------ steps
    def control_step(self, dt: float) -> None:
        with self.lock:
            self.arm.step(dt)
            st = self.arm.status()
            self._status = st
            # tell the operator (once) when the real arm stops answering / comes back
            lost = self.platform == "hardware" and not st.connected
            if lost != getattr(self, "_arm_lost", False):
                self._arm_lost = lost
                if lost:
                    self.sup.safe_hold("arm controller not answering")
                    self.events.add("alert", "ARM", "arm controller stopped answering - reconnecting. "
                                                    "Check the battery / power if this repeats.")
                else:
                    self.events.add("ok", "ARM", "arm controller reconnected")
            pos = {s.servo_id: s.position for s in st.servos}
            ja = self.kin.from_servos(pos)
            self.joint_angles = ja
            self.tip_cm = self.kin.forward(ja) if ja else None
            g = pos.get(1)
            # home pose has the gripper at 500 (half open) - count only >80% of 'closed' as closed
            thr = self.cfg["arm"]["gripper_open"] + 0.8 * (self.cfg["arm"]["gripper_closed"] - self.cfg["arm"]["gripper_open"])
            self.gripper_closed = g is not None and g > thr
            if self.world is not None:
                for msg in self.world.update(self.tip_cm, self.gripper_closed):
                    self.events.add("ok" if "SAFE" in msg else ("alert" if "BUZZER" in msg else "info"), "SIM", msg)
            executing = self.mission.phase == EXECUTING
            self.sup.check(st, executing, self.mission.step_elapsed_ok())
            visible = None
            p = self.mission.plan
            # an arm camera moves with the arm, so the target legitimately leaves
            # the view during the approach: skip the visibility rule then
            if p and p.target_track is not None and self.mount != "arm":
                tr = next((t for t in self.tracks if t.track_id == p.target_track), None)
                visible = bool(tr and tr.missed == 0)
            self.mission.tick(self.arm, st, visible)
            self._auto_finish_trial()
            self._decision_step(st)
            self.auto.tick(st)

    def vision_step(self) -> None:
        if self.world is not None:
            with self.lock:
                if self.mount == "arm" and self.tip_cm and self.joint_angles:
                    ja = self.joint_angles
                    frame = self.world.render(arm_camera_pose=(self.tip_cm, ja.yaw, ja.tool_pitch))
                else:
                    frame = self.world.render()
        else:
            ok, frame = self.cap.read()
            if not ok:
                return
            frame = cv2.resize(frame, (self.cfg["vision"]["width"], self.cfg["vision"]["height"]))
        det = self.detectors[self.detector_name]
        dets = det.detect(frame)
        self.det_ms = det.last_ms
        clue = next((d for d in sorted(dets, key=lambda d: -d.conf) if d.cls == "clue_card"), None)
        clue_colour = dominant_colour(frame, clue.box) if clue else None
        ok, enc = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        with self.lock:
            self.last_frame = frame
            self.tracks = self.tracker.update(dets)
            self.clue_colour = clue_colour
            if ok:
                self.frame_jpeg = enc.tobytes()
                self.frame_seq += 1

    def _auto_finish_trial(self) -> None:
        t = self.trials.current
        if not t:
            return
        if self.sup.state == ESTOP:
            self._finish_trial("estop")
        elif self.world is not None and self.world.prop.outcome:
            self._finish_trial(self.world.prop.outcome, self.world.prop.pulled[0] if self.world.prop.pulled else None)
        elif self.mission.phase == ABORTED:
            self._finish_trial("aborted")
        elif self.mission.phase == COMPLETE and self.world is not None and not self.world.prop.pulled:
            self._finish_trial("no_pull", notes=self.mission.plan.target_cls if self.mission.plan else "")

    def _finish_trial(self, outcome: str, target: str | None = None, notes: str = "") -> None:
        t = self.trials.finish(outcome, target, notes)
        if t:
            lvl = "ok" if outcome == "made_safe" else "warn"
            self.events.add(lvl, "TRIAL", f"trial {t.trial_id} ({t.mode}, {t.platform}) ended: {outcome} "
                                          f"in {t.duration_s:.1f}s with {t.operator_inputs} operator inputs")

    def _action(self) -> str:
        return str(self.defuse_cfg.get("action", "pull"))

    def _verb_ing(self) -> str:
        return {"grip": "gripping", "touch": "touching"}.get(self._action(), "pulling")

    # ------------------------------------------------------------ reset
    def reset_larry(self) -> dict:
        """Stop everything, clear E-STOP / SAFE HOLD and all task state, then slowly
        return to the watch pose (gripper left as it is)."""
        self.auto.stop("reset")
        self.auto.reset()
        self.mission.cancel("reset")
        self.mission.reset()
        self.decision = {"stage": "idle"}
        if self.trials.current:
            self._finish_trial("aborted", notes="Larry reset")
        if self.sup.state == ESTOP and not self.sup.reset_estop():
            return {"ok": False, "error": "E-STOP cannot be reset: operator link not healthy"}
        if self.sup.state == "SAFE_HOLD" and not self.sup.resume():
            return {"ok": False, "error": "SAFE HOLD cannot be cleared: operator link not healthy"}
        self.mode = "assisted"
        pose = dict(self.scan_pose if self.mount == "arm" else self.cfg["arm"]["home"])
        pose.pop(1, None)
        self.arm.move(pose, max(self.big_ms, 3000))
        self.events.add("info", "OPERATOR", "RESET LARRY")
        self._say("Larry reset. Returning to my watch position.")
        return {"ok": True}

    # ------------------------------------------------------------ Larry's decision
    def _say(self, text: str, level: str = "info") -> None:
        """Larry 'speaks': the dashboard reads LARRY events aloud."""
        self.decision["said"] = text
        self.events.add(level, "LARRY", text)

    def start_defuse(self) -> dict:
        if self.mission.phase in (EXECUTING, PAUSED, AWAITING_APPROVAL):
            return {"ok": False, "error": "a task is already in progress"}
        if not self.sup.motion_allowed:
            return {"ok": False, "error": f"supervisor is {self.sup.state}"}
        if self.trials.current is None and self.mode != "assisted":
            self.mode = "assisted"
        self.mission.reset()
        self.trials.count_input()
        self.decision = {"stage": "looking", "started": time.time()}
        if self.mount == "arm" and not self.at_scan_pose():
            pose = dict(self.scan_pose)
            pose.pop(1, None)
            self.arm.move(pose, self.big_ms)
            self._say("Moving to look at the device.")
        else:
            self._say("Looking at the device.")
        self._decide_after = None
        return {"ok": True}

    def _decision_step(self, st) -> None:
        d = self.decision
        if d.get("stage") == "looking":
            ready = (self.mount != "arm" or self.at_scan_pose()) and not st.moving
            if not ready:
                if time.time() - d["started"] > self.big_ms / 1000 + 6:
                    d["stage"] = "failed"
                    self._say("I could not reach my viewing position.", "warn")
                return
            if self._decide_after is None:
                self._decide_after = time.time() + float(self.defuse_cfg.get("settle_s", 0.8))
            elif time.time() >= self._decide_after:
                self._decide()
        elif d.get("stage") == "awaiting_approval":
            ph = self.mission.phase
            if ph == EXECUTING:
                d["stage"] = "executing"
                self._say(f"{self._verb_ing().capitalize()} the {d['wire']} wire now.")
            elif ph in (IDLE, ABORTED) or (ph == "REJECTED"):
                d["stage"] = "cancelled"
                self._say("Defusal cancelled.", "warn")
        elif d.get("stage") == "executing":
            ph = self.mission.phase
            if ph == COMPLETE:
                d["stage"] = "done"
                if self._action() == "pull":
                    self._say(f"The {d['wire']} wire has been pulled. Training device made safe.", "ok")
                else:
                    self._say(f"I have located and {'gripped' if self._action() == 'grip' else 'touched'} the "
                              f"{d['wire']} wire. This is the trigger wire. It needs to be removed.", "ok")
            elif ph == ABORTED or self.sup.state == ESTOP:
                d["stage"] = "aborted"
                self._say("Defusal aborted. Arm stopped.", "alert")

    def _decide(self) -> None:
        d = self.decision
        frame = self.last_frame
        if frame is None:
            d["stage"] = "failed"
            self._say("I have no camera image.", "warn")
            return
        zone = self.defuse_cfg["clue_zone"]
        card, fractions = read_card_colour(frame, zone, float(self.defuse_cfg.get("min_card_fraction", 0.18)))
        d.update({"clue": card, "clue_fractions": fractions})
        if card is None:
            d["stage"] = "no_clue"
            self._say("I cannot see a clue card in the clue zone. Show me the card and press defuse again.", "warn")
            return
        wire = self.defuse_cfg.get("rules", {}).get(card, card)
        d["wire"] = wire
        rule = f"clue card is {card}, so the rule says pull the {wire} wire"
        d["reason"] = rule
        if wire not in self.taught.ready_colours():
            d["stage"] = "not_taught"
            self._say(f"Decision: the {card} clue card means the {wire} wire. "
                      f"But I have not been taught where the {wire} wire is.", "warn")
            return
        seen = any(t.cls == f"tab_{wire}" and t.confirmed for t in self.tracks)
        d["camera_sees_wire"] = seen
        track = next((t.track_id for t in self.tracks if t.cls == f"tab_{wire}" and t.confirmed), None)
        if not self.mission.select_taught(wire, self.taught, track, self._action()):
            d["stage"] = "failed"
            self._say("I could not plan the move.", "warn")
            return
        d["stage"] = "awaiting_approval"
        self._say(f"Decision: {rule}. "
                  + ("I can see it. " if seen else "")
                  + "Approve to defuse.", "ok")

    # ------------------------------------------------------------ helpers
    def at_scan_pose(self) -> bool:
        pos = {s.servo_id: s.position for s in self._status.servos}
        return all(pos.get(sid) is not None and abs(pos[sid] - val) <= self.scan_tol
                   for sid, val in self.scan_pose.items() if sid in (3, 4, 5, 6))

    def _track_xy(self, tr):
        u, v = tr.centre
        return self.calib.pixel_to_table(u, v)

    def suggestion(self) -> dict | None:
        """Training-prop rule: clue card colour -> wire to pull. Suggestion only."""
        if not self.clue_colour:
            return None
        cls = f"tab_{self.clue_colour}"
        cands = [t for t in self.tracks if t.cls == cls and t.confirmed]
        if not cands:
            return {"colour": self.clue_colour, "track_id": None, "reason": f"clue card reads {self.clue_colour}; no confirmed {cls} track"}
        best = max(cands, key=lambda t: t.conf)
        return {"colour": self.clue_colour, "track_id": best.track_id, "reason": f"clue card reads {self.clue_colour}"}

    # ------------------------------------------------------------ commands
    def command(self, msg: dict) -> dict:
        cmd = msg.get("cmd")
        # While FIND & TOUCH runs, only approve/deny/abort/E-STOP (and status) may interrupt it
        if cmd not in ("heartbeat", "estop", "reset_estop", "resume", "abort", "approve", "deny", "end_trial",
                       "reset_larry") \
                and self.auto.active:
            return {"ok": False, "error": "Larry is busy with FIND & TOUCH - press ABORT or E-STOP first"}
        with self.lock:
            if cmd == "heartbeat":
                self.sup.heartbeat()
                return {"ok": True}
            if cmd == "estop":
                self.sup.estop(msg.get("reason", "operator E-STOP"))
                self.arm.hold()
                self.auto.stop("emergency stop")
                # an E-STOP ends the task for good: resetting it must never resume the old plan
                self.mission.cancel("E-STOP")
                if self.decision.get("stage") in ("looking", "awaiting_approval", "executing"):
                    self.decision["stage"] = "aborted"
                    self._say("Emergency stop. Task cancelled.", "alert")
                return {"ok": True}
            if cmd == "reset_estop":
                return {"ok": self.sup.reset_estop()}
            if cmd == "resume":
                return {"ok": self.sup.resume()}
            if cmd == "abort":
                self.auto.stop("aborted by operator")
                self.mission.abort(self.arm)
                return {"ok": True}
            if cmd == "set_mode":
                if self.mission.phase in (EXECUTING, PAUSED) or self.trials.current:
                    return {"ok": False, "error": "busy"}
                self.mode = "manual" if msg.get("mode") == "manual" else "assisted"
                self.events.add("info", "OPERATOR", f"control mode: {self.mode.upper()}")
                return {"ok": True}
            if cmd == "set_detector":
                name = msg.get("name")
                if name in self.detectors:
                    self.detector_name = name
                    self.tracker.reset()
                    self.events.add("info", "VISION", f"detector switched to {name}")
                    return {"ok": True}
                return {"ok": False, "error": "unknown detector"}
            if cmd == "select":
                if self.mode != "assisted":
                    return {"ok": False, "error": "select is for ASSISTED mode"}
                tr = next((t for t in self.tracks if t.track_id == msg.get("track_id")), None)
                if not tr:
                    return {"ok": False, "error": "no such track"}
                if not tr.confirmed:
                    return {"ok": False, "error": "track not confirmed yet"}
                colour = tr.cls[4:] if tr.cls.startswith("tab_") else None
                if colour and colour in self.taught.ready_colours():
                    # taught poses exist for this wire: replay them (no camera->table maths)
                    self.trials.count_input()
                    return {"ok": self.mission.select_taught(colour, self.taught, tr.track_id, self._action())}
                if self.platform == "hardware" and not self.ik_allowed:
                    msg_txt = (f"Larry has not been taught where the {colour or tr.cls} is. Teach it first "
                               f"(automatic aiming is off on the real arm until it is calibrated).")
                    self.events.add("warn", "MISSION", msg_txt)
                    return {"ok": False, "error": msg_txt}
                if self.mount == "arm" and not self.at_scan_pose():
                    return {"ok": False, "error": "arm camera: move to SCAN POSE first"}
                self.trials.count_input()
                return {"ok": self.mission.select(tr.cls, self._track_xy(tr), tr.track_id)}
            if cmd == "approve":
                self.trials.count_input()
                if self.auto.phase == "AWAITING_APPROVAL":
                    return {"ok": self.auto.approve()}
                return {"ok": self.mission.approve(self.arm)}
            if cmd == "deny":
                self.trials.count_input()
                self.auto.deny()
                self.mission.deny()
                return {"ok": True}
            if cmd == "find_defuse":
                if self.mission.phase in (EXECUTING, PAUSED, AWAITING_APPROVAL):
                    return {"ok": False, "error": "a task is already in progress"}
                self.trials.count_input()
                return self.auto.start()
            if cmd == "reset_task":
                self.mission.reset()
                return {"ok": True}
            if cmd in ("jog", "grip", "home"):
                return self._manual(cmd, msg)
            if cmd == "reset_larry":
                return self.reset_larry()
            if cmd == "defuse":
                return self.start_defuse()
            if cmd == "teach_pose":
                name = str(msg.get("name", "")).strip()
                if not name or self.mission.phase in (EXECUTING, PAUSED):
                    return {"ok": False, "error": "need a pose name, and not while executing"}
                pos = {s.servo_id: s.position for s in self._status.servos}
                if any(v is None for v in pos.values()):
                    return {"ok": False, "error": "no position reading from every servo"}
                self.taught.save(name, pos)
                src = "REAL ARM" if self.platform == "hardware" else "SIM ARM"
                self.events.add("ok", "OPERATOR", f"taught pose '{name}' saved ({src}): "
                                + " ".join(f"S{k}={v}" for k, v in sorted(pos.items())))
                return {"ok": True}
            if cmd == "delete_pose":
                ok = self.taught.delete(str(msg.get("name", "")))
                if ok:
                    self.events.add("info", "OPERATOR", f"taught pose '{msg.get('name')}' deleted")
                return {"ok": ok}
            if cmd == "goto_pose":
                pose = self.taught.get(str(msg.get("name", "")))
                if pose is None:
                    return {"ok": False, "error": "no such taught pose"}
                if self.mode != "manual" or not self.sup.motion_allowed or self.mission.phase in (EXECUTING, PAUSED):
                    return {"ok": False, "error": "go-to-pose needs MANUAL mode and NOMINAL"}
                self.trials.count_input()
                self.arm.move(pose, self.big_ms)
                self.events.add("info", "OPERATOR", f"moving to taught pose '{msg.get('name')}'")
                return {"ok": True}
            if cmd == "run_taught":
                colour = str(msg.get("colour", ""))
                if self.mode != "assisted":
                    return {"ok": False, "error": "switch to ASSISTED mode to run a taught pull"}
                self.trials.count_input()
                return {"ok": self.mission.select_taught(colour, self.taught, msg.get("track_id"), self._action())}
            if cmd == "scan_pose":
                if not self.sup.motion_allowed or self.mission.phase in (EXECUTING, PAUSED):
                    return {"ok": False, "error": "motion not allowed"}
                self.trials.count_input()
                pose = dict(self.scan_pose)
                pose.pop(1, None)            # keep whatever the gripper is holding
                self.arm.move(pose, self.big_ms)
                self.events.add("info", "OPERATOR", "moving to scan pose")
                return {"ok": True}
            if cmd == "new_scene":
                if self.world is None or self.trials.current or self.mission.phase in (EXECUTING, PAUSED):
                    return {"ok": False, "error": "busy or no simulator"}
                self.world.new_scene(int(msg.get("seed", int(time.time()) % 100000)))
                self.tracker.reset()
                self.mission.reset()
                self.events.add("info", "SIM", f"new mock-device scene (seed {self.world.seed})")
                return {"ok": True}
            if cmd == "start_trial":
                if self.trials.current:
                    return {"ok": False, "error": "trial already running"}
                if self.mission.phase in (EXECUTING, PAUSED, AWAITING_APPROVAL) or not self.sup.motion_allowed:
                    return {"ok": False, "error": "finish or abort the current task first"}
                if self.world is not None:
                    # optional fixed seed makes a trial scene reproducible
                    self.world.new_scene(int(msg.get("seed", int(time.time() * 1000) % 1_000_000)))
                    self.tracker.reset()
                    self.mission.reset()
                self.arm.move(dict(self.scan_pose if self.mount == "arm" else self.cfg["arm"]["home"]), self.big_ms)
                t = self.trials.start(self.mode, self.platform, self.world.seed if self.world else None)
                self.events.add("info", "TRIAL", f"trial {t.trial_id} started ({self.mode}, {self.platform})")
                return {"ok": True}
            if cmd == "end_trial":
                self._finish_trial(msg.get("outcome", "aborted"), notes=msg.get("notes", "operator ended"))
                return {"ok": True}
            if cmd == "inject_fault":
                if isinstance(self.arm, SimArm):
                    sid = msg.get("servo")
                    self.arm.inject_fault(int(sid) if sid else None)
                    self.events.add("warn", "SIM", f"fault injection: {'servo ' + str(sid) + ' stalled' if sid else 'cleared'}")
                    return {"ok": True}
                return {"ok": False, "error": "fault injection is simulator-only"}
        return {"ok": False, "error": f"unknown command {cmd}"}

    def _manual(self, cmd: str, msg: dict) -> dict:
        if self.mode != "manual":
            return {"ok": False, "error": "manual controls require MANUAL mode"}
        if not self.sup.motion_allowed or self.mission.phase in (EXECUTING, PAUSED):
            return {"ok": False, "error": "motion not allowed"}
        self.trials.count_input()
        if cmd == "home":
            self.arm.move(dict(self.cfg["arm"]["home"]), self.big_ms)
        elif cmd == "grip":
            g = self.cfg["arm"]["gripper_open"] if self.gripper_closed else self.cfg["arm"]["gripper_closed"]
            self.arm.move({1: g}, 500)
        else:
            sid = int(msg["servo"])
            step = int(msg.get("delta", self.cfg["control"]["jog_step_units"]))
            cur = self.arm.targets[sid]
            self.arm.move({sid: cur + step}, 250)
        return {"ok": True}

    # ------------------------------------------------------------ telemetry
    def telemetry(self) -> dict:
        with self.lock:
            st = self._status
            tracks = []
            for t in self.tracks:
                if t.missed > 3:
                    continue
                x, y = self._track_xy(t)
                tracks.append({
                    "id": t.track_id, "cls": t.cls, "conf": round(t.conf, 3), "confirmed": t.confirmed,
                    "box": [round(v, 1) for v in t.box], "centre": [round(v, 1) for v in t.centre],
                    "xy_cm": [round(x, 1), round(y, 1)],
                    "reachable": self.kin.solve_any(x, y, 1.0) is not None,
                })
            ja = self.joint_angles
            pts = self.kin.joint_points(ja) if ja else []
            return {
                "t": time.time(),
                "uptime_s": round(time.time() - self.t_start, 1),
                "platform": self.platform,
                "mode": self.mode,
                "arm": {
                    "kind": st.kind, "connected": st.connected, "moving": st.moving, "error": st.error,
                    "servos": [s.__dict__ for s in st.servos],
                    "power": None if not st.power else st.power.__dict__,
                    "tip_cm": None if not self.tip_cm else [round(v, 1) for v in self.tip_cm],
                    "gripper_closed": self.gripper_closed,
                    "joint_points_cm": [[round(c, 2) for c in p] for p in pts],
                    "angles": None if not ja else {k: round(v, 1) for k, v in ja.__dict__.items()},
                },
                "safety": self.sup.snapshot(),
                "mission": self.mission.snapshot(),
                "taught": self.taught.snapshot(),
                "decision": dict(self.decision),
                "auto": self.auto.snapshot(),
                "defuse": {"clue_zone": self.defuse_cfg["clue_zone"], "rules": self.defuse_cfg.get("rules", {}),
                           "action": self._action()},
                "vision": {
                    "source": self.source, "detector": self.detector_name,
                    "mount": self.mount, "at_scan_pose": self.at_scan_pose(),
                    "detectors": list(self.detectors), "det_ms": round(self.det_ms, 1),
                    "fps": round(self.vision_hz, 1), "frame_seq": self.frame_seq,
                    "tracks": tracks, "clue_colour": self.clue_colour, "suggestion": self.suggestion(),
                },
                "sim": None if not self.world else {
                    "seed": self.world.seed, "held": self.world.held,
                    "outcome": self.world.prop.outcome, "pulled": self.world.prop.pulled,
                    "tip_px": None if not self.world.tip_px else [round(v, 1) for v in self.world.tip_px],
                },
                "trial": None if not self.trials.current else {
                    **self.trials.current.__dict__, "elapsed_s": round(time.time() - self.trials.current.started, 1)},
                "loop": {"control_hz": round(self.control_hz, 1), "control_ms": round(self.control_ms, 2),
                         "vision_hz": round(self.vision_hz, 1)},
            }

    def static_info(self) -> dict:
        return {
            "payload": payload_table(self.cfg),
            "reach_cm": round(self.kin.reach_cm(), 1),
            "links_cm": self.cfg["arm"]["links_cm"],
            "servos": self.cfg["arm"]["servos"],
            "calibration": {"source": self.calib.source, "pixels": self.calib.pixels, "table_cm": self.calib.table,
                            "reprojection_error_cm": round(self.calib.reprojection_error_cm(), 3)},
            "workspace": self.cfg["workspace"],
            "safety": self.cfg["safety"],
            "frame": [self.cfg["vision"]["width"], self.cfg["vision"]["height"]],
        }
