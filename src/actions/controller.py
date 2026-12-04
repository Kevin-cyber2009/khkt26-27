"""Safe local system input controller with dry-run, pause and emergency states."""
from __future__ import annotations
import ctypes
import logging
import os
import struct
import time
from functools import lru_cache
from typing import Callable, Any

logger = logging.getLogger(__name__)

DWORD = ctypes.c_uint32
WORD = ctypes.c_uint16
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32),
                ("mouseData", DWORD), ("dwFlags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [("type", DWORD), ("union", INPUT_UNION)]


def utf16_code_units(text: str) -> tuple[int, ...]:
    """Return KEYEVENTF_UNICODE scan-code units, including surrogate pairs."""
    return tuple(unit[0] for unit in struct.iter_unpack("<H", text.encode("utf-16-le")))


@lru_cache(maxsize=1)
def _user32() -> Any:
    """Load user32 once with pointer-sized Win32 signatures."""
    if os.name != "nt":
        raise OSError("Win32 input is available only on Windows")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = ctypes.c_uint
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.SetForegroundWindow.argtypes = (ctypes.c_void_p,)
    user32.SetForegroundWindow.restype = ctypes.c_int32
    user32.GetWindowThreadProcessId.argtypes = (ctypes.c_void_p, ctypes.POINTER(DWORD))
    user32.GetWindowThreadProcessId.restype = DWORD
    return user32

class ActionController:
    """Route pointer, mouse and keyboard actions; live input is opt-in only."""
    def __init__(self,dry_run:bool=True,live_cursor:bool=False,on_phrase:Callable[[str],None]|None=None,move_duration_sec:float=0.0)->None:
        self.dry_run=True if dry_run else False;self.live_cursor=False if dry_run else live_cursor
        self.paused=False;self.stopped=False;self.on_phrase=on_phrase;self.virtual_cursor=(.5,.5)
        self.last_action="Sẵn sàng";self._mouse_held=False;self.backend_status="Chưa kiểm tra"
        self.move_duration_sec=max(0.,float(move_duration_sec))
        self._target_window=None

    @property
    def live(self)->bool:return self.live_cursor and not self.dry_run and not self.stopped and not self.paused

    def _backend(self)->Any|None:
        try:
            import pyautogui
            self.backend_status="pyautogui sẵn sàng";return pyautogui
        except Exception as exc:
            self.backend_status=f"Thiếu pyautogui trong Python đang chạy ({exc}); cài bằng python -m pip install pyautogui"
            return None

    def capture_external_foreground(self)->None:
        """Remember the foreground window owned by another process for virtual typing."""
        if os.name!="nt":return
        try:
            user32=_user32();hwnd=user32.GetForegroundWindow();pid=DWORD()
            user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if hwnd and pid.value!=os.getpid():self._target_window=hwnd
        except Exception:pass

    def clear_external_foreground(self)->None:
        """Forget the prior app before opening a new configured target."""
        self._target_window=None

    def _restore_target(self)->None:
        if os.name=="nt" and self._target_window:
            try:
                _user32().SetForegroundWindow(self._target_window)
            except Exception:pass

    def set_live(self,enabled:bool)->bool:
        """Enable actual input only when the local backend imports successfully."""
        if enabled and self._backend() is None:
            self.emergency_stop();self.last_action=self.backend_status;return False
        if not enabled and self._mouse_held:self.mouse_up(force=True)
        self.live_cursor=bool(enabled);self.dry_run=not enabled;self.stopped=False;self.paused=False
        self.last_action="Điều khiển thật bật" if enabled else "DRY-RUN bật";logger.warning(self.last_action);return True

    def pause(self)->None:
        """Block all input and release a held mouse button."""
        self.paused=True
        if self._mouse_held:self.mouse_up(force=True)
        self.last_action="PAUSED · thao tác bị khóa";logger.warning(self.last_action)

    def resume(self)->None:
        if not self.stopped:self.paused=False;self.last_action="Đã tiếp tục"

    def emergency_stop(self)->None:
        if self._mouse_held:self.mouse_up(force=True)
        self.stopped=True;self.live_cursor=False;self.dry_run=True;self.paused=True
        self.last_action="DỪNG KHẨN CẤP · DRY-RUN";logger.warning(self.last_action)

    def _perform(self,name:str,*args:Any,force:bool=False,**kwargs:Any)->bool:
        if self.stopped or (self.paused and not force):return False
        if not self.live:
            self.last_action=f"{name} ảo {args}";logger.info(self.last_action);return True
        backend=self._backend()
        if backend is None:
            self.emergency_stop();self.last_action=self.backend_status;return False
        try:
            getattr(backend,name)(*args,**kwargs,_pause=False)
            self.last_action=f"{name} thật";logger.info(self.last_action);return True
        except Exception as exc:
            self.emergency_stop();self.last_action=f"Lỗi {name}: {exc} · chuyển DRY-RUN";logger.exception(self.last_action);return False

    def move_pointer(self,x:float,y:float)->None:
        if self.stopped or self.paused:return
        self.virtual_cursor=(max(0.,min(1.,x)),max(0.,min(1.,y)))
        if self.live:
            backend=self._backend()
            if backend is None:self.emergency_stop();self.last_action=self.backend_status;return
            try:
                width,height=backend.size()
                # PyAutoGUI's fail-safe remains enabled. Keep coordinates inside
                # the valid desktop area so a landmark at the frame edge cannot
                # target the fail-safe corner (0, 0).
                px=max(1,min(width-2,round(self.virtual_cursor[0]*(width-1))))
                py=max(1,min(height-2,round(self.virtual_cursor[1]*(height-1))))
                duration = self.move_duration_sec if self.move_duration_sec > 0 else 0.0
                backend.moveTo(px,py,duration=duration,_pause=False)
                self.last_action="Di chuyển con trỏ thật"
            except Exception as exc:self.emergency_stop();self.last_action=f"Lỗi di chuyển chuột: {exc} · chuyển DRY-RUN"
        else:self.last_action=f"Con trỏ ảo {self.virtual_cursor}"

    def click_left(self)->bool:return self._perform("click",button="left")
    def click_right(self)->bool:return self._perform("click",button="right")
    def double_click(self)->bool:return self._perform("doubleClick",button="left")
    def scroll_up(self,amount:int=3)->bool:return self._perform("scroll",int(abs(amount)))
    def scroll_down(self,amount:int=3)->bool:return self._perform("scroll",-int(abs(amount)))

    def mouse_down(self,button:str="left")->bool:
        result=self._perform("mouseDown",button=button)
        if result:self._mouse_held=True
        return result

    def mouse_up(self,button:str="left",force:bool=False)->bool:
        if not self._mouse_held and not force:return True
        if self.stopped and not force:return False
        # On emergency/pause release through backend if possible; best effort, never crash.
        if self.live_cursor and not self.dry_run:
            backend=self._backend()
            if backend is not None:
                try:backend.mouseUp(button=button,_pause=False)
                except Exception:pass
        self._mouse_held=False;self.last_action="Nhả chuột";return True

    def press_key(self,key:str)->bool:
        if self.live:self._restore_target()
        return self._perform("press",key)
    def hotkey(self,*keys:str)->bool:
        if self.live:self._restore_target()
        return self._perform("hotkey",*keys)

    def type_text(self,text:str)->bool:
        """Type Unicode using Windows SendInput; use pyautogui for ASCII elsewhere."""
        if self.stopped or self.paused:return False
        if not self.live:
            self.last_action=f"Gõ ảo {text!r}";logger.info(self.last_action);return True
        try:
            self._restore_target()
            if os.name=="nt":
                user32 = _user32()
                for code_unit in utf16_code_units(text):
                    down = INPUT(type=1, ki=KEYBDINPUT(0, code_unit, 0x0004, 0, 0))
                    up = INPUT(type=1, ki=KEYBDINPUT(0, code_unit, 0x0004 | 0x0002, 0, 0))
                    if (user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT)) != 1
                            or user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT)) != 1):
                        raise ctypes.WinError(ctypes.get_last_error())
            else:
                if not text.isascii():raise RuntimeError("Gõ ký tự Unicode cần Windows hoặc backend nhập liệu hỗ trợ")
                self._perform("write",text)
            self.last_action=f"Đã gõ {len(text)} ký tự";logger.info(self.last_action);return True
        except Exception as exc:
            self.emergency_stop();self.last_action=f"Lỗi gõ phím: {exc} · chuyển DRY-RUN";return False

    def activate_phrase(self,phrase:str)->float:
        start=time.perf_counter()
        if self.stopped:return 0.0
        self.last_action=f"Câu: {phrase}";logger.info(self.last_action)
        if self.on_phrase:self.on_phrase(phrase)
        return (time.perf_counter()-start)*1000
