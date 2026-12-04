"""Read accessible controls under the Windows pointer using local UI Automation."""
from __future__ import annotations

import ctypes
import os
import re
import threading
import time
from ctypes import wintypes
from functools import lru_cache
from typing import Any

from PySide6.QtCore import QObject, Signal


@lru_cache(maxsize=1)
def _user32() -> Any:
    """Load pointer/window APIs with pointer-sized signatures for 64-bit Windows."""
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    api.GetCursorPos.restype = wintypes.BOOL
    api.WindowFromPoint.argtypes = [wintypes.POINT]
    api.WindowFromPoint.restype = wintypes.HWND
    api.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    api.GetAncestor.restype = wintypes.HWND
    api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    api.GetWindowThreadProcessId.restype = wintypes.DWORD
    api.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    api.GetWindowTextLengthW.restype = ctypes.c_int
    api.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    api.GetWindowTextW.restype = ctypes.c_int
    return api


class _HoverSignals(QObject):
    announcement = Signal(str)
    candidate_changed = Signal(str)
    status = Signal(str)


class SystemHoverReader:
    """Poll the global pointer off the UI thread and announce stable UIA targets."""

    _ROLE_NAMES = {
        "ButtonControl": "Nút",
        "EditControl": "Ô nhập liệu",
        "CheckBoxControl": "Ô chọn",
        "RadioButtonControl": "Lựa chọn",
        "ComboBoxControl": "Danh sách lựa chọn",
        "TabItemControl": "Thẻ",
        "MenuItemControl": "Mục menu",
        "ListItemControl": "Mục danh sách",
        "HyperlinkControl": "Liên kết",
        "SliderControl": "Thanh điều chỉnh",
        "TextControl": "Văn bản",
        "WindowControl": "Cửa sổ",
    }

    def __init__(self, *, dwell_sec: float = .55, poll_sec: float = .30,
                 own_process_id: int | None = None) -> None:
        self.signals = _HoverSignals()
        self.dwell_sec = max(.2, float(dwell_sec))
        self.poll_sec = max(.15, float(poll_sec))
        self.own_process_id = own_process_id or os.getpid()
        self._enabled = threading.Event()
        self._closed = threading.Event()
        self._thread: threading.Thread | None = None

    def set_enabled(self, enabled: bool) -> None:
        """Enable or pause global hover announcements."""
        if enabled and not self._closed.is_set():
            self._enabled.set()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run, name="system-hover-reader", daemon=True)
                self._thread.start()
        else:
            self._enabled.clear()

    def close(self, timeout: float = .8) -> None:
        """Stop polling without holding up application shutdown."""
        self._enabled.clear()
        self._closed.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(max(0., timeout))

    @staticmethod
    def _cursor_position() -> tuple[int, int] | None:
        point = wintypes.POINT()
        if _user32().GetCursorPos(ctypes.byref(point)):
            return int(point.x), int(point.y)
        return None

    def _window_fallback(self, x: int, y: int) -> tuple[str, str] | None:
        """Read a containing window title when a UIA provider is unavailable."""
        user32 = _user32()
        hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
        if not hwnd:
            return None
        root = user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(root, ctypes.byref(process_id))
        if process_id.value == self.own_process_id:
            return None
        length = user32.GetWindowTextLengthW(root)
        if length <= 0:
            return "WindowControl", "Không đọc được tên cửa sổ dưới con trỏ"
        buffer = ctypes.create_unicode_buffer(min(length + 1, 512))
        user32.GetWindowTextW(root, buffer, len(buffer))
        title = self._clean(buffer.value)
        return ("WindowControl", title) if title else ("WindowControl", "Không đọc được tên cửa sổ dưới con trỏ")

    @staticmethod
    def _clean(value: Any, limit: int = 90) -> str:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"

    def _describe_at(self, automation: Any, x: int, y: int) -> tuple[str, str] | None:
        control = automation.ControlFromPoint(x, y)
        if control is None:
            return self._window_fallback(x, y)

        chain: list[Any] = []
        current = control
        for _ in range(9):
            if current is None:
                break
            chain.append(current)
            try:
                current = current.GetParentControl()
            except Exception:
                break

        try:
            if int(getattr(control, "ProcessId", 0) or 0) == self.own_process_id:
                return None  # The application's own Qt controls have local focus readout.
        except Exception:
            pass

        window_name = ""
        for item in reversed(chain):
            try:
                if item.ControlTypeName == "WindowControl" and item.Name:
                    window_name = self._clean(item.Name, 55)
                    break
            except Exception:
                continue

        target: tuple[str, str] | None = None
        ignored = {"PaneControl", "GroupControl", "CustomControl", "DocumentControl"}
        for item in chain:
            try:
                role = str(item.ControlTypeName or "")
                name = self._clean(item.Name)
            except Exception:
                continue
            if name and role not in ignored:
                target = role, name
                break

        if target is None and window_name:
            target = "UnknownControl", f"{window_name}. Không đọc được tên mục dưới con trỏ"
        if target is None:
            return self._window_fallback(x, y)

        role, name = target
        role_name = self._ROLE_NAMES.get(role, "Mục")
        if role == "WindowControl":
            text = f"Cửa sổ {name}"
        else:
            text = f"{role_name}: {name}"
            if window_name and name.casefold() not in window_name.casefold():
                text = f"{window_name}. {text}"
        return role, self._clean(text, 130)

    def _run(self) -> None:
        if os.name != "nt":
            self.signals.status.emit("Đọc tên ứng dụng ngoài cửa sổ chỉ hỗ trợ Windows")
            return

        try:
            import uiautomation as automation
        except Exception as exc:
            automation = None
            self.signals.status.emit(
                f"Thiếu UI Automation ({exc}); chỉ đọc được tên cửa sổ ứng dụng")

        candidate = ""
        candidate_since = 0.0
        announced = ""
        initializer = None
        try:
            if automation is not None:
                try:
                    initializer = automation.UIAutomationInitializerInThread()
                except Exception as exc:
                    automation = None
                    self.signals.status.emit(
                        f"UI Automation chưa sẵn sàng ({exc}); chỉ đọc được tên cửa sổ")
            try:
                while not self._closed.is_set():
                    if not self._enabled.wait(.1):
                        candidate = announced = ""
                        continue
                    position = self._cursor_position()
                    target = None
                    if position is not None:
                        try:
                            target = (self._describe_at(automation, *position)
                                      if automation is not None else
                                      self._window_fallback(*position))
                        except Exception:
                            target = self._window_fallback(*position)
                    key = f"{target[0]}:{target[1]}" if target else ""
                    now = time.monotonic()
                    if key != candidate:
                        candidate, candidate_since = key, now
                        announced = ""
                        self.signals.candidate_changed.emit(target[1] if target else "")
                    elif key and key != announced and now - candidate_since >= self.dwell_sec:
                        self.signals.announcement.emit(target[1])
                        announced = key
                    self._closed.wait(self.poll_sec)
            finally:
                if initializer is not None:
                    initializer.Uninitialize()
        except Exception as exc:
            self.signals.status.emit(f"Không đọc được tên mục dưới con trỏ: {exc}")
