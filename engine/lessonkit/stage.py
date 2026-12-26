"""The stage: named screen zones, narration-timed beats and self-measurement.

Scene code never chooses raw coordinates for text. It asks for a zone, and the
stage fits the object, records its name, times the beat to its narration and
audits the picture as it goes.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Axes,
    Create,
    FadeIn,
    FadeOut,
    Indicate,
    Line,
    Mobject,
    NumberLine,
    ReplacementTransform,
    Scene,
    VMobject,
    Write,
)
from manim.animation.animation import prepare_animation
from PIL import Image

from . import audit, room
from .components import INK, words
from .spec import SceneSpec

ZONES: dict[str, tuple[float, float, float, float]] = {
    # left, bottom, right, top
    "title": (-6.6, 3.05, 6.6, 3.65),
    "full": (-6.6, -2.6, 6.6, 2.75),
    "main": (-6.6, -2.6, 1.7, 2.75),
    "side": (2.2, -2.6, 6.6, 2.75),
    "left": (-6.6, -2.6, -0.25, 2.75),
    "right": (0.25, -2.6, 6.6, 2.75),
    "footer": (-6.6, -3.6, 6.6, -2.85),
}
PAUSE_AFTER_NARRATION = 0.4
MAX_DEAD_AIR = 3.0
LAW_TOLERANCE = 0.02


class LayoutError(Exception):
    """Raised when something cannot be placed as asked."""


class LessonScene(Scene):
    """Base class for every generated scene. Write `construct` using these methods."""

    spec: SceneSpec
    keyframe_dir: Path | None = None
    voice: dict[str, dict] = {}  # beat id -> {"file", "seconds"}; empty means a silent video
    nudges: dict[tuple[str, str], tuple[float, float, float]] = {}  # written by autofix.nudge

    def setup(self) -> None:
        self.named: dict[str, Mobject] = {}
        self.timeline: list[dict] = []
        self.measured: list[dict] = []
        self.laws: dict[str, tuple[Callable[[], float], Callable[[], float]]] = {}
        self.faults: dict[audit.Fault, dict] = {}
        self._beat: str | None = None
        self._side: list[Mobject] = []
        self._lasting: dict[audit.Fault, float] = {}
        self._last_sample = 0.0
        self._resting = True
        self._title_shown = False
        self.room = room.Room()
        self._arriving: dict[int, str] = {}

    # ---- beats -------------------------------------------------------------

    @contextmanager
    def beat(self, beat_id: str) -> Iterator[None]:
        """Run one beat of the spec: `with self.beat("b1"): ...`. Holds until its narration ends."""
        beats = {b.id: b for b in self.spec.beats}
        if self._beat is not None:
            raise LayoutError(f"beat {beat_id!r} started inside beat {self._beat!r}")
        if beat_id not in beats:
            raise LayoutError(f"beat {beat_id!r} is not in the spec; it has {', '.join(beats)}")
        expected = self.spec.beats[len(self.timeline)].id if len(self.timeline) < len(beats) else None
        if beat_id != expected:
            raise LayoutError(f"beat {beat_id!r} is out of order; expected {expected!r}")
        self._beat = beat_id
        start = self.time
        if not self._title_shown:
            self._title_shown = True
            title = self.place(words(self.spec.title, size=40), "title")
            self.named["title"] = title
            self.play(FadeIn(title), run_time=0.6)
        speech = self.voice.get(beat_id)
        spoken_from = self.time
        spoken = speech["seconds"] if speech else beats[beat_id].spoken_seconds
        if speech:
            self.add_sound(speech["file"])
        yield
        self.wait(max(0.4, spoken_from + spoken + PAUSE_AFTER_NARRATION - self.time))
        self.timeline.append(
            {
                "beat": beat_id,
                "start": round(start, 3),
                "end": round(self.time, 3),
                "narration": beats[beat_id].narration,
                "spoken_from": round(spoken_from, 3),
                "spoken_seconds": round(spoken, 3),
                "on_screen": sorted(n for n, m in self.named.items() if self._on_screen(m)),
                "keyframe": self._save_keyframe(beat_id),
            }
        )
        self._beat = None

    # ---- placing and showing -----------------------------------------------

    def place(self, mob: Mobject, zone: str, align: str = "center") -> Mobject:
        """Fit `mob` in a zone ("full", "main", "side", "left", "right", "footer") without animating.

        `align` is "center" or any mix of "top", "bottom", "left", "right".
        """
        if zone not in ZONES:
            raise LayoutError(f"unknown zone {zone!r}; use one of {', '.join(ZONES)}")
        left, bottom, right, top = ZONES[zone]
        scale = min(1.0, (right - left) / max(mob.width, 1e-6), (top - bottom) / max(mob.height, 1e-6))
        if scale < 1:
            mob.scale(scale)
        mob.move_to([(left + right) / 2, (bottom + top) / 2, 0])
        if "left" in align:
            mob.shift((left - mob.get_left()[0]) * RIGHT)
        if "right" in align:
            mob.shift((right - mob.get_right()[0]) * RIGHT)
        if "top" in align:
            mob.shift((top - mob.get_top()[1]) * UP)
        if "bottom" in align:
            mob.shift((bottom - mob.get_bottom()[1]) * UP)
        return mob

    def name(self, name: str, mob: Mobject) -> Mobject:
        """Give an object its spec name without showing it."""
        self.named[name] = mob
        self._nudge(name, mob)
        return mob

    def shown(self, name: str) -> Mobject:
        """The object that has this name now: self.play(Indicate(self.shown("total")))."""
        if name not in self.named:
            raise LayoutError(f"nothing is named {name!r}; there is {', '.join(self.named) or 'nothing yet'}")
        return self.named[name]

    def _nudge(self, owner: str, mob: Mobject) -> None:
        """Move labels as autofix.nudge asked, once each."""
        if not self.nudges:
            return
        for unit, label in room.units(mob, lambda m: isinstance(m, audit._TEXT_TYPES)):
            if (owner, label) in self.nudges and not getattr(unit, "nudged", False):
                right, up, size = self.nudges[owner, label]
                unit.scale(size).shift(right * RIGHT + up * UP)
                unit.nudged = True  # Copies keep both the mark and the place.

    def add(self, *mobjects: Mobject) -> LessonScene:
        names = {id(m) for m in self.named.values()}
        for mob in mobjects:
            if id(mob) not in names:
                self._nudge("", mob)
        return super().add(*mobjects)

    def show(self, name: str, mob: Mobject, how: str = "auto", run_time: float = 1.0) -> Mobject:
        """Name `mob` and animate it in. `how` is "auto", "write", "draw" or "fade"."""
        self.name(name, mob)
        if how == "auto":
            how = "write" if isinstance(mob, audit._TEXT_TYPES) else "draw"
        animations = {"write": Write, "draw": Create, "fade": FadeIn}
        if how not in animations:
            raise LayoutError(f"unknown how={how!r}; use {', '.join(animations)}")
        self.play(animations[how](mob), run_time=run_time)
        return mob

    def show_side(self, name: str, mob: Mobject, gap: float = 0.4, run_time: float = 1.0) -> Mobject:
        """Write `mob` as the next line of the working shown in the "side" zone."""
        left, bottom, right, top = ZONES["side"]
        if mob.width > right - left:
            mob.scale((right - left) / mob.width)
        ceiling = self._side[-1].get_bottom()[1] - gap if self._side else top - 0.1
        mob.move_to([left, ceiling, 0], aligned_edge=LEFT + UP)
        if mob.get_bottom()[1] < bottom:
            raise LayoutError(f"{name!r} does not fit: the side zone is full. Call clear_side() first")
        self._side.append(mob)
        return self.show(name, mob, how="write", run_time=run_time)

    def clear_side(self, run_time: float = 0.6) -> None:
        """Fade out all the working in the "side" zone."""
        if self._side:
            self.hide(*self._side, run_time=run_time)

    def hide(self, *mobs: Mobject | str, run_time: float = 0.6) -> None:
        """Fade out objects, given as names or as the objects themselves."""
        chosen = [self.named[m] if isinstance(m, str) else m for m in mobs]
        self.play(*[FadeOut(m) for m in chosen], run_time=run_time)
        self._forget(chosen)

    def swap(self, name: str, new: Mobject, run_time: float = 1.0) -> Mobject:
        """Morph the named object into `new`, which keeps the name. Position `new` first."""
        old = self.named[name]
        self._nudge(name, new)
        self._arriving = {id(new): name}  # It has the name from the moment it takes over.
        self.play(ReplacementTransform(old, new), run_time=run_time)
        self._arriving = {}
        self._side = [new if m is old else m for m in self._side]
        self.named[name] = new
        return new

    def _forget(self, mobs: list[Mobject]) -> None:
        gone = {id(m) for m in mobs}
        self.named = {n: m for n, m in self.named.items() if id(m) not in gone}
        self._side = [m for m in self._side if id(m) not in gone]

    # ---- laws --------------------------------------------------------------

    def keep_true(self, name: str, left: Callable[[], float], right: Callable[[], float]) -> None:
        """Watch a law of the plan from now on: the two sides must stay equal on every frame.

        Use the same values the screen shows:
        self.keep_true("momentum", lambda: inertia.get_value() * speed.get_value(), lambda: 10).
        """
        self.laws[name] = (left, right)

    def _broken_laws(self) -> list[audit.Fault]:
        faults = []
        for name, (left, right) in self.laws.items():
            a, b = float(left()), float(right())
            if abs(a - b) > LAW_TOLERANCE * max(1.0, abs(a), abs(b)):
                message = f"the law {name!r} is broken; change the linked values together, in one play"
                faults.append(audit.Fault("broken_law", message, (name,)))
        return faults

    # ---- measuring the picture ---------------------------------------------

    def measure_slope(self, name: str, line: VMobject, axes: Axes) -> float:
        """Record the slope of a drawn straight line, in axis units."""
        (x0, y0), (x1, y1) = (axes.p2c(p)[:2] for p in (line.get_start(), line.get_end()))
        return self._record(name, (y1 - y0) / (x1 - x0))

    def measure_x(self, name: str, mob: Mobject, axes: Axes | NumberLine) -> float:
        """Record the x coordinate of an object's centre, on a graph or a track."""
        centre = mob.get_center()
        x = axes.p2n(centre) if isinstance(axes, NumberLine) else axes.p2c(centre)[0]
        return self._record(name, x)

    def measure_y(self, name: str, mob: Mobject, axes: Axes) -> float:
        """Record the y coordinate of an object's centre, in axis units."""
        return self._record(name, axes.p2c(mob.get_center())[1])

    def measure_length(self, name: str, line: VMobject, axes: Axes) -> float:
        """Record a straight line's length, in axis units."""
        start, end = (np.array(axes.p2c(p)[:2]) for p in (line.get_start(), line.get_end()))
        return self._record(name, np.linalg.norm(end - start))

    def measure_area(self, name: str, region: VMobject, axes: Axes) -> float:
        """Record the area of a drawn closed region, in axis units."""
        x, y = np.array([axes.p2c(p)[:2] for p in audit.outline(region)]).T
        return self._record(name, abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)

    def measure_ratio(self, name: str, a: VMobject, b: VMobject) -> float:
        """Record how many times longer path `a` is drawn than path `b`."""
        return self._record(name, _path_length(a) / _path_length(b))

    def measure_angle(self, name: str, a: VMobject, b: VMobject) -> float:
        """Record the angle in degrees (0 to 180) between two drawn straight lines."""
        u, v = (m.get_end() - m.get_start() for m in (a, b))
        cosine = np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v))
        return self._record(name, np.degrees(np.arccos(np.clip(cosine, -1, 1))))

    def _record(self, name: str, value: float) -> float:
        if self._beat is None:
            raise LayoutError(f"measurement {name!r} must be taken inside a beat")
        self.measured.append(
            {"name": name, "beat": self._beat, "value": float(value), "time": round(self.time, 3)}
        )
        return float(value)

    # ---- auditing ----------------------------------------------------------

    def play(self, *args, **kwargs) -> None:
        # show(), swap() and the like already play, so wrapping them in play() hands us None.
        if not (args := tuple(a for a in args if a is not None)):
            return
        if "rate_func" in kwargs and any(isinstance(a, Indicate) for a in args):
            # Indicate grows and returns by its own rate. Replacing that would leave it enlarged.
            rate = kwargs.pop("rate_func")
            args = tuple(prepare_animation(a) for a in args)
            for animation in args:
                if not isinstance(animation, Indicate):
                    animation.set_rate_func(rate)
        self._lasting.clear()
        self._last_sample = 0.0
        self._resting = False
        super().play(*args, **kwargs)
        self._resting = True
        for fault in self._inspect():
            self._report(fault, "at rest")

    def update_to_time(self, t: float) -> None:
        super().update_to_time(t)
        if self._resting or t - self._last_sample < audit.SAMPLE_EVERY:
            return
        gap, self._last_sample = t - self._last_sample, t
        present = self._inspect(moving=True)
        self._lasting = {f: self._lasting.get(f, t) for f in present}
        for fault, since in self._lasting.items():
            # A fault seen in one sample has lasted about one gap already.
            if t - since + gap >= audit.NOTICEABLE_SECONDS:
                self._report(fault, "during an animation")

    def _inspect(self, moving: bool = False) -> list[audit.Fault]:
        names = {id(m): n for n, m in self.named.items()} | self._arriving
        return audit.inspect(self.mobjects, names, moving, self.room) + self._broken_laws()

    def _report(self, fault: audit.Fault, when: str) -> None:
        self.faults.setdefault(fault, {"beat": self._beat, "time": round(self.time, 2), "when": when})

    def _on_screen(self, mob: Mobject) -> bool:
        return any(mob is member for top in self.mobjects for member in top.get_family())

    def _save_keyframe(self, beat_id: str) -> str | None:
        if self.keyframe_dir is None:
            return None
        self.renderer.update_frame(self)
        path = self.keyframe_dir / f"{len(self.timeline) + 1:02d}_{beat_id}.png"
        Image.fromarray(self.renderer.get_frame()).convert("RGB").save(path)
        return path.name


def _path_length(mob: VMobject) -> float:
    if isinstance(mob, Line):  # Arrows are lines whose drawn shaft stops short of the tip.
        return float(np.linalg.norm(mob.get_end() - mob.get_start()))
    points = audit.outline(mob)
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())
