"""Adaptive local cursor slowing and gentle target attraction."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class PrecisionResult:
    """One adjusted cursor position and its precision feedback state."""

    x: float
    y: float
    slowed: bool
    attracted: bool
    factor: float


class PrecisionCursor:
    """Slow near UI targets and gently attract slow inward movements."""

    def __init__(self, slowdown_factor: float = .45, radius_px: float = 180.,
                 attraction_radius_px: float = 42., attraction_strength: float = .12,
                 exit_delay_sec: float = .25, attraction_max_step_px: float = 9.,
                 enabled: bool = True, max_slow_step_px: float = 55.) -> None:
        self.slowdown_factor = max(.1, min(1., float(slowdown_factor)))
        self.radius_px = max(1., float(radius_px))
        self.attraction_radius_px = max(0., float(attraction_radius_px))
        self.attraction_strength = max(0., min(.35, float(attraction_strength)))
        self.exit_delay_sec = max(0., float(exit_delay_sec))
        self.attraction_max_step_px = max(0., float(attraction_max_step_px))
        self.max_slow_step_px = max(1., float(max_slow_step_px))
        self.enabled = bool(enabled)
        self._magnet_target: tuple[float, float] | None = None
        self._magnet_seen_at = -1e9

    @staticmethod
    def _nearest(point: tuple[float, float], targets: Iterable[tuple[float, float]]) -> tuple[tuple[float, float] | None, float]:
        target, distance = None, math.inf
        for candidate in targets:
            d = math.dist(point, candidate)
            if d < distance:
                target, distance = candidate, d
        return target, distance

    def update(self, current: tuple[float, float], desired: tuple[float, float],
               targets: Iterable[tuple[float, float]], now: float,
               manual_enabled: bool = False) -> PrecisionResult:
        """Adjust one pixel-coordinate step; attraction never resists outward motion."""
        points = tuple((float(x), float(y)) for x, y in targets)
        current = (float(current[0]), float(current[1]))
        desired = (float(desired[0]), float(desired[1]))
        target, current_distance = self._nearest(current, points)
        _, desired_distance = self._nearest(desired, points)
        distance = min(current_distance, desired_distance)

        factor = 1.0
        near_target = self.enabled and target is not None and distance < self.radius_px
        if near_target:
            # Ramp down progressively instead of creating a sudden speed change.
            influence = max(0., min(1., 1. - distance / self.radius_px))
            factor = 1. - influence * (1. - self.slowdown_factor)
        if manual_enabled:
            factor = min(factor, self.slowdown_factor)

        dx, dy = desired[0] - current[0], desired[1] - current[1]
        # A distant target crossing is intentional gross motion; don't make it
        # crawl just because it passes near a control. Attraction is bounded below.
        if math.hypot(dx, dy) > self.max_slow_step_px and not manual_enabled:
            factor = 1.0
        x, y = current[0] + dx * factor, current[1] + dy * factor
        attracted = False
        if self.enabled and target is not None and current_distance <= self.attraction_radius_px:
            self._magnet_target = target
            self._magnet_seen_at = float(now)
        magnet = self._magnet_target
        if magnet is not None:
            magnet_distance = math.dist(current, magnet)
            if (float(now) - self._magnet_seen_at <= self.exit_delay_sec and
                    magnet_distance <= max(self.attraction_radius_px * 1.8, self.attraction_radius_px + 1.)):
                step = math.hypot(dx, dy)
                toward = dx * (magnet[0] - current[0]) + dy * (magnet[1] - current[1])
                # Only help a slow movement aimed toward the target. Moving away is free.
                if (step <= self.max_slow_step_px and self.enabled and self.attraction_radius_px > 0 and
                        magnet_distance <= self.attraction_radius_px and
                        0. < step <= self.attraction_max_step_px and toward > 0.):
                    proximity = 1. - magnet_distance / self.attraction_radius_px
                    pull = self.attraction_strength * max(0., min(1., proximity))
                    x += (magnet[0] - x) * pull
                    y += (magnet[1] - y) * pull
                    attracted = pull > 0.
            else:
                self._magnet_target = None

        return PrecisionResult(x, y, factor < .999, attracted, factor)

    def reset(self) -> None:
        """Clear a retained magnet when the user changes control context."""
        self._magnet_target = None
        self._magnet_seen_at = -1e9
