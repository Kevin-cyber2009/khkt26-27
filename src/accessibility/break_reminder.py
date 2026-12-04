"""Non-blocking active-use timer with an inactivity reset."""
from __future__ import annotations


class BreakReminder:
    """Remind after accumulated pointer activity and reset after long inactivity."""

    def __init__(self, interval_sec: float = 1200., idle_reset_sec: float = 60.,
                 enabled: bool = True) -> None:
        self.interval_sec = max(1., float(interval_sec))
        self.idle_reset_sec = max(0., float(idle_reset_sec))
        self.enabled = bool(enabled)
        self.elapsed_sec = 0.
        self._last_tick: float | None = None
        self._was_active = False
        self._idle_since: float | None = None

    def update(self, active: bool, now: float) -> bool:
        """Update from a UI timer tick; return true once when a break reminder is due."""
        now = float(now)
        if not self.enabled:
            self._last_tick = now
            self._was_active = False
            self._idle_since = now
            return False

        if active:
            if self._was_active and self._last_tick is not None:
                # Ignore a stalled UI gap; never count an unobserved interval as use.
                delta = now - self._last_tick
                if 0. <= delta <= .5:
                    self.elapsed_sec += delta
            elif self._idle_since is not None and now - self._idle_since >= self.idle_reset_sec:
                self.elapsed_sec = 0.
            self._was_active = True
            self._idle_since = None
            self._last_tick = now
            if self.elapsed_sec >= self.interval_sec:
                self.elapsed_sec = 0.
                return True
            return False

        self._was_active = False
        self._last_tick = now
        if self._idle_since is None:
            self._idle_since = now
        elif now - self._idle_since >= self.idle_reset_sec:
            self.elapsed_sec = 0.
        return False

    def set_enabled(self, enabled: bool, now: float) -> None:
        """Set reminder preference and start a fresh idle interval."""
        self.enabled = bool(enabled)
        self.elapsed_sec = 0.
        self._last_tick = float(now)
        self._was_active = False
        self._idle_since = float(now)

    def reset(self, now: float) -> None:
        """Reset active-use time without changing the enabled preference."""
        self.elapsed_sec = 0.
        self._last_tick = float(now)
        self._was_active = False
        self._idle_since = float(now)

    @property
    def remaining_sec(self) -> float:
        """Return time remaining until the next reminder."""
        return max(0., self.interval_sec - self.elapsed_sec)
