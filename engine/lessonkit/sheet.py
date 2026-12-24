"""Puts a scene's keyframes on one image, for a quick look by a person or a vision model."""

from __future__ import annotations

from pathlib import Path

from PIL import Image


def contact_sheet(keyframes: Path, columns: int = 2, width: int = 854) -> Path:
    frames = [Image.open(p) for p in sorted(keyframes.glob("*.png"))]
    height = round(frames[0].height * width / frames[0].width)
    rows = -(-len(frames) // columns)
    sheet = Image.new("RGB", (columns * width + (columns - 1) * 8, rows * height + (rows - 1) * 8), "#666")
    for i, frame in enumerate(frames):
        sheet.paste(frame.resize((width, height)), (i % columns * (width + 8), i // columns * (height + 8)))
    path = keyframes.parent / "sheet.png"
    sheet.save(path)
    return path
