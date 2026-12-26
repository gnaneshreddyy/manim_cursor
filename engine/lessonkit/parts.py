"""Ready-made drawings that are easy to get wrong by hand, such as an arrow that shows a turn."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from manim import DEGREES, ORIGIN, Arc, Arrow, Circle, Dot, Line, Mobject, Polygon, VGroup, VMobject

from .components import BACKGROUND, BLUE, GREEN, INK, MUTED, ORANGE, RED, YELLOW, words

_CLEAR = 0.16  # Between a label and the line it belongs to.
_TIP_HALF_WIDTH = 0.18


def _label(label: str | Mobject, size: float, color: str) -> Mobject:
    return words(label, size=size, color=color) if isinstance(label, str) else label


def _reach(mob: Mobject, direction: np.ndarray) -> float:
    """How far the box around `mob` stretches from its centre in a direction."""
    return float(abs(direction[0]) * mob.width + abs(direction[1]) * mob.height) / 2


def _direction(start: np.ndarray, end: np.ndarray, what: str) -> np.ndarray:
    gap = np.array(end, float) - np.array(start, float)
    length = np.linalg.norm(gap)
    if length < 1e-3:
        raise ValueError(f"{what} has no length")
    return gap / length


def _left_of(direction: np.ndarray) -> np.ndarray:
    return np.array([-direction[1], direction[0], 0.0])


def turning_arrow(
    centre: np.ndarray,
    radius: float = 0.8,
    clockwise: bool = False,
    start: float | None = None,
    sweep: float = 150 * DEGREES,
    color: str = ORANGE,
) -> Arc:
    """A curved arrow around `centre`, for a torque or a spin. Its head always points the way it turns.

    It arches over the top unless `start` says where to begin, such as 200 * DEGREES. `sweep` is how far it goes.
    """
    head = min(0.26, radius * 0.45)
    if not head / radius < sweep < 340 * DEGREES:
        raise ValueError(f"sweep must be between {np.degrees(head / radius):.0f} and 340 degrees")
    way = -1 if clockwise else 1
    if start is None:
        start = np.pi / 2 - way * sweep / 2

    def point(angle: float, distance: float = radius) -> np.ndarray:
        return np.array(centre, float) + distance * np.array([np.cos(angle), np.sin(angle), 0])

    end = start + way * sweep
    neck = end - way * head / radius  # The shaft stops where the head begins.
    arc = Arc(radius=radius, start_angle=start, angle=neck - start, arc_center=centre, color=color, stroke_width=5)
    tip = Polygon(point(end), point(neck, radius + head * 0.42), point(neck, radius - head * 0.42), color=color)
    arc.add(tip.set_fill(color, 1).set_stroke(width=0))
    arc.head = tip
    return arc


def labelled_vector(
    start: np.ndarray,
    end: np.ndarray,
    label: str | Mobject,
    color: str = RED,
    side: str = "left",
    size: float = 30,
) -> VGroup:
    """An arrow from `start` to `end` with its label beside it, clear of the line: a force or a velocity.

    `label` is text such as "$F = 10$ N". `side` is "left" or "right" as seen when facing along the arrow.
    Use .arrow and .label to reach the parts, for example to measure the arrow.
    """
    if side not in ("left", "right"):
        raise ValueError('side must be "left" or "right"')
    along = _direction(start, end, "the vector")
    away = _left_of(along) * (1 if side == "left" else -1)
    arrow = Arrow(start, end, buff=0, color=color, stroke_width=6, max_tip_length_to_length_ratio=0.3)
    text = _label(label, size, color)
    middle = (np.array(start, float) + np.array(end, float)) / 2
    text.move_to(middle + away * (_reach(text, away) + _TIP_HALF_WIDTH + 0.08))
    group = VGroup(arrow, text)
    group.arrow, group.label = arrow, text
    return group


def angle_arc(
    corner: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    label: str | Mobject = "",
    radius: float = 0.6,
    color: str = YELLOW,
    size: float = 28,
) -> VGroup:
    """Marks the angle at `corner` between the lines to the points `a` and `b`: a square for 90 degrees, else an arc.

    `label` is text such as "$theta$". It goes inside the angle, or beside it if the angle is too narrow.
    Use .mark and .label to reach the parts.
    """
    corner = np.array(corner, float)
    u, v = _direction(corner, a, "the first side"), _direction(corner, b, "the second side")
    turn = np.arctan2(u[0] * v[1] - u[1] * v[0], np.dot(u, v))
    if abs(turn) < 1 * DEGREES:
        raise ValueError("the two sides point the same way, so there is no angle to mark")
    square = abs(abs(turn) - np.pi / 2) < 0.5 * DEGREES
    if square:
        d = radius * 0.5
        mark = VMobject(color=color, stroke_width=4).set_points_as_corners(
            [corner + d * u, corner + d * (u + v), corner + d * v]
        )
    else:
        first = np.arctan2(u[1], u[0])
        mark = Arc(radius=radius, start_angle=first, angle=turn, arc_center=corner, color=color, stroke_width=4)
    group = VGroup(mark)
    group.mark, group.label = mark, None
    if label:
        text = group.label = _label(label, size, color)
        middle = np.arctan2(u[1], u[0]) + turn / 2
        inward = np.array([np.cos(middle), np.sin(middle), 0])
        beyond = (radius * 0.5 * np.sqrt(2) if square else radius) + _reach(text, inward) + _CLEAR * 0.6
        side = _left_of(u) * np.sign(turn)  # From the first line into the angle.
        # Far enough out for the text to fit between the two lines.
        fits = max(_reach(text, w) + _CLEAR * 0.6 for w in (_left_of(u), _left_of(v))) / np.sin(min(abs(turn) / 2, np.pi / 2))
        if fits <= beyond + radius:
            text.move_to(corner + inward * max(beyond, fits))
        else:
            text.move_to(corner + u * (radius + _reach(text, u)) - side * (_reach(text, side) + _CLEAR))
        group.add(text)
    return group


def right_triangle(
    corner: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    labels: tuple[str | Mobject, str | Mobject, str | Mobject] = ("", "", ""),
    color: str = BLUE,
    size: float = 30,
) -> VGroup:
    """A right triangle with its square corner marked. `corner` is the right angle; `a` and `b` are the other corners.

    On a graph, pass points such as ax.c2p(4, 0). `labels` are for the sides corner-a, corner-b and a-b, and are
    placed outside. Use .side_a, .side_b, .hypotenuse and .mark to reach the parts, for example to measure them.
    """
    corner, a, b = (np.array(p, float) for p in (corner, a, b))
    u, v = _direction(corner, a, "side a"), _direction(corner, b, "side b")
    angle = np.degrees(np.arccos(np.clip(np.dot(u, v), -1, 1)))
    if abs(angle - 90) > 0.5:
        raise ValueError(f"the angle at `corner` is {angle:.0f} degrees, not 90")
    inside = Polygon(corner, a, b, stroke_width=0, fill_color=color, fill_opacity=0.15)
    sides = [Line(p, q, color=color, stroke_width=5) for p, q in ((corner, a), (corner, b), (a, b))]
    short = min(np.linalg.norm(a - corner), np.linalg.norm(b - corner))
    mark = angle_arc(corner, a, b, radius=min(0.5, short * 0.6), color=GREEN)
    group = VGroup(inside, *sides, mark)
    group.side_a, group.side_b, group.hypotenuse = sides
    group.mark = mark
    middle = (corner + a + b) / 3
    for label, side in zip(labels, sides, strict=True):
        if label:
            text = _label(label, size, INK)
            out = _left_of(_direction(side.get_start(), side.get_end(), "a side"))
            out *= np.sign(np.dot(out, side.get_center() - middle))
            text.move_to(side.get_center() + out * (_reach(text, out) + _CLEAR))
            group.add(text)
    return group


def wheel(
    centre: np.ndarray | Callable[[], np.ndarray] = ORIGIN,
    radius: float = 1.2,
    turn: Callable[[], float] | None = None,
    spokes: int = 6,
    color: str = BLUE,
) -> VGroup:
    """A wheel with spokes and one yellow dot on its rim, so that viewers can see it turn.

    `turn` gives its angle in radians, anticlockwise: wheel(p, turn=lambda: angle.get_value()). `centre` may also be
    a function, for a wheel that rolls. Without `turn`, use Rotate(w, angle, about_point=p).
    Use .rim and .dot to reach the parts.
    """
    follow = centre if callable(centre) else None
    middle = np.array(follow() if follow else centre, float)
    rim = Circle(radius=radius, color=color, stroke_width=6).move_to(middle)
    around = [np.array([np.cos(t), np.sin(t), 0]) for t in np.linspace(0, 2 * np.pi, spokes, endpoint=False)]
    lines = [Line(middle, middle + radius * way, color=MUTED, stroke_width=3) for way in around]
    hub = Circle(radius=radius * 0.1, color=color, stroke_width=3, fill_color=BACKGROUND, fill_opacity=1).move_to(middle)
    dot = Dot(middle + radius * around[0], radius=0.09, color=YELLOW)
    group = VGroup(*lines, rim, hub, dot)
    group.rim, group.dot = rim, dot
    if turn or follow:
        shown = {"angle": 0.0}

        def update(mob: Mobject) -> None:
            if follow:
                mob.shift(np.array(follow(), float) - mob[spokes].get_center())
            if turn:
                angle = float(turn())
                mob.rotate(angle - shown["angle"], about_point=mob[spokes].get_center())
                shown["angle"] = angle

        update(group)
        group.add_updater(update)
    return group
