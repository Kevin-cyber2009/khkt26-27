"""Optional local Whisper transcription with microphone VAD and worker threads."""
from __future__ import annotations

import os
import queue
import inspect
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np


def _whisper_model_label(folder_name: str) -> str:
    """Create a short Vietnamese label from a local model folder name."""
    name = Path(folder_name).name
    normalized = name.casefold().replace("_", "-")
    for size in ("tiny", "base", "small", "medium", "large"):
        if f"-{size}" in f"-{normalized}":
            family = "PhoWhisper" if "phowhisper" in normalized else "Whisper"
            language = "tiếng Việt" if family == "PhoWhisper" else "đa ngôn ngữ"
            return f"{family} {size} · {language}"
    if "phowhisper" in normalized:
        return f"PhoWhisper · {name}"
    return f"Whisper · {name}"


def discover_whisper_models(
    models_root: Path, configured_dir: str | None = None,
) -> list[tuple[str, str]]:
    """Find local CTranslate2 Whisper models and retain a configured custom path.

    Discovered paths are project-relative (for example ``models/folder``), while
    a configured path is preserved as written if it is not already discovered.
    A model is recognized only when both required CTranslate2 files exist.
    """
    root = Path(models_root).expanduser()
    discovered: list[tuple[str, str, str]] = []
    known: set[str] = set()
    if root.is_dir():
        for folder in root.iterdir():
            if not folder.is_dir():
                continue
            if not (folder / "model.bin").is_file() or not (folder / "config.json").is_file():
                continue
            resolved = str(folder.resolve())
            known.add(resolved.casefold())
            relative = (Path(root.name) / folder.name).as_posix()
            discovered.append((_whisper_model_label(folder.name), relative, folder.name))

    discovered.sort(key=lambda item: (
        0 if "phowhisper" in item[2].casefold() else 1,
        item[2].casefold(),
        item[1].casefold(),
    ))

    configured = str(configured_dir).strip() if configured_dir is not None else ""
    if configured:
        configured_path = Path(configured).expanduser()
        if configured_path.is_absolute():
            configured_resolved = str(configured_path.resolve())
        else:
            # Accept both project-relative ``models/name`` and root-relative ``name``.
            candidates = ((root.parent / configured_path).resolve(),
                          (root / configured_path).resolve())
            configured_resolved = next(
                (str(candidate) for candidate in candidates
                 if str(candidate).casefold() in known),
                str(candidates[0]),
            )
        if configured_resolved.casefold() not in known:
            discovered.append((_whisper_model_label(configured_path.name), configured,
                               configured_path.name))
    return [(label, path) for label, path, _name in discovered]


