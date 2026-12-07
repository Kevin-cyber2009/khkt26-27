"""Geometry-only face signals and debounced gaze/mouth controls."""
from __future__ import annotations

import math
from dataclasses import dataclass

from src.vision.filters import EMAFilter, OneEuroFilter


def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


@dataclass(frozen=True)
class FaceFeatures:
    """Normalized eye gaze, coarse head pose, and mouth opening ratio."""
    gaze_x: float
    gaze_y: float
    yaw: float
    pitch: float
    roll: float
    mar: float
    ear_left: float
    ear_right: float
    face_center_x: float
    face_center_y: float


def extract_face_features(points: list[tuple[float, float, float]]) -> FaceFeatures | None:
    """Extract simple ratios from the 478-point refined Face Mesh layout."""
    if len(points) < 478:
        return None

    def p(index: int) -> tuple[float, float]:
        return float(points[index][0]), float(points[index][1])

    def iris_center(indices: range) -> tuple[float, float]:
        return (sum(p(i)[0] for i in indices) / len(indices),
                sum(p(i)[1] for i in indices) / len(indices))

    # Iris centers are normalized within each eye corner span and eyelid height.
    eyes = ((33, 133, 159, 145, range(468, 473)),
            (362, 263, 386, 374, range(473, 478)))
    gaze_x_values: list[float] = []
    gaze_y_values: list[float] = []
    for outer, inner, top, bottom, iris_ids in eyes:
        a, b, iris = p(outer), p(inner), iris_center(iris_ids)
        lo, hi = sorted((a[0], b[0]))
        width = max(hi - lo, 1e-5)
        # Keep the displayed image's left-to-right axis consistent for both eyes.
        gaze_x_values.append((iris[0] - lo) / width)
        upper, lower = p(top), p(bottom)
        eye_height = max(abs(lower[1] - upper[1]), .006)
        gaze_y_values.append((iris[1] - min(upper[1], lower[1])) / eye_height)

    eye_mid = ((p(33)[0] + p(263)[0]) / 2, (p(33)[1] + p(263)[1]) / 2)
    face_left, face_right = p(234), p(454)
    face_width = max(_distance(face_left, face_right), .05)
    nose = p(1)
    # These ratios are coarse webcam-relative pose estimates, not clinical angles.
    yaw = (nose[0] - eye_mid[0]) / face_width
    eye_line_y = (p(33)[1] + p(263)[1]) / 2
    chin_y = p(152)[1]
    pitch = (nose[1] - eye_line_y) / max(abs(chin_y - eye_line_y), .05)
    # A flipped webcam reverses landmark order; always measure left to right.
    eye_dx = p(263)[0] - p(33)[0]
    eye_dy = p(263)[1] - p(33)[1]
    if eye_dx < 0:
        eye_dx, eye_dy = -eye_dx, -eye_dy
    roll = math.atan2(eye_dy, eye_dx)
    # Eye Aspect Ratio: vertical eyelid distances divided by twice the eye width.
    # Two vertical pairs reduce sensitivity to a single noisy landmark.
    ear_left = (_distance(p(160), p(144)) + _distance(p(158), p(153))) / (2 * max(_distance(p(33), p(133)), .005))
    ear_right = (_distance(p(385), p(380)) + _distance(p(387), p(373))) / (2 * max(_distance(p(362), p(263)), .005))
    mouth_width = max(_distance(p(78), p(308)), .005)
    mar = _distance(p(13), p(14)) / mouth_width
    return FaceFeatures(
        gaze_x=sum(gaze_x_values) / 2,
        gaze_y=sum(gaze_y_values) / 2,
        yaw=yaw,
        pitch=pitch,
        roll=roll,
        mar=mar,
        ear_left=ear_left,
        ear_right=ear_right,
        face_center_x=(face_left[0] + face_right[0]) / 2,
        face_center_y=(p(10)[1] + chin_y) / 2,
    )


