"""Single-worker local speech queue so TTS never blocks the UI event loop."""
from __future__ import annotations

import queue
import threading
import os
from collections.abc import Callable
from typing import Any


class SpeechWorker:
    """Create and run a local TTS backend on one dedicated worker thread."""

    def __init__(self, factory: Callable[[], Any], max_pending: int = 4,
                 on_activity: Callable[[bool], None] | None = None) -> None:
        self._factory = factory
        self._on_activity = on_activity
        self._queue: queue.Queue[str | None] = queue.Queue(maxsize=max(1, max_pending))
        self._lock = threading.Lock()
        self._backend: Any | None = None
        self._status = "Đang khởi tạo giọng đọc ngoại tuyến"
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="local-tts", daemon=True)
        self._thread.start()

    @property
    def status(self) -> str:
        with self._lock:
            if self._status.startswith(("Lỗi phát giọng đọc", "Chưa có giọng đọc", "Đã gửi giọng đọc")):
                return self._status
            return str(getattr(self._backend, "status", self._status))

    def speak(self, text: str, replace: bool = False) -> bool:
        """Queue speech without waiting for the audio device or synthesizer."""
        utterance = str(text).strip()
        if not utterance or self._closed:
            return False
        if replace:
            while True:
                try:
                    self._queue.get_nowait();self._queue.task_done()
                except queue.Empty:
                    break
        try:
            self._queue.put_nowait(utterance)
        except queue.Full:
            # Keep recent status announcements instead of building a stale backlog.
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(utterance)
            except queue.Full:
                return False
        return True

    def _run(self) -> None:
        com_initialized = False
        if os.name == "nt":
            try:
                # SAPI5 is COM-based. Initialize COM on the same worker that
                # creates and uses the pyttsx3 engine.
                import ctypes
                result = ctypes.windll.ole32.CoInitialize(None)
                com_initialized = result in (0, 1)  # S_OK or S_FALSE
            except Exception as exc:
                with self._lock:
                    self._status = f"Chưa khởi tạo được SAPI5: {exc}"

        try:
            try:
                backend = self._factory()
                with self._lock:
                    self._backend = backend
                    self._status = str(getattr(backend, "status", "TTS sẵn sàng"))
            except Exception as exc:
                with self._lock:
                    self._status = f"Chưa có giọng đọc ngoại tuyến: {exc}"
                backend = None
            while True:
                item = self._queue.get()
                try:
                    if item is None:
                        return
                    if backend is None:
                        continue
                    if self._on_activity:
                        self._on_activity(True)
                    try:
                        result = backend.speak(item)
                        backend_status = str(getattr(backend, "status", "TTS sẵn sàng"))
                        with self._lock:
                            self._status = (f"Đã gửi giọng đọc · {backend_status}" if result is not False else
                                            f"Lỗi phát giọng đọc: {backend_status}")
                    except Exception as exc:
                        with self._lock:
                            self._status = f"Lỗi phát giọng đọc: {exc}"
                    finally:
                        if self._on_activity:
                            try:
                                self._on_activity(False)
                            except Exception:
                                pass
                finally:
                    self._queue.task_done()
        finally:
            if com_initialized:
                try:
                    import ctypes
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def close(self, timeout: float = 1.5) -> None:
        """Request a clean worker exit without hanging application shutdown."""
        if self._closed:
            return
        self._closed = True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(None)
            except queue.Full:
                pass
        self._thread.join(max(0.0, timeout))
