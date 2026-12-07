"""Short tracking-loss grace periods that keep cursor filters continuous."""
from __future__ import annotations


class TrackingGrace:
    """Distinguish brief dropped frames from a real tracking timeout."""

    def __init__(self, grace_sec: float = .16, safety_timeout_sec: float = 1.5) -> None:
        self.grace_sec = max(0.0, float(grace_sec))
        self.safety_timeout_sec = max(self.grace_sec, float(safety_timeout_sec))
        self.last_seen: float | None = None

    def mark_seen(self, now: float) -> None:
        """Record the latest reliable landmark timestamp."""
        self.last_seen = float(now)

    def reset(self) -> None:
        """Forget tracking after a deliberate mode/calibration transition."""
        self.last_seen = None

    def within_grace(self, now: float) -> bool:
        """Return true while a short gap should freeze, not reset, the cursor."""
        return self.last_seen is not None and 0.0 <= float(now) - self.last_seen <= self.grace_sec

    def expired(self, now: float) -> bool:
        """Return true only after the longer safety timeout has elapsed."""
        return self.last_seen is not None and float(now) - self.last_seen > self.safety_timeout_sec
