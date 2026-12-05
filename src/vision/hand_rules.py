"""Geometry-only hand gesture recognition with temporal debounce."""
from __future__ import annotations
import math, time
from collections import deque
from typing import Sequence

def _dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((float(a[i])-float(b[i]))**2 for i in range(3)))

def _angle(a: Sequence[float], b: Sequence[float], c: Sequence[float]) -> float:
    """Joint angle at b in degrees."""
    u=[a[i]-b[i] for i in range(3)]; v=[c[i]-b[i] for i in range(3)]
    den=math.sqrt(sum(x*x for x in u)*sum(x*x for x in v))
    return math.degrees(math.acos(max(-1,min(1,sum(u[i]*v[i] for i in range(3))/den)))) if den else 0

class HandGestureRecognizer:
    """Recognize common gestures from the 21-point MediaPipe hand layout."""
    TIPS=(4,8,12,16,20); PIPS=(3,6,10,14,18)
    def __init__(self, hold_sec: float=.7, stable_frames: int=4, extension_ratio: float=1.12, thumb_ratio: float=.48) -> None:
        self.hold_sec, self.stable_frames=hold_sec,stable_frames; self._candidate=None; self._since=0.0; self._history=deque(maxlen=stable_frames)
        self.extension_ratio,self.thumb_ratio=extension_ratio,thumb_ratio
        self.raw_gesture="UNKNOWN";self.stable_gesture=None;self.finger_states={"thumb":False,"index":False,"middle":False,"ring":False,"pinky":False};self.hold_progress=0.0

    def analyze_fingers(self, p: Sequence[Sequence[float]]) -> dict[str, bool]:
        """Return extended/folded states using normalized palm-relative distances."""
        if len(p)<21:return {k:False for k in ("thumb","index","middle","ring","pinky")}
        wrist=p[0];palm=max(_dist(p[0],p[9]),1e-6)
        other=[_dist(p[t],wrist)>_dist(p[q],wrist)*self.extension_ratio and _angle(p[q-1],p[q],p[t])>145 for t,q in zip(self.TIPS[1:],self.PIPS[1:])]
        thumb=_dist(p[4],p[5])>self.thumb_ratio*palm
        return dict(zip(("thumb","index","middle","ring","pinky"),[thumb,*other]))

    def classify(self, p: Sequence[Sequence[float]], states: dict[str, bool] | None = None) -> str:
        if len(p)<21: return "UNKNOWN"
        wrist=p[0]; palm=max(_dist(p[0],p[9]),1e-6)
        states = states if states is not None else self.analyze_fingers(p)
        thumb=states["thumb"];ext=[states[k] for k in ("index","middle","ring","pinky")]
        fingers=[thumb]+ext
        # Single-finger curls are distinct commands; the remaining long fingers stay extended.
        if not states["index"] and states["middle"] and states["ring"] and states["pinky"]:
            return "INDEX_CURL"
        if states["index"] and not states["middle"] and states["ring"] and states["pinky"]:
            return "MIDDLE_CURL"
        # Scrolling postures tolerate a relaxed or partially extended thumb.
        if ext == [True, False, False, False]:
            return "POINT_INDEX"
        if ext == [True, True, False, False]:
            return "VICTORY"
        if states["index"] and states["middle"] and states["ring"] and not states["pinky"] and not thumb:
            return "THREE_FINGERS"
        # Pinch has thumb/index tips together while the remaining three fingers stay extended.
        if _dist(p[4],p[8]) < .30*palm and all(states[k] for k in ("middle","ring","pinky")):
            return "PINCH"
        if not thumb and all(ext):
            return "THUMB_CURL"
        # Closed hand is the common case where all fingertip-to-wrist distances
        # are short; use the palm scale to avoid relying on noisy joint angles.
        if all(_dist(p[t], wrist) < .75 * palm for t in self.TIPS) and _dist(p[4], p[5]) < .5 * palm:
            return "FIST"
        if all(fingers): return "OPEN_PALM"
        # A raised thumb with all long fingers folded is read before generic fist.
        if p[4][1] < p[3][1] and not any(ext): return "THUMB_UP"
        if not any(fingers): return "FIST"
        return "OTHER"

    def update(self, points: Sequence[Sequence[float]] | None, now: float | None=None) -> str | None:
        """Emit gesture only after stable frames and configured hold duration."""
        t=now if now is not None else time.monotonic()
        if points is None:
            self._history.clear();self._candidate=None;self.stable_gesture=None;self.hold_progress=0.;self.raw_gesture="UNKNOWN"
            self.finger_states={k:False for k in self.finger_states};return None
        self.finger_states=self.analyze_fingers(points)
        self.raw_gesture=self.classify(points, self.finger_states);self._history.append(self.raw_gesture)
        if len(self._history)<self.stable_frames or len(set(self._history))!=1:
            self.hold_progress=0.;self.stable_gesture=None;return None
        if self.raw_gesture!=self._candidate:self._candidate,self._since=self.raw_gesture,t
        self.hold_progress=min(1.,max(0.,(t-self._since)/max(self.hold_sec,1e-6)))
        self.stable_gesture=self.raw_gesture if self.hold_progress>=1. else None
        return self.stable_gesture
