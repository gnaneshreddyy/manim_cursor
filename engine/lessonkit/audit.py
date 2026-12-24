"""Finds layout faults from object geometry, without looking at pixels.

Manim knows where every object is, so overlaps, clipped objects and tiny text
can be found exactly. A fault counts if it is there when the picture is at
rest, or if it lasts long enough mid-animation for a viewer to notice.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from manim import DecimalNumber, Mobject, Text, Typst, VMobject, config

SAFE_MARGIN = 0.12
MIN_FONT_SIZE = 20
NOTICEABLE_SECONDS = 0.6
SAMPLE_EVERY = 0.1
MAX_WORDS_ON_SCREEN = 45
_TEXT_TYPES = (Typst, Text, DecimalNumber)
_TOUCH = 0.03  # Text boxes may share this much, since letters rarely fill their box.
_CLEARANCE = 0.05  # Lines must stay this far away from text.


@dataclass(frozen=True)
class Fault:
    code: str
    message: str
    objects: tuple[str, ...]


@dataclass
class _Item:
    name: str
    mob: Mobject
    order: tuple[float, int]  # Manim draws every part by depth, then by when it was added.
    box: tuple[float, float, float, float]  # left, bottom, right, top


def _visible(mob: VMobject) -> bool:
    stroke = mob.get_stroke_width() > 0 and mob.get_stroke_opacity() > 0.05
    return bool(stroke or mob.get_fill_opacity() > 0.05)


def _text_visible(mob: Mobject) -> bool:
    return any(len(m.points) and _visible(m) for m in mob.get_family())


def _box(mob: Mobject) -> tuple[float, float, float, float]:
    points = np.concatenate([m.points for m in mob.get_family() if len(m.points)])
    low, high = points.min(axis=0), points.max(axis=0)
    return float(low[0]), float(low[1]), float(high[0]), float(high[1])


def outline(mob: VMobject, spacing: float = 0.06) -> np.ndarray:
    """Points along a shape's drawn path, close enough to catch any crossing."""
    curves = mob.points[: len(mob.points) // 4 * 4].reshape(-1, 4, 3)
    samples = []
    for p0, p1, p2, p3 in curves:
        length = np.linalg.norm(p1 - p0) + np.linalg.norm(p2 - p1) + np.linalg.norm(p3 - p2)
        t = np.linspace(0, 1, int(np.clip(length / spacing, 1, 300)) + 1)[:, None]
        samples.append(
            (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t**2 * p2 + t**3 * p3
        )
    return np.concatenate(samples) if samples else np.empty((0, 3))


def _describe(mob: Mobject, names: dict[int, str]) -> str:
    if id(mob) in names:
        return names[id(mob)]
    source = getattr(mob, "source_text", None)
    if source is None and isinstance(mob, DecimalNumber):
        source = f"{mob.number:g}"
    return f'{type(mob).__name__} "{source}"' if source else type(mob).__name__


def _collect(mobjects: list[Mobject], names: dict[int, str]) -> tuple[list[_Item], list[_Item]]:
    texts: list[_Item] = []
    shapes: list[_Item] = []
    counter = 0

    def visit(mob: Mobject, owner: str | None) -> None:
        nonlocal counter
        counter += 1
        owner = names.get(id(mob), owner)
        if isinstance(mob, _TEXT_TYPES):
            if _text_visible(mob):
                own = _describe(mob, names)
                name = own if owner in (None, own) else f"{owner} ({own})"
                texts.append(_Item(name, mob, (mob.z_index, counter), _box(mob)))
            return
        if isinstance(mob, VMobject) and len(mob.points) and _visible(mob):
            shapes.append(_Item(owner or type(mob).__name__, mob, (mob.z_index, counter), _box(mob)))
        for child in mob.submobjects:
            visit(child, owner)

    for mob in mobjects:
        visit(mob, None)
    return texts, shapes


def _overlap(a: _Item, b: _Item) -> bool:
    return (
        min(a.box[2], b.box[2]) - max(a.box[0], b.box[0]) > _TOUCH
        and min(a.box[3], b.box[3]) - max(a.box[1], b.box[1]) > _TOUCH
    )


def _crosses(shape: _Item, text: _Item) -> bool:
    left, bottom, right, top = text.box
    left, bottom, right, top = left - _CLEARANCE, bottom - _CLEARANCE, right + _CLEARANCE, top + _CLEARANCE
    if shape.box[0] > right or shape.box[2] < left or shape.box[1] > top or shape.box[3] < bottom:
        return False
    points = outline(shape.mob)
    x, y = points[:, 0], points[:, 1]
    return bool(((x > left) & (x < right) & (y > bottom) & (y < top)).any())


def _covers(shape: _Item, text: _Item) -> bool:
    """True when an opaque shape drawn later sits over the middle of the text."""
    if shape.order < text.order or shape.mob.get_fill_opacity() < 0.6:
        return False
    x, y = (text.box[0] + text.box[2]) / 2, (text.box[1] + text.box[3]) / 2
    if not (shape.box[0] < x < shape.box[2] and shape.box[1] < y < shape.box[3]):
        return False
    path = outline(shape.mob)
    x0, y0 = path[:, 0], path[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    spans = (y0 > y) != (y1 > y)
    crossing_x = x0[spans] + (y - y0[spans]) * (x1[spans] - x0[spans]) / (y1[spans] - y0[spans])
    return bool(np.count_nonzero(crossing_x > x) % 2)


def _font_size(mob: Mobject) -> float | None:
    size = getattr(mob, "font_size", None)
    return float(size) if size is not None else None


def inspect(mobjects: list[Mobject], names: dict[int, str], moving: bool = False) -> list[Fault]:
    texts, shapes = _collect(mobjects, names)
    faults: list[Fault] = []
    half_w, half_h = config.frame_width / 2 - SAFE_MARGIN, config.frame_height / 2 - SAFE_MARGIN

    for item in texts + shapes:
        left, bottom, right, top = item.box
        over = max(-half_w - left, right - half_w, -half_h - bottom, top - half_h)
        if over > 0:
            faults.append(
                Fault("off_frame", f"{item.name} runs {over:.2f} units past the safe frame edge", (item.name,))
            )

    for i, a in enumerate(texts):
        size = _font_size(a.mob)
        # Text may pass through any size while it is being animated in.
        if not moving and size is not None and size < MIN_FONT_SIZE - 0.5:
            faults.append(
                Fault("text_too_small", f"{a.name} is font size {size:.0f}; the minimum is {MIN_FONT_SIZE}", (a.name,))
            )
        if not moving and isinstance(a.mob, DecimalNumber):
            value, places = a.mob.get_value(), a.mob.num_decimal_places
            if abs(value) > 1e-9 and round(value, places) == 0:
                message = f"{a.name} shows {0:.{places}f} but is {value:.2g}; stop at a value it can show, or at 0"
                faults.append(Fault("rounds_to_zero", message, (a.name,)))
        for b in texts[i + 1 :]:
            if _overlap(a, b):
                faults.append(Fault("text_overlap", f"{a.name} overlaps {b.name}", (a.name, b.name)))
        for shape in shapes:
            backed = getattr(a.mob, "backed", False)
            if backed and shape.order < a.order:
                continue
            if _covers(shape, a):
                faults.append(
                    Fault("text_covered", f"{shape.name} hides {a.name}", (shape.name, a.name))
                )
            elif _crosses(shape, a):
                faults.append(
                    Fault("line_through_text", f"{shape.name} touches or crosses {a.name}", (shape.name, a.name))
                )

    # Signs such as = and + are part of reading a formula, not extra words.
    pieces = (piece for t in texts for piece in str(getattr(t.mob, "source_text", "")).split())
    words = sum(any(c.isalnum() for c in piece) for piece in pieces)
    if words > MAX_WORDS_ON_SCREEN:
        faults.append(
            Fault("too_much_text", f"{words} words on screen at once; the limit is {MAX_WORDS_ON_SCREEN}", ())
        )
    return faults
