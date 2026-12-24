"""Speaks the narration with Kokoro, a free voice model that runs on this computer.

Speech is made before the scene is drawn, so each beat lasts exactly as long as its sentence.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import wave
from pathlib import Path

from . import assets
from .paths import RUNS
from .spec import SceneSpec

DEFAULT_VOICE = "af_heart"
SPEED = 0.95
_lock = threading.Lock()
_speaker = None


def available() -> bool:
    return assets.ready("voice")


def narrate(spec: SceneSpec) -> dict[str, dict]:
    """Return {beat id: {"file", "seconds"}}, or nothing if the voice is not installed."""
    if not available():
        return {}
    return {beat.id: _speak(beat.narration) for beat in spec.beats}


def _speak(text: str) -> dict:
    voice = os.environ.get("LESSON_VOICE", DEFAULT_VOICE)
    key = hashlib.sha256(json.dumps([text, voice, SPEED]).encode()).hexdigest()[:24]
    path = RUNS / "voice" / f"{key}.wav"
    if not path.exists():
        _record(text, voice, path)
    with wave.open(str(path)) as recording:
        seconds = recording.getnframes() / recording.getframerate()
    return {"file": str(path), "seconds": round(seconds, 3)}


def _record(text: str, voice: str, path: Path) -> None:
    import numpy as np

    global _speaker
    with _lock:
        if _speaker is None:
            import onnxruntime
            from kokoro_onnx import Kokoro

            onnxruntime.set_default_logger_severity(3)  # It warns about every speed-up it skips.
            logging.getLogger("phonemizer").setLevel(logging.ERROR)

            _speaker = Kokoro(str(assets.VOICE_MODEL.path), str(assets.VOICE_STYLES.path))
        language = "en-gb" if voice.startswith("b") else "en-us"
        samples, rate = _speaker.create(text, voice=voice, speed=SPEED, lang=language)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(f".{threading.get_ident()}.part")
    with wave.open(str(partial), "wb") as recording:
        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(rate)
        recording.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    partial.replace(path)
