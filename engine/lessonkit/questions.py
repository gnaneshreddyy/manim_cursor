"""Decides when two questions are the same one, without asking a model.

It is careful on purpose. Showing the wrong lesson is worse than making one again, so only wording
that cannot change the meaning is ignored: capitals, punctuation, "please", "what is", "a" and "the".
The order of the words counts, and so do numbers, signs and symbols.
"""

from __future__ import annotations

import re
import unicodedata

_OPENING = re.compile(
    r"^(?:please|hi|hello|(?:can|could|would) you|[iI] want to (?:know|learn|understand|see)"
    r"|help me (?:to )?(?:understand|see|learn)|explain(?: to me)?|teach me|show me|tell me|describe|define|about"
    r"|what(?: is| are)?)\s+"
)
_VERBS = {"is", "are", "do", "does"}
_NOTHING = _VERBS | {"the", "an", "to", "please"}
_SAME = str.maketrans({"\u2212": "-", "\u00d7": "*", "\u00b7": "*", "\u00f7": "/", "\u2019": "'", "\u00b2": "^2", "\u00b3": "^3"})
_SYMBOLS = set("-*/^%()\u00b0")


def same_as(question: str) -> str:
    """A key that is equal for questions that ask the same thing."""
    text = unicodedata.normalize("NFC", question).translate(_SAME)
    text = re.sub(r"[\u2013\u2014](?=\d)", "-", text)
    text = re.sub(r"(?i)\b(what|how|that|it)'s\b", r"\1 is", text).replace("'", "")
    text = re.sub(r"(?<=[^\W\d_]{2})-(?=[^\W\d_]{2})", " ", text)  # right-angled is right angled; x-1 is not x 1.
    # A single letter may be a symbol, and g is not G.
    text = " ".join(w if len(w) == 1 else w.casefold() for w in _words(text))
    text = re.sub(r"\b(do|does|can|should) (?:[iI]|you|we|one)\b", r"\1", text)
    while (shorter := _OPENING.sub("", text)) != text:
        text = shorter
    words = text.split()
    kept = [w for i, w in enumerate(words) if not _says_nothing(words, i)]
    return " ".join(kept or words)


def _says_nothing(words: list[str], i: int) -> bool:
    if words[i] in ("a", "A"):  # A word before a word, but maybe acceleration before anything else.
        return i + 1 < len(words) and len(words[i + 1]) > 1 and words[i + 1].isalpha()
    # "Is torque a vector" asks something else than "torque vector".
    return words[i] in _NOTHING and (i > 0 or words[i] not in _VERBS)


def _words(text: str) -> list[str]:
    """Words, numbers and mathematical symbols, in any script."""
    marked = []
    for i, char in enumerate(text):
        kind = unicodedata.category(char)
        between_digits = char in ".," and text[i - 1 : i].isdigit() and text[i + 1 : i + 2].isdigit()
        factorial = char == "!" and re.search(r"(?:\d|(?<!\w)\w|\))$", text[:i])
        if kind[0] in "LMN" or between_digits:
            marked.append(char)
        elif kind == "Sm" or char in _SYMBOLS or factorial:
            marked.append(f" {char} ")
        else:
            marked.append(" ")
    return "".join(marked).split()
