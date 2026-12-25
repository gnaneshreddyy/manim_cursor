"""Reads a learner's PDF, slides, Word file or notes, and picks the pages a lesson should come from."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

MAX_BYTES = 25 * 1024 * 1024
MAX_UNPACKED = 80 * 1024 * 1024
MAX_PAGES = 1000
BUDGET = 40_000  # Characters sent to the model at once, about 15 pages.
PART = 3000  # Files without pages are cut into parts of about this many characters.
KINDS = {".pdf": "page", ".pptx": "slide", ".docx": "part", ".txt": "part", ".md": "part"}


class DocumentError(ValueError):
    """The learner can fix this, so the message is written for them."""


def read(name: str, data: bytes) -> dict:
    """{"id", "name", "unit", "pages"}, where pages holds the text of each page."""
    kind = Path(name).suffix.lower()
    if kind not in KINDS:
        raise DocumentError(f"This file type is not supported. Use {', '.join(KINDS)}.")
    if len(data) > MAX_BYTES:
        raise DocumentError(f"This file is over {MAX_BYTES >> 20} MB.")
    try:
        pages = {".pdf": _pdf, ".pptx": _slides, ".docx": _word}.get(kind, _plain)(data)
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError("This file could not be read. It may be damaged or locked.") from error
    pages = [re.sub(r"[ \t]+", " ", p.replace("\x00", "")).strip() for p in pages]
    if sum(map(len, pages)) < 20:
        raise DocumentError("No text was found. Scanned pages and photos cannot be read yet.")
    if len(pages) > MAX_PAGES:
        raise DocumentError(f"This file has over {MAX_PAGES} pages. Upload the chapter you need.")
    return {"id": hashlib.sha256(data).hexdigest()[:16], "name": Path(name).name[:120], "unit": KINDS[kind], "pages": pages}


def _pdf(data: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise DocumentError("This PDF has a password. Save a copy without one and upload that.")
    if len(reader.pages) > MAX_PAGES:
        raise DocumentError(f"This file has over {MAX_PAGES} pages. Upload the chapter you need.")
    return [page.extract_text() or "" for page in reader.pages]


def _plain(data: bytes) -> list[str]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    return _parts(text.splitlines())


def _word(data: bytes) -> list[str]:
    with _unpack(data) as archive:
        return _parts(_paragraphs(archive.read("word/document.xml")))


def _slides(data: bytes) -> list[str]:
    with _unpack(data) as archive:
        found = (re.fullmatch(r"ppt/slides/slide(\d+)\.xml", n) for n in archive.namelist())
        numbered = sorted((int(m[1]), m[0]) for m in found if m)
        return ["\n".join(_paragraphs(archive.read(name))) for _, name in numbered]


def _unpack(data: bytes) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(io.BytesIO(data))
    if sum(i.file_size for i in archive.infolist() if i.filename.endswith(".xml")) > MAX_UNPACKED:
        raise DocumentError("This file unpacks to far more than its size, so it was not opened.")
    return archive


def _paragraphs(xml: bytes) -> list[str]:
    """Text by paragraph, including equations. Word and PowerPoint both call these p and t."""
    if b"<!DOCTYPE" in xml[:2000]:
        raise DocumentError("This file could not be read.")
    lines = []
    for node in ElementTree.fromstring(xml).iter():
        if node.tag.endswith("}p"):
            lines.append("".join(t.text or "" for t in node.iter() if t.tag.endswith("}t")))
    return [line for line in lines if line.strip()]


def _parts(lines: list[str]) -> list[str]:
    parts = [""]
    for line in lines:
        for start in range(0, max(len(line), 1), PART):
            if len(parts[-1]) >= PART:
                parts.append("")
            parts[-1] += line[start : start + PART] + "\n"
    return parts


def numbers_from(text: str, count: int) -> list[int]:
    """"3-5, 8" becomes [3, 4, 5, 8]."""
    chosen: set[int] = set()
    for piece in filter(None, re.split(r"[,\s]+", re.sub(r"\s*[-–]\s*", "-", text.strip()))):
        match = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", piece)
        first, last = (int(match[1]), int(match[2] or match[1])) if match else (0, 0)
        if not 1 <= first <= last <= count:
            raise DocumentError(f"{piece!r} is not in this file. Use numbers from 1 to {count}, such as 3-5, 8.")
        chosen.update(range(first, last + 1))
    return sorted(chosen)


def choose(document: dict, topic: str, wanted: str = "") -> list[int]:
    """The pages to teach from: those asked for, all of a short file, or the ones that match the topic."""
    pages, unit = document["pages"], document["unit"]
    if wanted.strip():
        chosen = numbers_from(wanted, len(pages))
        if not any(pages[n - 1] for n in chosen):
            raise DocumentError(f"There is no text on those {unit}s.")
        if sum(len(pages[n - 1]) for n in chosen) > BUDGET:
            raise DocumentError(f"That is too much for one lesson. Choose fewer {unit}s, about 15 at most.")
        return chosen
    if sum(map(len, pages)) <= BUDGET:
        return [n for n, text in enumerate(pages, 1) if text]
    words = set(_words(topic))
    counts = [Counter(_words(text)) for text in pages]
    rarity = {w: math.log(1 + len(pages) / (1 + sum(w in c for c in counts))) for w in words}
    scores = [sum(rarity[w] * c[w] / (c[w] + 1.5) for w in words) for c in counts]
    if not any(scores):
        raise DocumentError(f"This file is long. Say which {unit}s to use, or name a topic that appears in it.")
    chosen, used = [], 0
    for n in sorted(range(1, len(pages) + 1), key=lambda n: -scores[n - 1]):
        if scores[n - 1] <= 0 or used + len(pages[n - 1]) > BUDGET / 2:
            break
        chosen.append(n)
        used += len(pages[n - 1])
    return sorted(chosen) or [max(range(1, len(pages) + 1), key=lambda n: scores[n - 1])]


_COMMON = set("the a an of to in on is are was and or for with how what why does do from this that it its by as at be".split())


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[^\W\d_]{2,}", text.lower()) if w not in _COMMON]


def excerpt(document: dict, numbers: list[int]) -> str:
    """Chosen pages as they are shown to the model."""
    return "\n\n".join(f"[{document['unit']} {n}]\n{document['pages'][n - 1][:BUDGET]}" for n in numbers)


class Shelf:
    """Keeps the text of uploaded files. The files themselves are not stored."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def add(self, name: str, data: bytes) -> dict:
        document = read(name, data)
        self._folder.mkdir(parents=True, exist_ok=True)
        (self._folder / f"{document['id']}.json").write_text(json.dumps(document), encoding="utf-8")
        return document

    def get(self, document_id: str) -> dict:
        path = self._folder / f"{document_id}.json"
        if not re.fullmatch(r"[0-9a-f]{16}", document_id) or not path.exists():
            raise DocumentError("That file is no longer here. Please upload it again.")
        return json.loads(path.read_text(encoding="utf-8"))
