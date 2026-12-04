"""Local TTS using Piper's Python API, legacy CLI, or pyttsx3 fallback."""
from __future__ import annotations

import os
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any


class OfflineTTS:
    """Synthesize speech locally without network calls."""

    def __init__(self, executable: str = "", model: str = "", config: str = "", *,
                 piper_executable: str | None = None, piper_model: str | None = None,
                 piper_config: str | None = None) -> None:
        executable = piper_executable if piper_executable is not None else executable
        model = piper_model if piper_model is not None else model
        config = piper_config if piper_config is not None else config
        self.executable, self.model, self.config = executable, model, config
        self.engine: Any | None = None
        self.piper_voice: Any | None = None
        self.status = ""

        if model and os.path.isfile(model) and config and os.path.isfile(config):
            try:
                from piper import PiperVoice
                self.piper_voice = PiperVoice.load(model, config_path=config)
                self.status = "Piper tiếng Việt sẵn sàng · xử lý cục bộ"
                return
            except Exception as exc:
                self.status = f"Không nạp được model Piper: {exc}"

        if (executable and os.path.isfile(executable)
                and model and os.path.isfile(model)
                and config and os.path.isfile(config)):
            self.status = "Piper CLI sẵn sàng · xử lý cục bộ"
            return

        try:
            import pyttsx3
            self.engine = pyttsx3.init(driverName="sapi5") if os.name == "nt" else pyttsx3.init()
            self.engine.setProperty("volume", 1.0)
            voices = self.engine.getProperty("voices") or []
            vietnamese = next((voice for voice in voices
                               if "vietnam" in str(getattr(voice, "name", "")).casefold()
                               or "vi-vn" in str(getattr(voice, "languages", "")).casefold()), None)
            if vietnamese is not None:
                self.engine.setProperty("voice", vietnamese.id)
                self.status = f"pyttsx3 sẵn sàng · giọng {vietnamese.name}"
            elif os.name == "nt":
                names = ", ".join(str(getattr(voice, "name", "")) for voice in voices) or "không có voice SAPI"
                self.status = f"pyttsx3 sẵn sàng · Windows chưa có giọng tiếng Việt ({names})"
            else:
                self.status = "pyttsx3 sẵn sàng (giọng hệ thống)"
        except Exception as exc:
            suffix = f" · {self.status}" if self.status else ""
            self.status = f"Chưa có TTS offline: cài piper-tts + model hoặc pyttsx3 ({exc}){suffix}"

    @staticmethod
    def _play_wav(wave_path: str) -> None:
        """Play a synthesized WAV using a local Windows or sounddevice backend."""
        if os.name == "nt":
            import winsound
            winsound.PlaySound(wave_path, winsound.SND_FILENAME)
            return
        import sounddevice as sd
        import soundfile as sf
        audio, sample_rate = sf.read(wave_path)
        sd.play(audio, sample_rate)
        sd.wait()

    @staticmethod
    def _pad_wav_tail(wave_path: str, seconds: float = 0.45) -> None:
        """Append silence so the audio device can drain the final phoneme cleanly."""
        with wave.open(wave_path, "rb") as source:
            params = source.getparams()
            audio = source.readframes(source.getnframes())
        rate, width, channels = params.framerate, params.sampwidth, params.nchannels
        frame_count = max(1, round(rate * seconds))
        silence = bytes(frame_count * width * channels)
        # wave.Wave_write has no append mode: rewrite the closed, complete WAV
        # with its original PCM frames followed by a short zero-filled tail.
        with wave.open(wave_path, "wb") as output:
            output.setparams(params)
            output.writeframes(audio + silence)

    def _speak_piper_api(self, text: str) -> bool:
        if self.piper_voice is None:
            return False
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as output:
            wave_path = output.name
        try:
            with wave.open(wave_path, "wb") as wav_file:
                self.piper_voice.synthesize_wav(text, wav_file)
            # Piper's generated WAV can end on a non-zero sample with no trailing
            # silence. Add a short drain interval to prevent Windows audio output
            # from clipping the last syllable.
            self._pad_wav_tail(wave_path)
            self._play_wav(wave_path)
            return True
        finally:
            try:
                os.unlink(wave_path)
            except OSError:
                pass

    def _speak_piper_cli(self, text: str) -> bool:
        if not (self.executable and os.path.isfile(self.executable)
                and self.model and os.path.isfile(self.model)
                and self.config and os.path.isfile(self.config)):
            return False
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as output:
            wave_path = output.name
        try:
            subprocess.run(
                [self.executable, "--model", self.model, "--config", self.config,
                 "--output_file", wave_path],
                input=text, encoding="utf-8", stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, check=True, timeout=60,
                cwd=str(Path(self.executable).resolve().parent),
            )
            self._pad_wav_tail(wave_path)
            self._play_wav(wave_path)
            return True
        finally:
            try:
                os.unlink(wave_path)
            except OSError:
                pass

    def speak(self, text: str) -> bool:
        """Speak text locally and preserve failures for the UI status line."""
        try:
            if getattr(self, "piper_voice", None) is not None:
                return self._speak_piper_api(text)
            if self._speak_piper_cli(text):
                return True
            if self.engine is not None:
                self.engine.say(text)
                self.engine.runAndWait()
                return True
        except Exception as exc:
            self.status = f"Lỗi TTS: {exc}"
        return False
