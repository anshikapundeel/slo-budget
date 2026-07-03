"""Load SLOs and measurements from JSON.

A config file describes one or more SLOs and the observed counts. Two
shapes are supported, matching the two commands:

account (budget over the window):
    {
      "slos": [
        {
          "name": "checkout-availability",
          "objective": 0.999,
          "window_days": 28,
          "description": "non-5xx responses",
          "good": 9985000,
          "total": 9990000,
          "elapsed_days": 14
        }
      ]
    }

burn (multi-window burn-rate alerting):
    {
      "slos": [
        {
          "name": "checkout-availability",
          "objective": 0.999,
          "window_days": 30,
          "long_window":  {"good": 9600, "total": 10000, "duration_hours": 1},
          "short_window": {"good": 9600, "total": 10000, "duration_hours": 0.0833}
        }
      ]
    }
"""

from __future__ import annotations

import json
from pathlib import Path

from .model import SLO, Measurement


def _slo_from(d: dict) -> SLO:
    return SLO(
        name=str(d["name"]),
        objective=float(d["objective"]),
        window_days=int(d.get("window_days", 28)),
        description=str(d.get("description", "")),
    )


def load_account(path: str | Path) -> list[tuple[SLO, int, int, float | None]]:
    """Returns list of (slo, good, total, elapsed_days|None)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for d in doc.get("slos", []):
        slo = _slo_from(d)
        good = int(d["good"])
        total = int(d["total"])
        elapsed = d.get("elapsed_days")
        elapsed = float(elapsed) if elapsed is not None else None
        out.append((slo, good, total, elapsed))
    return out


def _measurement(d: dict) -> Measurement:
    return Measurement(
        good=int(d["good"]),
        total=int(d["total"]),
        duration_hours=float(d.get("duration_hours", 0.0)),
    )


def load_burn(path: str | Path) -> list[tuple[SLO, Measurement, Measurement]]:
    """Returns list of (slo, long_window, short_window)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for d in doc.get("slos", []):
        slo = _slo_from(d)
        long_w = _measurement(d["long_window"])
        short_w = _measurement(d["short_window"])
        out.append((slo, long_w, short_w))
    return out
