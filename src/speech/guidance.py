"""Rate limiting helpers for local screen-reader style announcements."""
from __future__ import annotations

import re


class AnnouncementGate:
    """Suppress rapid repeats and closely spaced navigation announcements."""

    def __init__(self, min_interval_sec: float = .65,
                 repeat_interval_sec: float = 2.5) -> None:
        self.min_interval_sec = max(0., float(min_interval_sec))
        self.repeat_interval_sec = max(self.min_interval_sec, float(repeat_interval_sec))
        self.last_text = ""
        self.last_time = -1e9
        self._announced_at: dict[str, float] = {}

    @staticmethod
    def normalize(text: str) -> str:
        """Normalize case and whitespace so labels compare consistently."""
        return re.sub(r"\s+", " ", str(text)).strip().casefold()

    def allow(self, text: str, now: float, *, force: bool = False) -> bool:
        """Return whether this guidance item can be announced at the given time."""
        normalized = self.normalize(text)
        if not normalized:
            return False
        elapsed = float(now) - self.last_time
        last_same = float(now) - self._announced_at.get(normalized, -1e9)
        if not force and last_same < self.repeat_interval_sec:
            return False
        if not force and elapsed < self.min_interval_sec:
            return False
        self.last_text, self.last_time = normalized, float(now)
        self._announced_at[normalized] = float(now)
        # Keep hover/scan histories bounded in a long-running session.
        self._announced_at = {key: stamp for key, stamp in self._announced_at.items()
                              if float(now) - stamp < self.repeat_interval_sec * 4}
        return True

    def was_recently_announced(self, text: str, now: float) -> bool:
        """Check whether the same navigation label was spoken very recently."""
        announced_at = self._announced_at.get(self.normalize(text), -1e9)
        return float(now) - announced_at < self.repeat_interval_sec
