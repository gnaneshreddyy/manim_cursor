"""Turns a request into a checked scene: plan, prove the maths, write code, check, repair.

Every attempt is saved to attempts.jsonl with its faults. Those records (plan to
working code, fault to fix) are what a specialist model would later train on.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from . import prompts, voice
from .check import Result, check_math, check_scene
from .issues import Issue
from .languages import LANGUAGES, written_in
from .llm import Client
from .spec import Lesson, SceneSpec

Messages = list[dict[str, str]]
Progress = Callable[[str], None]


@dataclass
class Outcome:
    folder: Path
    plan_attempts: int = 0
    code_attempts: int = 0
    spec: SceneSpec | None = None
    code: str | None = None
    result: Result | None = None

    @property
    def passed(self) -> bool:
        return self.result is not None and self.result.passed


def slug(topic: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", topic.lower()).strip("_")[:48].strip("_")
    return text if text[:1].isalpha() else f"topic_{text}".strip("_")


def block(reply: str) -> str:
    """The contents of the reply's last code block, or the whole reply if it has none."""
    blocks = re.findall(r"```[a-zA-Z]*\s*\n(.*?)```", reply, re.DOTALL)
    return (blocks[-1] if blocks else reply).strip() + "\n"


def explain_errors(error: ValidationError) -> list[Issue]:
    return [
        Issue("plan", "invalid_plan", f"{'.'.join(map(str, e['loc'])) or 'plan'}: {e['msg']}")
        for e in error.errors()[:12]
    ]


def _read_plan(text: str, language: str = "en") -> tuple[SceneSpec | None, list[Issue]]:
    try:
        spec = SceneSpec.model_validate_json(text)
    except ValidationError as error:
        return None, explain_errors(error)
    foreign = [b.id for b in spec.beats if not written_in(b.narration, language)]
    if foreign:
        name = LANGUAGES[language].name
        advice = f"Translate English words, or write them as {name} speakers do."
        fault = f"the narration must be in {name}, in its own script. {advice} Beats at fault: {', '.join(foreign)}"
        return None, [Issue("plan", "wrong_language", fault)]
    return spec, check_math(spec)[0]


def make_scene(
    request: Messages,
    subject: str,
    client: Client,
    folder: Path,
    repairs: int = 4,
    progress: Progress = lambda _: None,
    language: str = "en",
) -> Outcome:
    """Make one scene from a planning request (see prompts.planning and prompts.explaining)."""
    folder.mkdir(parents=True, exist_ok=True)
    outcome = Outcome(folder)
    # Kept whole, so that a training example can be rebuilt exactly.
    (folder / "request.json").write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")

    def record(stage: str, attempt: int, reply: str, issues: list[Issue]) -> None:
        entry = {
            "request": request[-1]["content"][-600:],
            "subject": subject,
            "language": language,
            "model": client.model,
            "stage": stage,
            "attempt": attempt,
            "reply": reply,
            "passed": not issues,
            "issues": [i.as_dict() for i in issues],
        }
        with (folder / "attempts.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")

    messages = request
    for attempt in range(1, repairs + 2):
        progress("planning the scene" if attempt == 1 else f"fixing the plan (try {attempt})")
        reply = block(client.complete(messages, SceneSpec.model_json_schema()))
        spec, issues = _read_plan(reply, language)
        outcome.plan_attempts = attempt
        record("plan", attempt, reply, issues)
        if spec and not issues:
            outcome.spec = spec
            break
        messages = with_repair(request, reply, issues)
    if outcome.spec is None:
        return outcome

    progress("recording the voice")
    speech = voice.narrate(outcome.spec, language)
    request = prompts.coding(outcome.spec, subject, speech, language)
    messages = request
    for attempt in range(1, repairs + 2):
        progress("writing the animation" if attempt == 1 else f"fixing the animation (try {attempt})")
        code = block(client.complete(messages))
        progress("checking the animation")
        out = folder / f"attempt_{attempt}"
        result = check_scene(outcome.spec, code, out, voice=speech)
        if result.machine_failed:  # Not the model's mistake, so check again before asking for a fix.
            result = check_scene(outcome.spec, code, out, voice=speech)
        if result.machine_failed:
            raise RuntimeError(f"could not check the scene: {result.issues[0].message}")
        outcome.code_attempts, outcome.result, outcome.code = attempt, result, code
        record("code", attempt, code, result.issues)
        if result.passed:
            break
        messages = with_repair(request, code, result.issues)
    return outcome


def with_repair(request: Messages, reply: str, issues: list[Issue]) -> Messages:
    """Send only the latest version and its faults, so old mistakes do not pile up."""
    return [
        *request,
        {"role": "assistant", "content": f"```\n{reply}```"},
        {"role": "user", "content": prompts.repair(issues)},
    ]


def generate(topic: str, subject: str, client: Client, folder: Path, repairs: int = 4, language: str = "en") -> Outcome:
    """One topic, one scene, saved in the same form as the lessons folder."""
    outcome = make_scene(prompts.planning(topic, subject, language=language), subject, client, folder, repairs, language=language)
    if outcome.passed:
        lesson = Lesson(id=slug(topic), topic=topic, subject=subject, scenes=[outcome.spec])
        (folder / "lesson.json").write_text(lesson.model_dump_json(indent=2), encoding="utf-8")
        (folder / f"{outcome.spec.id}.py").write_text(outcome.code, encoding="utf-8")
    return outcome