class OfflineWhisperSTT:
    """Transcribe completed Vietnamese utterances using a local faster-whisper model."""

    SAMPLE_RATE = 16000
    BLOCK_SIZE = 1600  # 0.1 s blocks preserve word onsets for local VAD.

    def __init__(self, model_dir: str, config: dict | None = None) -> None:
        self.model_dir = os.path.abspath(os.path.expanduser(model_dir))
        self.config = config or {}
        self.status = "Whisper: đang kiểm tra model cục bộ"
        self._callback: Callable[[str], None] | None = None
        self._audio = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._suspended = threading.Event()
        self._resume_after = 0.0
        self._want_listen = False
        self._lock = threading.RLock()
        self._q: queue.Queue[bytes] = queue.Queue(maxsize=80)
        self._speech_threshold = float(self.config.get("vad_rms_threshold", 0.012))
        self._noise_multiplier = float(self.config.get("vad_noise_multiplier", 2.8))
        self._onset_blocks = max(2, int(self.config.get("vad_onset_blocks", 3)))
        self._min_voiced_sec = float(self.config.get("min_voiced_sec", 0.55))
        self._noise_floor = float(self.config.get("vad_initial_noise_floor", 0.003))
        self._warmup_sec = float(self.config.get("vad_warmup_sec", 1.0))
        self._silence_sec = float(self.config.get("vad_silence_sec", 0.65))
        self._min_utterance_sec = float(self.config.get("min_utterance_sec", 0.35))
        self._max_utterance_sec = float(self.config.get("max_utterance_sec", 12.0))
        self._last_voice_at = time.monotonic()
        self._last_voice_status_at = -1e9
        self._quiet_status_interval = max(2.0, float(self.config.get("vad_status_interval_sec", 5.0)))
        # A short, neutral vocabulary hint helps Whisper with this app's local commands.
        # Keep it configurable so it can be adapted to a user's names and phrases.
        self._initial_prompt = str(self.config.get("initial_prompt", "")).strip()
        self._hotwords = str(self.config.get("hotwords", "")).strip()
        if not os.path.isdir(self.model_dir):
            self.status = f"Thiếu model Whisper cục bộ: {self.model_dir}"
            return
        self.status = "Đang nạp Whisper cục bộ · không tải mạng"
        self._loader = threading.Thread(target=self._load_model, name="whisper-model-load", daemon=True)
        self._loader.start()

    def _load_model(self) -> None:
        try:
            from faster_whisper import WhisperModel
            # local_files_only prevents the library from fetching a model from the network.
            model = WhisperModel(
                self.model_dir,
                device=str(self.config.get("device", "cpu")),
                compute_type=str(self.config.get("compute_type", "int8")),
                local_files_only=True,
                cpu_threads=max(1, int(self.config.get("cpu_threads", 4))),
            )
        except Exception as exc:
            self.status = f"Whisper chưa sẵn sàng: {exc}"
            return
        with self._lock:
            self._model = model
            try:
                self._supports_hotwords = "hotwords" in inspect.signature(model.transcribe).parameters
            except (TypeError, ValueError):
                self._supports_hotwords = False
            self.status = "Whisper sẵn sàng · model chạy tại máy"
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
                self.status = "Đang nạp Whisper · micro sẽ bật ngay sau đó"
            return
        self._open_stream()

    def _open_stream(self) -> None:
        with self._lock:
            if self._audio is not None or not self._want_listen or not hasattr(self, "_model"):
                return
        try:
            import sounddevice as sd
            stream = sd.RawInputStream(
                samplerate=self.SAMPLE_RATE, blocksize=self.BLOCK_SIZE,
                dtype="int16", channels=1, callback=self._audio_callback,
                device=self.config.get("input_device"),
            )
            stream.start()
            with self._lock:
                if not self._want_listen:
                    stream.stop(); stream.close()
                    return
                self._audio = stream
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, name="whisper-recognition", daemon=True)
                self._thread.start()
                self.status = "Whisper đang đo tiếng nền · chờ một giây"
        except Exception as exc:
            self.status = f"Micro không khả dụng: {exc}"

    def _audio_callback(self, indata: bytes, _frames: int, _timing: object, _status: object) -> None:
        if self._suspended.is_set():
            return
        try:
            self._q.put_nowait(bytes(indata))
        except queue.Full:
            try: self._q.get_nowait()
            except queue.Empty: pass
            try: self._q.put_nowait(bytes(indata))
            except queue.Full: pass

    def _run(self) -> None:
        utterance: list[np.ndarray] = []
        preroll: deque[np.ndarray] = deque(maxlen=5)
        onset: list[np.ndarray] = []
        silence_blocks = 0
        speech_started = False
        silence_limit = max(1, round(self._silence_sec * self.SAMPLE_RATE / self.BLOCK_SIZE))
        max_samples = int(self._max_utterance_sec * self.SAMPLE_RATE)
        min_samples = int(self._min_utterance_sec * self.SAMPLE_RATE)
        min_voiced_blocks = max(1, round(self._min_voiced_sec * self.SAMPLE_RATE / self.BLOCK_SIZE))
        voiced_blocks = 0
        warmup_blocks = max(0, round(self._warmup_sec * self.SAMPLE_RATE / self.BLOCK_SIZE))
        warmup_levels: list[float] = []
        while not self._stop.is_set():
            try:
                raw = self._q.get(timeout=.2)
            except queue.Empty:
                continue
            if self._suspended.is_set() or time.monotonic() < self._resume_after:
                utterance.clear(); onset.clear(); speech_started = False
                silence_blocks = 0; voiced_blocks = 0
                continue
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
            if len(warmup_levels) < warmup_blocks:
                warmup_levels.append(rms)
                preroll.append(samples)
                if len(warmup_levels) == warmup_blocks:
                    # Estimate room noise at startup, capped so it cannot suppress speech.
                    self._noise_floor = min(float(np.median(warmup_levels)), .018)
                    self.status = "Whisper đang nghe ngoại tuyến"
                continue
            # Adaptive gate follows room noise but stays capped so quiet speech is
            # still detectable in a noisy room or with a low-gain laptop microphone.
            threshold = max(
                self._speech_threshold,
                min(self._noise_floor * self._noise_multiplier,
                    float(self.config.get("vad_max_rms_threshold", .025))),
            )
            is_voice = rms >= threshold
            if is_voice:
                self._last_voice_at = time.monotonic()
            if not speech_started:
                if is_voice:
                    onset.append(samples)
                    if len(onset) >= self._onset_blocks:
                        speech_started = True
                        voiced_blocks = len(onset)
                        utterance = list(preroll) + onset
                        onset.clear()
                        silence_blocks = 0
                        self.status = "Whisper đang nghe câu nói · chờ bạn nói xong"
                else:
                    onset.clear()
                    # Track only non-speech frames so steady room noise raises the gate.
                    self._noise_floor = .96 * self._noise_floor + .04 * min(rms, .018)
                    preroll.append(samples)
                    now = time.monotonic()
                    if now - self._last_voice_at >= self._quiet_status_interval and now - self._last_voice_status_at >= self._quiet_status_interval:
                        self.status = "Micro đang nghe · chưa phát hiện tiếng nói rõ; kiểm tra micro và nói gần hơn"
                        self._last_voice_status_at = now
            else:
                utterance.append(samples)
                if is_voice:
                    voiced_blocks += 1
                    silence_blocks = 0
                else:
                    silence_blocks += 1
            count = sum(part.size for part in utterance)
            if speech_started and (silence_blocks >= silence_limit or count >= max_samples):
                if count >= min_samples and voiced_blocks >= min_voiced_blocks:
                    audio = self._prepare_for_decoder(np.concatenate(utterance))
                    try:
                        decode_args = {
                            "language": "vi",
                            "beam_size": int(self.config.get("beam_size", 5)),
                            "best_of": int(self.config.get("best_of", 5)),
                            "temperature": float(self.config.get("temperature", 0.0)),
                            "initial_prompt": self._initial_prompt or None,
                            # This class already segments speech with its adaptive VAD.
                            # A second VAD pass can trim quiet Vietnamese word endings.
                            "vad_filter": bool(self.config.get("decoder_vad_filter", False)),
                            "vad_parameters": {
                                "min_silence_duration_ms": int(self.config.get("vad_min_silence_ms", 300)),
                                "speech_pad_ms": int(self.config.get("vad_speech_pad_ms", 200)),
                            },
                            "condition_on_previous_text": False,
                            "without_timestamps": True,
                            "no_speech_threshold": float(self.config.get("decoder_no_speech_threshold", .6)),
                            "log_prob_threshold": float(self.config.get("decoder_log_prob_threshold", -1.0)),
                            "compression_ratio_threshold": float(self.config.get("decoder_compression_threshold", 2.4)),
                        }
                        if self._supports_hotwords and self._hotwords:
                            decode_args["hotwords"] = self._hotwords
                        segments, _info = self._model.transcribe(audio, **decode_args)
                        # Whisper can invent common phrases over silence/noise. Discard
                        # segments with weak decoder confidence or high no-speech scores.
                        accepted: list[str] = []
                        rejected_no_speech = 0
                        rejected_confidence = 0
                        max_no_speech = float(self.config.get("max_no_speech_prob", .55))
                        min_logprob = float(self.config.get("min_avg_logprob", -1.0))
                        max_compression = float(self.config.get("max_compression_ratio", 2.4))
                        for segment in segments:
                            if float(getattr(segment, "no_speech_prob", 0.0)) > max_no_speech:
                                rejected_no_speech += 1
                                continue
                            if float(getattr(segment, "avg_logprob", 0.0)) < min_logprob:
                                rejected_confidence += 1
                                continue
                            if float(getattr(segment, "compression_ratio", 0.0)) > max_compression:
                                rejected_confidence += 1
                                continue
                            phrase = str(getattr(segment, "text", "")).strip()
                            if phrase:
                                accepted.append(phrase)
                        text = " ".join(accepted).strip()
                        with self._lock:
                            callback = self._callback
                        if (text and callback and not self._stop.is_set()
                                and not self._suspended.is_set()
                                and time.monotonic() >= self._resume_after):
                            callback(text)
                            self.status = "Whisper đã nhận được câu nói · đang nghe ngoại tuyến"
                        elif rejected_no_speech or rejected_confidence:
                            reason = "âm thanh giống tiếng nền" if rejected_no_speech and not rejected_confidence else "độ tin cậy thấp hoặc câu bị lặp"
                            self.status = f"Whisper bỏ qua kết quả · {reason}; hãy nói lại rõ hơn"
                        else:
                            self.status = "Whisper chưa tách được từ · hãy nói rõ và chờ một nhịp"
                    except Exception as exc:
                        self.status = f"Lỗi nhận dạng Whisper: {exc}"
                else:
                    self.status = "Đã bỏ qua âm thanh quá ngắn hoặc quá yếu · nói gần micro và đủ câu"
                utterance.clear(); onset.clear(); speech_started = False
                silence_blocks = 0; voiced_blocks = 0

    def _reduce_noise(self, audio: np.ndarray) -> np.ndarray:
        """Remove DC and safely lift quiet speech without chopping consonants."""
        output = audio.astype(np.float32, copy=True)
        if output.size == 0:
            return output
        output -= float(np.mean(output))
        peak = float(np.max(np.abs(output)))
        if peak >= .005 and peak < .85:
            output *= min(6.0, .85 / peak)
        if bool(self.config.get("vad_noise_gate_enabled", False)):
            floor = max(0.0, float(self.config.get("vad_noise_gate_rms", .004)))
            gate = min(self._speech_threshold * .8,
                       max(floor, self._noise_floor * float(
                           self.config.get("vad_noise_gate_multiplier", 1.6))))
            attenuation = max(0.0, min(1.0, float(
                self.config.get("vad_noise_attenuation", .25))))
            block = self.BLOCK_SIZE
            for start in range(0, output.size, block):
                chunk = output[start:start + block]
                rms = float(np.sqrt(np.mean(chunk * chunk))) if chunk.size else 0.0
                if rms < gate:
                    chunk *= attenuation
        return np.clip(output, -1.0, 1.0)

    def _prepare_for_decoder(self, audio: np.ndarray) -> np.ndarray:
        """Condition a completed clip with a gentle high-pass and silence padding."""
        cleaned = self._reduce_noise(audio)
        if cleaned.size >= self.SAMPLE_RATE // 4:
            spectrum = np.fft.rfft(cleaned)
            frequencies = np.fft.rfftfreq(cleaned.size, d=1.0 / self.SAMPLE_RATE)
            # Fade in from 55 to 95 Hz; this suppresses rumble without a hard cutoff.
            taper = np.clip((frequencies - 55.0) / (95.0 - 55.0), 0.0, 1.0)
            cleaned = np.fft.irfft(spectrum * taper, n=cleaned.size).astype(np.float32)

        peak = float(np.max(np.abs(cleaned))) if cleaned.size else 0.0
        if 0.005 <= peak < 0.85:
            cleaned *= min(6.0, 0.85 / peak)
        cleaned = np.clip(cleaned, -1.0, 1.0).astype(np.float32, copy=False)
        padding = int(0.25 * self.SAMPLE_RATE)
        silence = np.zeros(padding, dtype=np.float32)
        return np.concatenate((silence, cleaned, silence)).astype(np.float32, copy=False)

    def set_suspended(self, suspended: bool, cooldown_sec: float = 0.0) -> None:
        """Discard speech while TTS is playing and during its acoustic tail."""
        self._resume_after = time.monotonic() + max(0.0, cooldown_sec)
        if suspended: self._suspended.set()
        else: self._suspended.clear()
        self._drain()

    def _drain(self) -> None:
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
            thread.join(timeout=.7)
        self._drain()
        if hasattr(self, "_model"):
            self.status = "Whisper sẵn sàng · micro đã tắt"
