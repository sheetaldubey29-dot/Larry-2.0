"""Theoretical payload vs reach, from the Larry 2.0 doc's torque analysis.

torque (kg*cm) = mass (kg) * distance (cm). With a 25 kg*cm base servo the
full 5 lb (2.27 kg) can only be held ~11 cm from the joint. The arm's own
weight uses up part of the torque budget, so we subtract an estimated
self-moment. These are THEORETICAL limits; the test protocol in
docs/TEST_PROTOCOL.md measures the real ones at short/medium/full reach.
"""
from __future__ import annotations

LB_TO_KG = 0.45359237


def theoretical_payload_kg(reach_cm: float, servo_kgcm: float, self_moment_kgcm: float = 0.0) -> float:
    if reach_cm <= 0:
        raise ValueError("reach must be positive")
    return max(0.0, (servo_kgcm - self_moment_kgcm) / reach_cm)


def payload_table(cfg: dict, reaches_cm=(5, 11, 15, 20, 25, 30, 36)) -> list[dict]:
    a = cfg["arm"]
    out = []
    for r in reaches_cm:
        kg = theoretical_payload_kg(r, a["base_servo_kgcm"], a.get("arm_self_moment_kgcm", 0.0))
        out.append({"reach_cm": r, "kg": round(kg, 2), "lb": round(kg / LB_TO_KG, 2),
                    "kind": "theoretical"})
    return out
