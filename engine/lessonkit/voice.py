"""Speaks the narration with Kokoro, a free voice model that runs on this computer.

Speech is made before the scene is drawn, so each beat lasts exactly as long as its sentence.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import wave
from pathlib import Path

from . import assets
from .languages import LANGUAGES
from .paths import RUNS
from .spec import SceneSpec

SPEED = 0.95
_lock = threading.Lock()
_speaker = None


def available() -> bool:
    return assets.ready("voice")


def narrate(spec: SceneSpec, language: str = "en") -> dict[str, dict]:
    """Return {beat id: {"file", "seconds"}}, or nothing if the voice is not installed."""
    if not available():
        return {}
    return {beat.id: _speak(beat.narration, language) for beat in spec.beats}


def _speak(text: str, language: str) -> dict:
    voice = LANGUAGES[language].voice
    if language == "en":
        voice = os.environ.get("LESSON_VOICE", voice)
    key = hashlib.sha256(json.dumps([text, voice, SPEED]).encode()).hexdigest()[:24]
    path = RUNS / "voice" / f"{key}.wav"
    if not path.exists():
        _record(text, voice, path, language)
    with wave.open(str(path)) as recording:
        seconds = recording.getnframes() / recording.getframerate()
    return {"file": str(path), "seconds": round(seconds, 3)}


def _record(text: str, voice: str, path: Path, language: str = "en") -> None:
    import numpy as np

    global _speaker
    with _lock:
        if _speaker is None:
            import onnxruntime
            from kokoro_onnx import Kokoro

            onnxruntime.set_default_logger_severity(3)  # It warns about every speed-up it skips.
            logging.getLogger("phonemizer").setLevel(logging.ERROR)

            _speaker = Kokoro(str(assets.VOICE_MODEL.path), str(assets.VOICE_STYLES.path))
        speech = "en-gb" if voice.startswith("b") else LANGUAGES[language].speech
        sounds = _speaker.tokenizer.phonemize(text, speech)
        # A foreign letter, such as x in Hindi, is wrapped in marks like (en) that would be read aloud.
        sounds = re.sub(r"\([a-z]{2,3}(?:-[a-z]+)?\)", "", sounds)
        samples, rate = _speaker.create(sounds, voice=voice, speed=SPEED, lang=speech, is_phonemes=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(f".{threading.get_ident()}.part")
    with wave.open(str(partial), "wb") as recording:
        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(rate)
        recording.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    partial.replace(path)
