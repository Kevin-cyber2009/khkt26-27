"""Time-based global pointer dwell selection with movement-based rearming."""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class DwellState:
    """Immutable snapshot of a spatial dwell-selection cycle."""

    active: bool
    progress: float
    triggered: bool
    anchor: tuple[float, float] | None


class SpatialDwellClick:
    """Trigger one click after a steady pointer dwell, then wait for movement."""

    def __init__(self, dwell_sec: float = 1.2, radius_px: float = 28.0,
                 rearm_radius_px: float = 38.0, cooldown_sec: float = .8) -> None:
        self.dwell_sec = max(.01, float(dwell_sec))
        self.radius_px = max(0., float(radius_px))
        self.rearm_radius_px = max(self.radius_px, float(rearm_radius_px))
        self.cooldown_sec = max(0., float(cooldown_sec))
        self.reset()

    def update(self, pointer: tuple[float, float], now: float,
               enabled: bool = True) -> DwellState:
        """Update from global pointer pixels and a monotonic timestamp."""
        if not enabled:
            self.reset()
            return DwellState(False, 0., False, None)
        point = (float(pointer[0]), float(pointer[1]))
        current = float(now)
        if not all(math.isfinite(value) for value in (*point, current)):
            self.reset()
            return DwellState(False, 0., False, None)

        if self._disarmed:
            assert self._anchor is not None
            if math.dist(point, self._anchor) < self.rearm_radius_px:
                return DwellState(False, 1., False, self._anchor)
            # A clear movement away rearms and begins a new dwell at this point.
            self._disarmed = False
            self._anchor = point
            self._started_at = current
            return DwellState(True, 0., False, point)

        if self._anchor is None or self._started_at is None:
            self._anchor = point
            self._started_at = current
            return DwellState(True, 0., False, point)

        if math.dist(point, self._anchor) > self.radius_px:
            self._anchor = point
            self._started_at = current
            return DwellState(True, 0., False, point)

        progress = max(0., min(1., (current - self._started_at) / self.dwell_sec))
        ready = current - self._last_trigger_at >= self.cooldown_sec
        if progress >= 1. and ready:
            self._disarmed = True
            self._last_trigger_at = current
            self._anchor = point
            return DwellState(False, 1., True, point)
        return DwellState(True, progress, False, self._anchor)

    def reset(self) -> None:
        """Clear the anchor, timer and one-shot disarmed latch."""
        self._anchor: tuple[float, float] | None = None
        self._started_at: float | None = None
        self._last_trigger_at = float("-inf")
        self._disarmed = False
