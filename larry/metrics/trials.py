"""Trial logging for the manual-vs-assisted comparison in the Larry 2.0 doc:
grasp success rate (~20 attempts), time from spotting the object to grabbing
it, and how many operator inputs each method needs.

Every row records whether it ran on the simulator or on hardware, so
simulated numbers are never mistaken for real results.
"""
from __future__ import annotations

import csv
import statistics
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class Trial:
    trial_id: int
    mode: str              # manual | assisted
    platform: str          # sim | hardware
    started: float
    ended: float | None = None
    duration_s: float | None = None
    operator_inputs: int = 0
    target: str | None = None
    outcome: str | None = None    # made_safe | buzzer | no_pull | aborted | estop
    scene_seed: int | None = None
    notes: str = ""


class TrialLogger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.current: Trial | None = None
        self.rows: list[dict] = self._load()

    def _load(self) -> list[dict]:
        if not self.path.exists():
            return []
        with open(self.path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def start(self, mode: str, platform: str, scene_seed: int | None) -> Trial:
        tid = 1 + max([int(r["trial_id"]) for r in self.rows] or [0])
        self.current = Trial(tid, mode, platform, time.time(), scene_seed=scene_seed)
        return self.current

    def count_input(self, n: int = 1) -> None:
        if self.current:
            self.current.operator_inputs += n

    def finish(self, outcome: str, target: str | None = None, notes: str = "") -> Trial | None:
        t = self.current
        if not t:
            return None
        t.ended = time.time()
        t.duration_s = round(t.ended - t.started, 2)
        t.outcome, t.target, t.notes = outcome, target or t.target, notes
        new = not self.path.exists()
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=[fl.name for fl in fields(Trial)])
            if new:
                w.writeheader()
            w.writerow(asdict(t))
        self.rows.append({k: str(v) for k, v in asdict(t).items()})
        self.current = None
        return t

    def summary(self) -> dict:
        out = {}
        for platform in ("sim", "hardware"):
            for mode in ("manual", "assisted"):
                rows = [r for r in self.rows if r["platform"] == platform and r["mode"] == mode]
                if not rows:
                    continue
                ok = [r for r in rows if r["outcome"] == "made_safe"]
                durs = [float(r["duration_s"]) for r in ok if r["duration_s"] not in ("", "None")]
                inputs = [int(r["operator_inputs"]) for r in rows]
                out[f"{platform}/{mode}"] = {
                    "n": len(rows),
                    "success_rate": round(len(ok) / len(rows), 3),
                    "median_time_s": round(statistics.median(durs), 2) if durs else None,
                    "median_inputs": statistics.median(inputs) if inputs else None,
                }
        return out
