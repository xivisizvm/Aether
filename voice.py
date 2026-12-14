import os
import tempfile
import wave
import numpy as np
import pyttsx3
import sounddevice as sd
from faster_whisper import WhisperModel

_WHISPER_MODEL: WhisperModel | None = None


def _get_whisper_model(model_size: str = "base") -> WhisperModel:
    """Lazy-load and cache the Whisper model so we don't reload on every turn."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        try:
            _WHISPER_MODEL = WhisperModel(model_size, device="cuda", compute_type="float16")
        except Exception:
            _WHISPER_MODEL = WhisperModel(model_size, device="cpu", compute_type="int8")
    return _WHISPER_MODEL


def record_audio(duration_sec: float = 5.0, sample_rate: int = 16000) -> str:
    """Record audio from the default microphone and save to a temporary WAV file."""
    num_samples = int(duration_sec * sample_rate)
    audio = sd.rec(num_samples, samplerate=sample_rate, channels=1, dtype="int16")
    sd.wait()

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    tmp_path = tmp.name
    tmp.close()

    with wave.open(tmp_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(np.asarray(audio, dtype="int16").tobytes())

    return tmp_path


def transcribe_audio(audio_path: str, model_size: str = "base") -> str:
    """Transcribe a WAV/audio file into text using faster-whisper."""
    if not audio_path or not os.path.exists(audio_path):
        return ""
    model = _get_whisper_model(model_size)
    segments, _ = model.transcribe(audio_path, beam_size=5)
    text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
    return text.strip()


def speak_text(text: str, rate: int = 180) -> None:
    """Speak text aloud offline using pyttsx3."""
    if not text or not text.strip():
        return
    clean_text = text.replace("*", "").replace("#", "").replace("`", "").strip()
    engine = pyttsx3.init()
    engine.setProperty("rate", rate)
    engine.say(clean_text)
    engine.runAndWait()
    engine.stop()
