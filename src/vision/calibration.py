"""Robust local calibration for geometric hand landmarks."""
from __future__ import annotations
import statistics
from typing import Sequence


def derive_hand_calibration(finger_ratios:Sequence[float],finger_lengths:Sequence[float],defaults:dict|None=None)->dict[str,float]:
    """Estimate a palm-relative finger extension threshold from clean open-hand frames."""
    config=defaults or {}
    ratios=[float(value) for value in finger_ratios if 0.2<float(value)<4.0]
    lengths=[float(value) for value in finger_lengths if 0.05<float(value)<5.0]
    extension=max(1.03,min(1.6,statistics.median(ratios)*.88)) if ratios else float(config.get("extension_ratio",1.12))
    reference=float(statistics.median(lengths)) if lengths else float(config.get("finger_length_ref",0.0))
    return {"extension_ratio":extension,"finger_length_ref":reference}