class MouthTrigger:
    """EMA-smoothed mouth trigger; fire once per open/close cycle."""
    def __init__(self, mar_threshold: float = .30, mouth_hold_sec: float = .12,
                 long_open_sec: float = 1.0, cooldown_sec: float = .8,
                 smoothing: float = .35, drag_hold_sec: float = .55,
                 enable_click: bool = True, enable_drag: bool = False) -> None:
        self.mar_threshold = max(.01, float(mar_threshold))
        self.mouth_hold_sec = max(0., float(mouth_hold_sec))
        self.long_open_sec = max(self.mouth_hold_sec, float(long_open_sec))
        self.drag_hold_sec = max(self.mouth_hold_sec, min(float(drag_hold_sec), self.long_open_sec))
        self.enable_click, self.enable_drag = bool(enable_click), bool(enable_drag)
        self.cooldown_sec = max(0., float(cooldown_sec))
        self.filter = EMAFilter(max(.01, min(1., float(smoothing))))
        self.open_since: float | None = None
        self.long_fired = False
        self.cycle_fired = False
        self.last_fire = -1e9
        self.smoothed_mar: float | None = None

    def update(self, mar: float | None, now: float) -> str | None:
        """Fire on stable opening; drag and long actions use longer hold thresholds."""
        if mar is None or not math.isfinite(mar):
            self.reset()
            return None
        self.smoothed_mar = self.filter(float(mar))
        if self.smoothed_mar >= self.mar_threshold:
            if self.open_since is None:
                self.open_since = now
            held = now - self.open_since
            ready = now - self.last_fire >= self.cooldown_sec
            if self.enable_drag and held >= self.drag_hold_sec and not self.cycle_fired and ready:
                self.cycle_fired = True
                self.last_fire = now
                return "MOUTH_DRAG_TOGGLE"
            if not self.enable_click and not self.enable_drag and held >= self.long_open_sec and not self.long_fired and ready:
                self.long_fired = True
                self.cycle_fired = True
                self.last_fire = now
                return "MOUTH_LONG_OPEN"
            if self.enable_click and not self.enable_drag and held >= self.mouth_hold_sec and not self.cycle_fired and ready:
                self.cycle_fired = True
                self.last_fire = now
                return "MOUTH_OPEN"
            return None
        if self.open_since is None:
            return None
        held = now - self.open_since
        self.open_since = None
        self.long_fired = False
        already_fired = self.cycle_fired
        self.cycle_fired = False
        if already_fired or held < self.mouth_hold_sec or now - self.last_fire < self.cooldown_sec:
            return None
        if self.enable_drag and held >= self.drag_hold_sec:
            self.last_fire = now
            return "MOUTH_DRAG_TOGGLE"
        if self.enable_click:
            self.last_fire = now
            return "MOUTH_OPEN"
        if not self.enable_drag and held >= self.long_open_sec:
            self.last_fire = now
            return "MOUTH_LONG_OPEN"
        return None

    def reset(self) -> None:
        """Clear temporal state after face tracking is lost."""
        self.open_since = None
        self.long_fired = False
        self.cycle_fired = False
        self.smoothed_mar = None
        self.filter.reset()


class EyeWinkTrigger:
    """Recognize a deliberate one-eye wink, ignoring short or two-eye blinks."""

    def __init__(self, closed_ear: float = .16, open_ear: float = .20,
                 hold_sec: float = .30, cooldown_sec: float = .8,
                 smoothing: float = .45) -> None:
        self.closed_ear = max(.01, float(closed_ear))
        self.open_ear = max(self.closed_ear + .01, float(open_ear))
        self.hold_sec = max(.12, float(hold_sec))
        self.cooldown_sec = max(0., float(cooldown_sec))
        self.left_filter = EMAFilter(max(.01, min(1., float(smoothing))))
        self.right_filter = EMAFilter(max(.01, min(1., float(smoothing))))
        self.candidate: str | None = None
        self.since: float | None = None
        self.last_fire = -1e9
        self.armed = True

    def update(self, ear_left: float | None, ear_right: float | None, now: float) -> str | None:
        """Emit once after one eye stays closed while the other remains open."""
        if (ear_left is None or ear_right is None or
                not math.isfinite(ear_left) or not math.isfinite(ear_right)):
            self.reset()
            return None
        left = self.left_filter(float(ear_left))
        right = self.right_filter(float(ear_right))
        if left >= self.open_ear and right >= self.open_ear:
            self.armed = True
            self.candidate = None
            self.since = None
            return None
        if left <= self.closed_ear and right >= self.open_ear:
            candidate = "EYE_WINK_LEFT"
        elif right <= self.closed_ear and left >= self.open_ear:
            candidate = "EYE_WINK_RIGHT"
        else:
            self.candidate = None
            self.since = None
            return None
        if not self.armed:
            return None
        if candidate != self.candidate:
            self.candidate, self.since = candidate, now
            return None
        if self.since is None or now - self.since < self.hold_sec:
            return None
        if now - self.last_fire < self.cooldown_sec:
            return None
        self.armed = False
        self.last_fire = now
        return candidate

    def reset(self) -> None:
        """Clear partial wink timing after tracking loss or emergency stop."""
        self.candidate = None
        self.since = None
        self.armed = True
        self.left_filter.reset()
        self.right_filter.reset()


