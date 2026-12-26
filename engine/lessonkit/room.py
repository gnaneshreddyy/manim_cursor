"""Finds clear space next to text that is in the way of something, by watching the whole scene.

A place only counts if it stays clear every time the picture is looked at, so a label is not moved out of
one line and into the path of the next.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from manim import Mobject

REACH = 0.6  # Any further, and a label no longer looks as if it belongs to its object.
MARGIN = 0.07  # A moved label should not end up almost touching the next thing.
STEP = 0.1
MAX_GROWTH = 1.8
_WAYS = np.array([(np.cos(t), np.sin(t)) for t in np.linspace(0, 2 * np.pi, 8, endpoint=False)])
SHIFTS = np.concatenate([[(0.0, 0.0)], *(r * _WAYS for r in np.arange(STEP, REACH + 1e-6, STEP))])
FIXABLE = {"line_through_text", "text_overlap", "text_covered", "text_too_small", "off_frame"}

Key = tuple[str, str]  # The name of the object it is part of, and what it says.


def label_of(text: Mobject) -> str:
    return str(getattr(text, "source_text", "") or "")


def units(mob: Mobject, is_text: Callable[[Mobject], bool]) -> list[tuple[Mobject, str]]:
    """The texts in `mob` that can be moved, each with what it says. A label on a plate moves with its plate."""
    if getattr(mob, "together", False):
        texts = [m for m in mob.get_family() if is_text(m)]
        return [(mob, label_of(texts[0]))] if texts else []
    if is_text(mob):
        return [(mob, label_of(mob))]
    return [unit for child in mob.submobjects for unit in units(child, is_text)]


@dataclass
class _Place:
    free: np.ndarray = field(default_factory=lambda: np.ones(len(SHIFTS), bool))
    growth: float = 1.0
    seen: set = field(default_factory=set)


class Room:
    """Remembers, for every text, which small moves would have kept it clear of everything so far."""

    def __init__(self) -> None:
        self._places: dict[Key, _Place] = {}
        self._keys: dict[str, Key] = {}  # From the name a fault uses.
        self._twins: set[Key] = set()

    def look(self, texts: list, shapes: list, half: tuple[float, float], smallest: float | None, in_the_way: Callable) -> None:
        """Take note of one moment. `in_the_way(shape, boxes, text)` says in which boxes a shape would spoil the text.

        `smallest` is the least font size, or None mid-animation, when sizes mean nothing.
        """
        by_unit: dict[int, list] = {}
        for item in texts:
            by_unit.setdefault(id(item.unit), []).append(item)
        keys = [items[0].key for items in by_unit.values()]
        self._twins |= {k for k in keys if keys.count(k) > 1}
        for unit, items in by_unit.items():
            place = self._places.setdefault(items[0].key, _Place())
            for item in items:
                self._keys[item.name] = item.key
                size = getattr(item.mob, "font_size", None)
                if smallest and size and size < smallest - 0.5:
                    place.growth = max(place.growth, smallest / float(size))
            boxes = np.array([i.box for i in items])
            whole = np.array([*boxes[:, :2].min(axis=0), *boxes[:, 2:].max(axis=0)])
            box = _grown(whole, place.growth)
            free = place.free
            free &= (box[0] + SHIFTS[:, 0] >= -half[0]) & (box[2] + SHIFTS[:, 0] <= half[0])
            free &= (box[1] + SHIFTS[:, 1] >= -half[1]) & (box[3] + SHIFTS[:, 1] <= half[1])
            for other in (*texts, *shapes):
                if id(other.unit) == unit or not _near(box, other.box):
                    continue
                # Most of the picture stands still, so each arrangement needs to be looked at only once.
                view = (id(other.mob), *np.round((*box, *other.box), 2))
                if view in place.seen:
                    continue
                place.seen.add(view)
                still = np.flatnonzero(free)
                moved = box[None, :] + SHIFTS[still][:, [0, 1, 0, 1]] + MARGIN * np.array([-1, -1, 1, 1])
                blocked = _overlapping(moved, other.box) if other.is_text else in_the_way(other, moved, items[0])
                free[still[blocked]] = False

    def moves(self, faults: list) -> list[dict]:
        """The smallest move that clears each text at fault.

        Of two texts that overlap, only the later one is moved: others may be placed by the first.
        """
        order = list(self._places)
        found: dict[Key, dict] = {}
        for fault in faults:
            if fault.code not in FIXABLE:
                continue
            keys = [self._keys[name] for name in fault.objects if name in self._keys]
            if any(key in found for key in keys):
                continue
            choices = [m for key in keys if (m := self._move(key))]
            if choices:
                best = max(choices, key=lambda m: order.index((m["object"], m["text"])))
                found[best["object"], best["text"]] = best
        return list(found.values())

    def _move(self, key: Key) -> dict | None:
        place = self._places[key]
        free = np.flatnonzero(place.free)
        if key in self._twins or not len(free) or place.growth > MAX_GROWTH:
            return None
        right, up = SHIFTS[free[0]]  # They are in order of length.
        if not right and not up and place.growth == 1:
            return None
        size = round(place.growth + 0.005, 2) if place.growth > 1 else 1.0
        return {"object": key[0], "text": key[1], "right": round(float(right), 3), "up": round(float(up), 3), "size": size}


def _grown(box: np.ndarray, by: float) -> np.ndarray:
    middle, half = (box[:2] + box[2:]) / 2, (box[2:] - box[:2]) / 2 * by
    return np.concatenate([middle - half, middle + half])


def _near(box: np.ndarray, other: tuple) -> bool:
    far = REACH + MARGIN + 0.1
    return not (other[0] > box[2] + far or other[2] < box[0] - far or other[1] > box[3] + far or other[3] < box[1] - far)


def _overlapping(boxes: np.ndarray, other: tuple) -> np.ndarray:
    wide = np.minimum(boxes[:, 2], other[2]) - np.maximum(boxes[:, 0], other[0])
    tall = np.minimum(boxes[:, 3], other[3]) - np.maximum(boxes[:, 1], other[1])
    return (wide > 0) & (tall > 0)
