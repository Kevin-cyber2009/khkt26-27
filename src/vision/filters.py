"""Signal smoothing for cursor and head-pose measurements."""
from __future__ import annotations
from dataclasses import dataclass
import math

class EMAFilter:
    """Exponential moving average: y = alpha*x + (1-alpha)*previous."""
    def __init__(self, alpha: float = 0.28) -> None:
        if not 0.0 < alpha <= 1.0:
            raise ValueError("alpha must be in (0, 1]")
        self.alpha, self.value = alpha, None

    def reset(self) -> None:
        self.value = None

    def __call__(self, value: float) -> float:
        self.value = float(value) if self.value is None else self.alpha * value + (1-self.alpha) * self.value
        return self.value

@dataclass
class _LowPass:
    value: float | None = None
    def apply(self, value: float, alpha: float) -> float:
        self.value = value if self.value is None else alpha * value + (1-alpha) * self.value
        return self.value

class OneEuroFilter:
    """Adaptive low-pass filter; beta increases cutoff during fast motion."""
    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.04, d_cutoff: float = 1.0) -> None:
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self._x, self._dx, self._last_t = _LowPass(), _LowPass(), None
        self._last_raw = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / max(dt, 1e-6))

    def reset(self) -> None:
        self._x, self._dx, self._last_t, self._last_raw = _LowPass(), _LowPass(), None, None

    def __call__(self, value: float, timestamp: float | None = None) -> float:
        t = timestamp if timestamp is not None else __import__('time').monotonic()
        if self._last_t is None:
            self._last_t, self._last_raw = t, value
            return self._x.apply(value, 1.0)
        dt = max(t-self._last_t, 1e-6)
        derivative = (value-self._last_raw)/dt
        ed = self._dx.apply(derivative, self._alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(ed)
        result = self._x.apply(value, self._alpha(cutoff, dt))
        self._last_t, self._last_raw = t, value
        return result
