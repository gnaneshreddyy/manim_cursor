"""The lesson format: the source of truth that code and video are made from.

A lesson is a list of scenes. A scene is a list of beats. Each beat pairs one
stretch of narration with what is on screen, so any timestamp in the finished
video maps back to one beat, its goal and its objects.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Subject = Literal[
    "calculus",
    "trigonometry",
    "coordinate_geometry",
    "rotational_physics",
    "kinematics",
]

WORDS_PER_SECOND = 2.5
MAX_WORDS_PER_BEAT = 45
_ID = re.compile(r"^[a-z][a-z0-9_]*$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_id(value: str) -> str:
    if not _ID.match(value):
        raise ValueError(f"{value!r} must be lower_snake_case")
    return value


class ScreenObject(_Strict):
    """Something the viewer sees, with the name that code and follow-ups use."""

    name: str
    description: str

    _name = field_validator("name")(_check_id)


class Beat(_Strict):
    """One idea: what is said, and what is on screen while it is said."""

    id: str
    narration: str
    shows: str

    _id = field_validator("id")(_check_id)

    @field_validator("narration")
    @classmethod
    def _short_enough(cls, value: str) -> str:
        words = len(value.split())
        if not 3 <= words <= MAX_WORDS_PER_BEAT:
            raise ValueError(
                f"narration has {words} words; use 3 to {MAX_WORDS_PER_BEAT}, or split the beat"
            )
        return value

    @property
    def spoken_seconds(self) -> float:
        return len(self.narration.split()) / WORDS_PER_SECOND


class MathCheck(_Strict):
    """A claim the lesson makes, as two expressions that must be equal."""

    claim: str
    lhs: str
    rhs: str
    where: dict[str, tuple[float, float]] = Field(
        default_factory=dict,
        description="Range to test each free variable over.",
    )


class Measurement(_Strict):
    """A value the picture itself must show, measured from the drawn objects."""

    name: str
    beat: str
    expected: str
    tolerance: float = Field(default=0.02, gt=0, le=0.1)

    _name = field_validator("name")(_check_id)


class Law(_Strict):
    """Something that must hold at every moment, even while values change."""

    name: str
    statement: str = Field(description='For example "inertia times spin speed always equals L".')

    _name = field_validator("name")(_check_id)


class SceneSpec(_Strict):
    id: str
    title: str = Field(max_length=60)
    goal: str
    objects: list[ScreenObject] = Field(min_length=1)
    beats: list[Beat] = Field(min_length=2, max_length=8)
    math: list[MathCheck] = Field(min_length=1)
    measurements: list[Measurement] = Field(min_length=1)
    laws: list[Law] = Field(default_factory=list)

    _id = field_validator("id")(_check_id)

    @model_validator(mode="after")
    def _references_resolve(self) -> SceneSpec:
        for label, names in (
            ("beat", [b.id for b in self.beats]),
            ("object", [o.name for o in self.objects]),
            ("measurement", [m.name for m in self.measurements]),
            ("law", [law.name for law in self.laws]),
        ):
            repeated = sorted({n for n in names if names.count(n) > 1})
            if repeated:
                raise ValueError(f"repeated {label} names: {', '.join(repeated)}")
        beats = {b.id for b in self.beats}
        for m in self.measurements:
            if m.beat not in beats:
                raise ValueError(f"measurement {m.name!r} names unknown beat {m.beat!r}")
        return self


class Lesson(_Strict):
    id: str
    topic: str
    subject: Subject
    prerequisites: list[str] = Field(default_factory=list)
    scenes: list[SceneSpec] = Field(min_length=1)

    _id = field_validator("id")(_check_id)

    @model_validator(mode="after")
    def _unique_scenes(self) -> Lesson:
        ids = [s.id for s in self.scenes]
        if len(ids) != len(set(ids)):
            raise ValueError("scene ids must be unique")
        return self


class SceneIdea(_Strict):
    title: str = Field(max_length=60)
    goal: str
    example: str = Field(description="The concrete case, with its numbers, that the scene is built on.")
    pages: list[int] = Field(
        default_factory=list, description="Page numbers of the learner's document it teaches; empty without one."
    )


class Outline(_Strict):
    """The first step for a whole lesson: which scenes, in which order."""

    title: str = Field(max_length=60)
    subject: Subject = Field(description="The closest of the available subjects.")
    prerequisites: list[str] = Field(max_length=4)
    scenes: list[SceneIdea] = Field(min_length=1, max_length=4)


def load_lesson(folder: Path) -> Lesson:
    return Lesson.model_validate_json((folder / "lesson.json").read_text(encoding="utf-8"))
