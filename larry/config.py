"""Configuration loading."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "larry.yaml"


def _int_keys(d: Any) -> Any:
    """YAML gives servo ids as ints already, but keep this robust to string keys."""
    if isinstance(d, dict):
        out = {}
        for k, v in d.items():
            if isinstance(k, str) and k.isdigit():
                k = int(k)
            out[k] = _int_keys(v)
        return out
    return d


def load_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else DEFAULT_CONFIG
    with open(p, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return _int_keys(cfg)


def resolve(path: str | Path) -> Path:
    """Resolve a repo-relative path."""
    p = Path(path)
    return p if p.is_absolute() else ROOT / p
