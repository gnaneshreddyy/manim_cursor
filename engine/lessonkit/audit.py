"""Finds layout faults from object geometry, without looking at pixels.

Manim knows where every object is, so overlaps, clipped objects and tiny text
can be found exactly. A fault counts if it is there when the picture is at
rest, or if it lasts long enough mid-animation for a viewer to notice.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from manim import DecimalNumber, Mobject, Text, Typst, VMobject, config

from .room import Key, Room, label_of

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
    unit: Mobject  # What has to move together with it.
    key: Key = ("", "")
    is_text: bool = False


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

    def visit(mob: Mobject, owner: str | None, unit: Mobject | None = None) -> None:
        nonlocal counter
        counter += 1
        owner = names.get(id(mob), owner)
        if unit is None and getattr(mob, "together", False):
            unit = mob
        if isinstance(mob, _TEXT_TYPES):
            if _text_visible(mob):
                own = _describe(mob, names)
                name = own if owner in (None, own) else f"{owner} ({own})"
                first = next(m for m in (unit or mob).get_family() if isinstance(m, _TEXT_TYPES))
                key = (owner or "", label_of(first))
                texts.append(_Item(name, mob, (mob.z_index, counter), _box(mob), unit or mob, key, True))
            return
        if isinstance(mob, VMobject) and len(mob.points) and _visible(mob):
            shapes.append(_Item(owner or type(mob).__name__, mob, (mob.z_index, counter), _box(mob), unit or mob))
        for child in mob.submobjects:
            visit(child, owner, unit)

    for mob in mobjects:
        visit(mob, None)
    return texts, shapes


def _overlap(a: _Item, b: _Item) -> bool:
    return (
        min(a.box[2], b.box[2]) - max(a.box[0], b.box[0]) > _TOUCH
        and min(a.box[3], b.box[3]) - max(a.box[1], b.box[1]) > _TOUCH
    )


def _crosses(shape: _Item, boxes: np.ndarray) -> np.ndarray:
    """For each box that text may take, whether the shape's line comes too close."""
    low, high = boxes[:, :2] - _CLEARANCE, boxes[:, 2:] + _CLEARANCE
    hit = (shape.box[0] <= high[:, 0]) & (shape.box[2] >= low[:, 0]) & (shape.box[1] <= high[:, 1]) & (shape.box[3] >= low[:, 1])
    if hit.any():
        points = outline(shape.mob)[None, :, :2]
        hit[hit] = ((points > low[hit][:, None]) & (points < high[hit][:, None])).all(axis=2).any(axis=1)
    return hit


def _covers(shape: _Item, boxes: np.ndarray, text: _Item) -> np.ndarray:
    """For each box, whether an opaque shape drawn after the text sits over its middle."""
    x, y = (boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2
    hit = (shape.box[0] < x) & (x < shape.box[2]) & (shape.box[1] < y) & (y < shape.box[3])
    if shape.order < text.order or shape.mob.get_fill_opacity() < 0.6 or not hit.any():
        return np.zeros(len(boxes), bool)
    path = outline(shape.mob)
    x0, y0 = path[:, 0], path[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    for i in np.flatnonzero(hit):
        spans = (y0 > y[i]) != (y1 > y[i])
        crossing_x = x0[spans] + (y[i] - y0[spans]) * (x1[spans] - x0[spans]) / (y1[spans] - y0[spans])
        hit[i] = np.count_nonzero(crossing_x > x[i]) % 2
    return hit


def _in_the_way(shape: _Item, boxes: np.ndarray, text: _Item) -> np.ndarray:
    """For each box, whether the shape would spoil the text there."""
    if getattr(text.mob, "backed", False) and shape.order < text.order:
        return np.zeros(len(boxes), bool)
    return _covers(shape, boxes, text) | _crosses(shape, boxes)


def _font_size(mob: Mobject) -> float | None:
    size = getattr(mob, "font_size", None)
    return float(size) if size is not None else None


def inspect(
    mobjects: list[Mobject], names: dict[int, str], moving: bool = False, room: Room | None = None
) -> list[Fault]:
    texts, shapes = _collect(mobjects, names)
    faults: list[Fault] = []
    half_w, half_h = config.frame_width / 2 - SAFE_MARGIN, config.frame_height / 2 - SAFE_MARGIN

    if room:
        room.look(texts, shapes, (half_w, half_h), None if moving else MIN_FONT_SIZE, _in_the_way)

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
            box = np.array([a.box])
            if _covers(shape, box, a)[0]:
                faults.append(
                    Fault("text_covered", f"{shape.name} hides {a.name}", (shape.name, a.name))
                )
            elif _crosses(shape, box)[0]:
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