class GazeCursor:
    """Calibrated, dead-zoned and smoothed eye/head-to-screen mapping."""
    def __init__(self, smoothing: float = .32, deadzone: float = .02,
                 sensitivity: float = 2.2, gaze_weight: float = .10,
                 filter_mode: str = "ema", one_euro_min_cutoff: float = 1.0,
                 one_euro_beta: float = .04, one_euro_d_cutoff: float = 1.0) -> None:
        self.smoothing = max(.01, min(1., float(smoothing)))
        self.deadzone = max(0., float(deadzone))
        self.sensitivity = max(.1, float(sensitivity))
        self.gaze_weight = max(0., min(1., float(gaze_weight)))
        self.filter_mode: str | None = None
        self.one_euro_min_cutoff = max(.01, float(one_euro_min_cutoff))
        self.one_euro_beta = max(0., float(one_euro_beta))
        self.one_euro_d_cutoff = max(.01, float(one_euro_d_cutoff))
        self.center: tuple[float, float, float, float] | None = None
        self.x_filter: EMAFilter | OneEuroFilter
        self.y_filter: EMAFilter | OneEuroFilter
        self.set_filter_mode(filter_mode)

    def calibrate(self, features: FaceFeatures) -> None:
        """Set a new neutral gaze and head-pose center from the current frame."""
        self.center = (features.gaze_x, features.gaze_y, features.yaw, features.pitch)
        self.x_filter.reset(); self.y_filter.reset()

    def configure(self, smoothing: float | None = None, deadzone: float | None = None,
                  sensitivity: float | None = None) -> None:
        """Update cursor response live without discarding the calibrated center."""
        if smoothing is not None:
            self.smoothing = max(.03, min(.8, float(smoothing)))
            if self.filter_mode == "ema":
                self.x_filter.alpha = self.smoothing
                self.y_filter.alpha = self.smoothing
            else:
                # Lower EMA alpha means heavier smoothing, so map it to a
                # lower One Euro cutoff. Both filters retain the configured beta.
                fraction = (self.smoothing - .03) / (.8 - .03)
                cutoff = .35 + max(0., min(1., fraction)) * (2.5 - .35)
                self.one_euro_min_cutoff = cutoff
                self.x_filter.min_cutoff = cutoff
                self.y_filter.min_cutoff = cutoff
        if deadzone is not None:
            self.deadzone = max(0., min(.2, float(deadzone)))
        if sensitivity is not None:
            self.sensitivity = max(.2, min(4., float(sensitivity)))

    def set_filter_mode(self, mode: str, *, min_cutoff: float | None = None,
                        beta: float | None = None,
                        d_cutoff: float | None = None) -> None:
        """Switch smoothing algorithms while preserving the calibrated center."""
        normalized = "one_euro" if str(mode).casefold() == "one_euro" else "ema"
        if min_cutoff is not None:
            self.one_euro_min_cutoff = max(.01, float(min_cutoff))
        if beta is not None:
            self.one_euro_beta = max(0., float(beta))
        if d_cutoff is not None:
            self.one_euro_d_cutoff = max(.01, float(d_cutoff))
        if normalized == self.filter_mode:
            if normalized == "one_euro":
                self.x_filter.min_cutoff = self.one_euro_min_cutoff
                self.y_filter.min_cutoff = self.one_euro_min_cutoff
                self.x_filter.beta = self.one_euro_beta
                self.y_filter.beta = self.one_euro_beta
                self.x_filter.d_cutoff = self.one_euro_d_cutoff
                self.y_filter.d_cutoff = self.one_euro_d_cutoff
            return
        self.filter_mode = normalized
        if normalized == "one_euro":
            self.x_filter = OneEuroFilter(self.one_euro_min_cutoff, self.one_euro_beta,
                                          self.one_euro_d_cutoff)
            self.y_filter = OneEuroFilter(self.one_euro_min_cutoff, self.one_euro_beta,
                                          self.one_euro_d_cutoff)
        else:
            self.x_filter = EMAFilter(self.smoothing)
            self.y_filter = EMAFilter(self.smoothing)

    def map(self, features: FaceFeatures, now: float | None = None) -> tuple[float, float]:
        """Map gaze and head pose to normalized screen coordinates."""
        if self.center is None:
            self.calibrate(features)
        assert self.center is not None
        gx, gy, yaw0, pitch0 = self.center
        gaze_dx = features.gaze_x - gx
        gaze_dy = features.gaze_y - gy
        head_dx = (features.yaw - yaw0) * 2.5
        head_dy = (features.pitch - pitch0) * 2.2
        dx = self.gaze_weight * gaze_dx * 2.0 + (1 - self.gaze_weight) * head_dx
        dy = self.gaze_weight * gaze_dy * 1.4 + (1 - self.gaze_weight) * head_dy
        dx = 0. if abs(dx) < self.deadzone else dx - math.copysign(self.deadzone, dx)
        dy = 0. if abs(dy) < self.deadzone else dy - math.copysign(self.deadzone, dy)
        x = max(0., min(1., .5 + dx * self.sensitivity))
        y = max(0., min(1., .5 + dy * self.sensitivity))
        if self.filter_mode == "one_euro":
            return self.x_filter(x, timestamp=now), self.y_filter(y, timestamp=now)
        return self.x_filter(x), self.y_filter(y)


