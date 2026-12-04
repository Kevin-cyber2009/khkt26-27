"""Optional asynchronous Vosk streaming recognition; never uses network services."""
from __future__ import annotations

import json
import os
import queue
import threading
import time
from typing import Callable

import numpy as np


class OfflineSTT:
    """Load the local model off the UI thread and stream audio on workers."""

    def __init__(self, model_dir: str, input_device: int | None = None) -> None:
        self.model_dir = model_dir
        self.input_device = input_device
        self.status = "Chưa bật"
        self._audio = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._q: queue.Queue[bytes] = queue.Queue(maxsize=12)
        self._callback: Callable[[str], None] | None = None
        self._suspended = threading.Event()
        self._resume_after = 0.0
        self._lock = threading.RLock()
        self._want_listen = False
        self._voice_rms_threshold = .008
        self._last_voice_at = time.monotonic()
        self._last_voice_status_at = -1e9
        if not os.path.isdir(model_dir):
            self.status = f"Thiếu thư mục model Vosk: {model_dir}"
            return
        self.status = "Đang nạp model Vosk cục bộ"
        self._loader = threading.Thread(target=self._load_model, name="vosk-model-load", daemon=True)
        self._loader.start()

    def _load_model(self) -> None:
        try:
            from vosk import KaldiRecognizer, Model
            model = Model(self.model_dir)
        except Exception as exc:
            self.status = f"Vosk không khả dụng: {exc}"
            return
        with self._lock:
            self._model, self._Recognizer = model, KaldiRecognizer
            self.status = "Vosk sẵn sàng (cần micro)"
            should_listen = self._want_listen
        if should_listen:
            self._open_stream()

    def start(self, callback: Callable[[str], None] | None = None) -> None:
        with self._lock:
            self._callback = callback
            self._want_listen = True
            ready = hasattr(self, "_model")
            loading = hasattr(self, "_loader") and self._loader.is_alive()
        if not ready:
            if loading:
                self.status = "Đang nạp model Vosk · micro sẽ bật ngay sau đó"
            return
        self._open_stream()

    def _open_stream(self) -> None:
        with self._lock:
            if self._audio is not None or not self._want_listen or not hasattr(self, "_model"):
                return
        try:
            import sounddevice as sd
            stream = sd.RawInputStream(samplerate=16000, blocksize=8000, dtype="int16",
                                       channels=1, callback=self._audio_callback,
                                       device=self.input_device)
            stream.start()
            with self._lock:
                if not self._want_listen:
                    stream.stop(); stream.close()
                    return
                self._audio = stream
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, name="vosk-recognition", daemon=True)
                self._thread.start()
                self.status = "Micro đang nghe ngoại tuyến"
        except Exception as exc:
            self.status = f"Micro không khả dụng: {exc}"

    def _run(self) -> None:
        recognizer = self._Recognizer(self._model, 16000)
        while not self._stop.is_set():
            try:
                data = self._q.get(timeout=.2)
            except queue.Empty:
                continue
            if self._suspended.is_set() or time.monotonic() < self._resume_after:
                if not self._suspended.is_set():
                    try: recognizer.Reset()
                    except Exception: pass
                continue
            samples = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
            now = time.monotonic()
            if rms >= self._voice_rms_threshold:
                self._last_voice_at = now
            elif now - self._last_voice_at >= 5.0 and now - self._last_voice_status_at >= 5.0:
                self.status = "Vosk đang nghe · chưa phát hiện tiếng nói rõ; kiểm tra micro và nói gần hơn"
                self._last_voice_status_at = now
            if recognizer.AcceptWaveform(data):
                transcript = json.loads(recognizer.Result()).get("text", "")
                with self._lock:
                    callback = self._callback
                if transcript and callback and not self._stop.is_set() and not self._suspended.is_set():
                    callback(transcript)
                    self.status = "Vosk đã nhận được câu nói · đang nghe ngoại tuyến"
                elif now - self._last_voice_at < 2.0:
                    self.status = "Vosk chưa hiểu câu vừa nói · thử nói ngắn và rõ hơn"

    def _audio_callback(self, indata: bytes, frames: int, timing: object, status: object) -> None:
        """Drop TTS echo and bound queued audio when recognition falls behind."""
        if self._suspended.is_set():
            return
        try:
            self._q.put_nowait(bytes(indata))
        except queue.Full:
            try: self._q.get_nowait()
            except queue.Empty: pass
            try: self._q.put_nowait(bytes(indata))
            except queue.Full: pass

    def set_suspended(self, suspended: bool, cooldown_sec: float = 0.0) -> None:
        """Ignore TTS audio and discard buffered speech through the echo tail."""
        self._resume_after = time.monotonic() + max(0.0, cooldown_sec)
        if suspended:
            self._suspended.set()
        else:
            self._suspended.clear()
        while True:
            try: self._q.get_nowait()
            except queue.Empty: break

    def stop(self) -> None:
        with self._lock:
            self._want_listen = False
            self._stop.set()
            stream, self._audio = self._audio, None
            thread = self._thread
        if stream:
            try: stream.stop(); stream.close()
            except Exception: pass
        if thread and thread is not threading.current_thread():
            thread.join(timeout=.5)
        while True:
            try: self._q.get_nowait()
            except queue.Empty: break
        if hasattr(self, "_model"):
            self.status = "Vosk sẵn sàng · micro đã tắt"
