import time
import numpy as np
import sounddevice as sd
from openwakeword.model import Model

SAMPLE_RATE = 16000
CHUNK_SIZE = 1280  # 80 ms chunks expected by openwakeword


def load_wake_model(model_names: list[str] | None = None) -> Model:
    """Load an openwakeword model (downloads pretrained models automatically if needed)."""
    if model_names:
        return Model(wakeword_models=model_names)
    return Model()


def listen_for_wake_word(
    threshold: float = 0.5,
    timeout_sec: float | None = 30.0,
    model_names: list[str] | None = None,
) -> str | None:
    """
    Listen to the microphone until a wake word exceeds `threshold` or `timeout_sec` expires.
    Returns the matched wake word label, or None if timed out.
    """
    oww = load_wake_model(model_names=model_names)
    start_time = time.monotonic()

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        blocksize=CHUNK_SIZE,
    ) as stream:
        while True:
            if timeout_sec is not None and (time.monotonic() - start_time) >= timeout_sec:
                return None

            audio_chunk, overflowed = stream.read(CHUNK_SIZE)
            if overflowed:
                continue

            pcm = np.asarray(audio_chunk, dtype=np.int16).reshape(-1)
            scores = oww.predict(pcm)

            for label, score in scores.items():
                if float(score) >= threshold:
                    oww.reset()
                    return label