class HeadGestureRecognizer:
    """Debounce head tilts into controlled repeated scrolling commands."""

    def __init__(self, tilt_threshold: float = .24, hold_sec: float = .4,
                 cooldown_sec: float = .6, scroll_repeat_sec: float = .7,
                 roll_up_sign: int = 1) -> None:
        self.tilt_threshold = max(.05, float(tilt_threshold))
        self.hold_sec = max(.05, float(hold_sec))
        self.cooldown_sec = max(0., float(cooldown_sec))
        self.scroll_repeat_sec = max(.1, float(scroll_repeat_sec))
        self.roll_up_sign = 1 if int(roll_up_sign) >= 0 else -1
        self.pitch_center: float | None = None
        self.roll_center: float | None = None
        self._active: str | None = None
        self._since: float | None = None
        self._last_fire = -1e9
        self._last_repeat = -1e9
        self._fired = False

    def calibrate(self, features: FaceFeatures) -> None:
        """Record the relaxed pitch and roll pose as neutral."""
        self.pitch_center, self.roll_center = features.pitch, features.roll
        self.reset()

    def reset(self) -> None:
        """Re-arm gestures after returning to neutral or losing face tracking."""
        self._active = None
        self._since = None
        self._fired = False

    def update(self, features: FaceFeatures, now: float) -> str | None:
        """Return a repeated scroll event while the head is tilted past threshold."""
        if self.pitch_center is None or self.roll_center is None:
            self.calibrate(features)
            return None

        raw_delta = features.roll - self.roll_center
        wrapped_delta = math.atan2(math.sin(raw_delta), math.cos(raw_delta))
        roll_delta = wrapped_delta * self.roll_up_sign
        target: str | None = None
        if roll_delta <= -self.tilt_threshold:
            target = "HEAD_TILT_LEFT"
        elif roll_delta >= self.tilt_threshold:
            target = "HEAD_TILT_RIGHT"

        if target is None:
            # Hysteresis: return close to neutral before rearming the tilt.
            if self._active is not None and abs(roll_delta) < self.tilt_threshold * .65:
                self.reset()
            return None

        if target != self._active:
            self._active, self._since, self._fired = target, now, False
            self._last_repeat = -1e9
            return None
        assert self._since is not None
        held = now - self._since
        if held < self.hold_sec or now - self._last_fire < self.cooldown_sec:
            return None
        if now - self._last_repeat < self.scroll_repeat_sec:
            return None
        self._fired = True
        self._last_fire = self._last_repeat = now
        return target


def head_event_action(event: str | None) -> str | None:
    """Map head gesture events to safe controller action names."""
    return {
        "HEAD_TILT_LEFT": "scroll_up",
        "HEAD_TILT_RIGHT": "scroll_down",
        "EYE_WINK_LEFT": "click_right",
        "EYE_WINK_RIGHT": "click_right",
    }.get(event)


class MouthActionMapper:
    """Map mouth-trigger events to clicks, drag toggles, or a long action."""
    def __init__(self, enable_click: bool = True, enable_drag: bool = False,
                 long_action: str = "speak_card") -> None:
        self.enable_click = bool(enable_click)
        self.enable_drag = bool(enable_drag)
        self.long_action = str(long_action)
        self.dragging = False

    def map(self, event: str | None) -> str | None:
        """Return one controller action, toggling held-left-button state safely."""
        if event == "MOUTH_LONG_OPEN":
            return self.long_action if self.long_action.casefold() not in {"", "none", "disabled"} else None
        if event not in {"MOUTH_OPEN", "MOUTH_DRAG_TOGGLE"}:
            return None
        if event == "MOUTH_DRAG_TOGGLE" and self.enable_drag:
            self.dragging = not self.dragging
            return "mouse_up" if not self.dragging else "mouse_down"
        if event == "MOUTH_DRAG_TOGGLE": return None
        return "click_left" if self.enable_click else None

    def reset(self) -> str | None:
        """Release a drag if face tracking is lost."""
        if not self.dragging:
            return None
        self.dragging = False
        return "mouse_up"
