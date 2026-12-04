"""Resolve bundled resources separately from per-user writable data."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_directory() -> Path:
    """Return the source root or the folder containing the packaged executable."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def user_data_directory() -> Path:
    """Return a writable local folder for settings, logs and user-created data."""
    if getattr(sys, "frozen", False):
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "MoLoi"
    return resource_directory()
