"""Small shared guards for mutually exclusive input channels."""
from __future__ import annotations

from typing import Any


def channel_accepts(active_channel: str, source_channel: str, *,
                    paused: bool = False, stopped: bool = False) -> bool:
    """Allow a command only from the selected, running input channel."""
    return active_channel == source_channel and not paused and not stopped


def release_transient_inputs(controller: Any, mouth_mapper: Any | None = None) -> bool:
    """Release held mouse input and reset face-trigger state during transitions."""
    if mouth_mapper is not None:
        mouth_mapper.reset()
    was_held = bool(getattr(controller, "_mouse_held", False))
    if was_held:
        controller.mouse_up(force=True)
    return was_held
