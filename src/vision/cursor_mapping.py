"""Helpers for mapping camera coordinates into a comfortable cursor working zone."""
from __future__ import annotations

from collections.abc import Mapping


def _smoothstep(value: float) -> float:
    """Clamp to [0, 1], then ease the endpoints without overshoot."""
    t = max(0.0, min(1.0, float(value)))
    return t * t * (3.0 - 2.0 * t)


def map_active_roi(x: float, y: float, roi: Mapping[str, float]) -> tuple[float, float]:
    """Map normalized camera coordinates through a safe ROI to screen [0, 1].

    The ROI stays away from camera edges (where hands/faces are often lost), while
    smoothstep easing preserves exact screen corners and avoids abrupt clamping.
    """
    x0, x1 = float(roi.get("x_min", .16)), float(roi.get("x_max", .84))
    y0, y1 = float(roi.get("y_min", .22)), float(roi.get("y_max", .78))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("ROI maximums must be greater than minimums")
    return _smoothstep((float(x) - x0) / (x1 - x0)), _smoothstep((float(y) - y0) / (y1 - y0))
