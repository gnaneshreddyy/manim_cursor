"""Turns a request into a checked scene: plan, prove the maths, write code, check, repair.

A repair is tried in the cheapest way first: by rule (autofix.py), then by the light model, then by the main one.

Every attempt is saved to attempts.jsonl with its faults. Those records (plan to
working code, fault to fix) are what a specialist model would later train on.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from . import autofix, prompts, voice
from .check import Result, check_math, check_scene
from .issues import Issue
from .languages import LANGUAGES, written_in
from .llm import Client, NoModel
from .spec import Lesson, SceneSpec

Messages = list[dict[str, str]]
Progress = Callable[[str], None]
# These mean the scene has to be thought through again, not touched up.
HARD = {"broken_law", "missing_beat", "false_claim", "wrong_language", "wrong_pages", "Timeout"}
MOST_SMALL_FAULTS = 8
RULE_ROUNDS = 2


@dataclass
class Outcome:
    folder: Path
    plan_attempts: int = 0
    code_attempts: int = 0
    spec: SceneSpec | None = None
    code: str | None = None
    result: Result | None = None
    model: str = ""  # Which one wrote the code.
    light_requests: int = 0
    fixes: list[str] = field(default_factory=list)  # Made by rule.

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


class _Turns:
    """Whose turn it is. The main model drafts, and after each of its tries the light one may repair.

    The light model gets a second try only if its first left fewer faults, so it can never hold a scene up for long.
    """

    def __init__(self, client: Client, repairs: int) -> None:
        self._main, self._left = client, repairs + 1
        self._light: Client | None = getattr(client, "light", None)
        self._light_tries = 2  # None before the first draft.
        self.light_requests = 0

    def ask(self, messages: Messages, schema: dict | None, issues: list[Issue], improved: bool) -> tuple[str, str] | None:
        """The next reply and the model that wrote it, or None when every try is used."""
        small = len(issues) <= MOST_SMALL_FAULTS and not any(i.code in HARD for i in issues)
        if self._light and small and (self._light_tries == 0 or (self._light_tries == 1 and improved)):
            self._light_tries += 1
            try:
                return self._ask_light(messages, schema)
            except NoModel:
                self._light = None  # Busy or used up, so the main model does the rest of this scene.
        if not self._left:
            return None
        self._left -= 1
        self._light_tries = 0
        try:
            return block(self._main.complete(messages, schema)), self._main.model
        except NoModel:
            if not (issues and self._light):  # It never writes a first draft.
                raise
            return self._ask_light(messages, schema)

    def _ask_light(self, messages: Messages, schema: dict | None) -> tuple[str, str]:
        reply = block(self._light.complete(messages, schema))
        self.light_requests += 1
        return reply, self._light.model


def _progress_of(result: Result) -> tuple[int, int]:
    """Orders results: how far the scene got, then how few faults it has."""
    crashed = any(i.stage == "run" for i in result.issues)
    return (2 if result.video else 1 if crashed else 0), -len(result.issues)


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

    def record(stage: str, attempt: int, reply: str, issues: list[Issue], model: str, by: str = "model") -> None:
        entry = {
            "request": request[-1]["content"][-600:],
            "subject": subject,
            "language": language,
            "model": model,
            "by": by,  # "rules" when autofix changed what the model wrote
            "stage": stage,
            "attempt": attempt,
            "reply": reply,
            "passed": not issues,
            "issues": [i.as_dict() for i in issues],
        }
        with (folder / "attempts.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")

    messages, turns, issues, improved = request, _Turns(client, repairs), [], False
    progress("planning the scene")
    while answer := turns.ask(messages, SceneSpec.model_json_schema(), issues, improved):
        reply, model = answer
        before = len(issues)
        spec, issues = _read_plan(reply, language)
        improved = len(issues) < before
        outcome.plan_attempts += 1
        record("plan", outcome.plan_attempts, reply, issues, model)
        if spec and not issues:
            outcome.spec = spec
            break
        messages = with_repair(request, reply, issues)
        progress(f"fixing the plan (try {outcome.plan_attempts + 1})")
    outcome.light_requests = turns.light_requests
    if outcome.spec is None:
        return outcome

    progress("recording the voice")
    speech = voice.narrate(outcome.spec, language)
    request = prompts.coding(outcome.spec, subject, speech, language)

    def check(code: str, out: Path) -> Result:
        result = check_scene(outcome.spec, code, out, voice=speech)
        if result.machine_failed:  # Not the model's mistake, so check again before asking for a fix.
            result = check_scene(outcome.spec, code, out, voice=speech)
        if result.machine_failed:
            raise RuntimeError(f"could not check the scene: {result.issues[0].message}")
        return result

    messages, turns, improved = request, _Turns(client, repairs), False
    progress("writing the animation")
    while answer := turns.ask(messages, None, outcome.result.issues if outcome.result else [], improved):
        reply, model = answer
        attempt = outcome.code_attempts = outcome.code_attempts + 1
        progress("checking the animation")
        code, slips = autofix.tidy(reply)
        result = check(code, folder / f"attempt_{attempt}")
        record("code", attempt, code, result.issues, model, "rules" if slips else "model")
        for turn in range(1, RULE_ROUNDS + 1):
            if result.passed or not result.moves:
                break
            progress("moving labels to clear space")
            moved = autofix.nudge(code, result.moves)
            after = check(moved, folder / f"attempt_{attempt}_moved_{turn}")
            record("code", attempt, moved, after.issues, model, "rules")
            if _progress_of(after) <= _progress_of(result):
                break
            slips += [f"moved {m['text'] or m['object']!r}" for m in result.moves]
            code, result = moved, after
        outcome.fixes += slips
        improved = outcome.result is None or _progress_of(result) > _progress_of(outcome.result)
        if improved or result.passed:  # Repairs start from the best version so far, not always the latest.
            outcome.result, outcome.code, outcome.model = result, code, model
        if outcome.passed:
            break
        messages = with_repair(request, outcome.code, outcome.result.issues)
        progress(f"fixing the animation (try {attempt + 1})")
    outcome.light_requests += turns.light_requests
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
