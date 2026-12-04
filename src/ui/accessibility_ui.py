"""Small pure helpers for accessible operation-layer navigation."""
from __future__ import annotations

OPERATION_LAYERS = ("aac", "keyboard", "system")


def next_operation_layer(current: str) -> str:
    """Return the next communication, keyboard or computer layer."""
    try:
        index = OPERATION_LAYERS.index(current)
    except ValueError:
        index = -1
    return OPERATION_LAYERS[(index + 1) % len(OPERATION_LAYERS)]
