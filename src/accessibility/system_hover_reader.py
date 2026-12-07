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
    focus_announcement = Signal(str)
    status = Signal(str)
    current_announcement = Signal(str)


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
        "ImageControl": "Biểu tượng",
        "CustomControl": "Mục",
        "GroupControl": "Nhóm",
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
        self._read_once = threading.Event()
        self._closed = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_target_identity: tuple[Any, ...] = ()

    def set_enabled(self, enabled: bool) -> None:
        """Enable or pause global hover announcements."""
        if enabled and not self._closed.is_set():
            self._enabled.set()
        else:
            self._enabled.clear()
        if (enabled or self._read_once.is_set()) and not self._closed.is_set():
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._run, name="system-hover-reader", daemon=True)
                self._thread.start()

    def read_current_once(self) -> None:
        """Read the control beneath the pointer once, even when hover mode is off."""
        if self._closed.is_set():
            return
        self._read_once.set()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(
                target=self._run, name="system-hover-reader", daemon=True)
            self._thread.start()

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

    @classmethod
    def _control_label(cls, item: Any) -> str:
        """Return a control's accessible name, help text, or legacy name."""
        for attribute in ("Name", "HelpText"):
            try:
                value = getattr(item, attribute, "")
            except Exception:
                value = ""
            label = cls._clean(value)
            if label:
                return label
        try:
            return cls._clean(getattr(item.GetLegacyIAccessiblePattern(), "Name", ""))
        except Exception:
            return ""

    @classmethod
    def _control_value(cls, item: Any) -> str:
        """Return safe text from a non-password edit or combo control."""
        role = str(getattr(item, "ControlTypeName", "") or "")
        if role not in {"EditControl", "ComboBoxControl"} or bool(getattr(item, "IsPassword", False)):
            return ""
        try:
            value = getattr(item.GetValuePattern(), "Value", "")
        except Exception:
            value = ""
        if not value:
            try:
                value = getattr(item.GetLegacyIAccessiblePattern(), "Value", "")
            except Exception:
                value = ""
        return cls._clean(value, 80)

    @staticmethod
    def _bounds(item: Any) -> tuple[int, int, int, int]:
        try:
            rect = item.BoundingRectangle
            return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        except Exception:
            return 0, 0, 0, 0

    def _describe_control(self, item: Any, window_name: str = "") -> tuple[str, str] | None:
        """Format one named UIA control, including searchable field contents."""
        self._last_target_identity = ()
        role = str(getattr(item, "ControlTypeName", "") or "")
        allowed = {"ButtonControl", "ListItemControl", "MenuItemControl", "TabItemControl",
                   "HyperlinkControl", "EditControl", "ImageControl", "CustomControl",
                   "GroupControl", "ComboBoxControl", "CheckBoxControl", "RadioButtonControl",
                   "SliderControl", "TextControl", "TreeItemControl"}
        if role not in allowed:
            return None
        left, top, right, bottom = self._bounds(item)
        if role in {"CustomControl", "GroupControl"} and right-left > 600 and bottom-top > 250:
            return None
        name = self._control_label(item)
        if not name and role != "EditControl":
            return None
        value = self._control_value(item)
        if role == "EditControl":
            label = f": {name}" if name else ""
            description = (f"Ô nhập liệu{label}, nội dung: {value}" if value else
                           f"Ô nhập liệu{label}, đang trống")
        elif role == "ComboBoxControl" and value:
            description = f"Danh sách: {name}, nội dung: {value}"
        else:
            description = f"{self._ROLE_NAMES.get(role, 'Mục')}: {name}"
        if window_name and name.casefold() not in window_name.casefold():
            description = f"{window_name}. {description}"
        self._last_target_identity = (role, name.casefold(), value.casefold(), left//8, top//8)
        return role, self._clean(description, 160)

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
        self._last_target_identity = ()
        for item in chain:
            try:
                role = str(item.ControlTypeName or "")
            except Exception:
                continue
            target = self._describe_control(item, window_name)
            if target is not None:
                break

        if target is None and window_name:
            target = "UnknownControl", f"{window_name}. Không đọc được tên mục dưới con trỏ"
        if target is None:
            return self._window_fallback(x, y)

        return target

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
        focused_identity: tuple[Any, ...] = ()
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
                    one_shot = self._read_once.is_set()
                    if not self._enabled.is_set() and not one_shot:
                        candidate = announced = ""
                        self._closed.wait(.05)
                        continue
                    position = self._cursor_position()
                    target = None
                    target_identity: tuple[Any, ...] = ()
                    if position is not None:
                        try:
                            target = (self._describe_at(automation, *position)
                                      if automation is not None else
                                      self._window_fallback(*position))
                            target_identity = self._last_target_identity or (target or ())
                        except Exception:
                            target = self._window_fallback(*position)
                    key = repr(target_identity) if target else ""
                    now = time.monotonic()
                    if one_shot:
                        self._read_once.clear()
                        self.signals.current_announcement.emit(
                            target[1] if target else
                            "Không đọc được mục dưới con trỏ hiện tại")
                        candidate, candidate_since, announced = key, now, key
                    if key != candidate:
                        candidate, candidate_since = key, now
                        announced = ""
                        self.signals.candidate_changed.emit(target[1] if target else "")
                    elif key and key != announced and now - candidate_since >= self.dwell_sec:
                        self.signals.announcement.emit(target[1])
                        announced = key
                    if automation is not None:
                        focused = None
                        try:
                            focused = automation.GetFocusedControl()
                        except Exception:
                            pass
                        next_focus_identity: tuple[Any, ...] = ()
                        focused_description = None
                        try:
                            if (focused is not None and
                                    int(getattr(focused, "ProcessId", 0) or 0) != self.own_process_id):
                                focused_description = self._describe_control(focused)
                                next_focus_identity = self._last_target_identity
                        except Exception:
                            focused_description = None
                        if (next_focus_identity and next_focus_identity != focused_identity
                                and focused_description):
                            self.signals.focus_announcement.emit(focused_description[1])
                        focused_identity = next_focus_identity
                    self._closed.wait(self.poll_sec if self._enabled.is_set() else .05)
            finally:
                if initializer is not None:
                    initializer.Uninitialize()
        except Exception as exc:
            self.signals.status.emit(f"Không đọc được tên mục dưới con trỏ: {exc}")
