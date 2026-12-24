"""The languages a lesson can be spoken and written in. Each needs a voice that says it properly."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    name: str  # in English, for prompts
    label: str  # in the language itself, for people
    speech: str  # the pronunciation rules to use
    voice: str
    script: str = ""  # a pattern for its letters, where they are not Latin


LANGUAGES = {
    "en": Language("English", "English", "en-us", "af_heart"),
    "hi": Language("Hindi", "हिन्दी", "hi", "hf_alpha", r"[\u0900-\u097F]"),
    "es": Language("Spanish", "Español", "es", "ef_dora"),
    "fr": Language("French", "Français", "fr-fr", "ff_siwis"),
    "it": Language("Italian", "Italiano", "it", "if_sara"),
    "pt": Language("Portuguese", "Português", "pt-br", "pf_dora"),
}


def written_in(text: str, language: str) -> bool:
    """False if the text is clearly in another script. Latin-script languages are not told apart."""
    script = LANGUAGES[language].script
    letters = sum(c.isalpha() for c in text)
    return not script or len(re.findall(script, text)) > letters / 2
