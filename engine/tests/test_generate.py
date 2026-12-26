"""Tests the loop with a scripted stand-in for the model. No real model is called."""

import json
import time
import types
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from cases import SPEC, scene_code

from openai import APIStatusError

from lessonkit import generate as loop
from lessonkit import llm
from lessonkit.check import Result, check_scene
from lessonkit.generate import generate
from lessonkit.issues import Issue
from lessonkit.spec import load_lesson


class Scripted:
    model = "scripted"

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def complete(self, messages, schema=None):
        self.requests.append(messages)
        return self.replies.pop(0)


def fenced(text, language="python"):
    return f"Here you go.\n```{language}\n{text}\n```"


def test_bad_plan_and_bad_code_are_repaired(tmp_path):
    false_plan = SPEC.model_dump()
    false_plan["math"][0]["rhs"] = "3"
    client = Scripted(
        fenced(json.dumps(false_plan), "json"),
        fenced(SPEC.model_dump_json(), "json"),
        fenced(scene_code(slope="1.8")),
        fenced(scene_code()),
    )
    outcome = generate("A line", "calculus", client, tmp_path / "run")

    assert outcome.passed and (outcome.plan_attempts, outcome.code_attempts) == (2, 2)
    assert "The slope is 2: " in client.requests[1][-1]["content"]
    assert "drawn as 1.8, but the maths says 2" in client.requests[3][-1]["content"]
    assert load_lesson(tmp_path / "run").scenes[0].id == "small"
    log = [json.loads(line) for line in (tmp_path / "run" / "attempts.jsonl").read_text("utf-8").splitlines()]
    assert [(e["stage"], e["passed"]) for e in log] == [("plan", False), ("plan", True), ("code", False), ("code", True)]


def test_gives_up_after_the_allowed_repairs(tmp_path):
    outcome = generate("A line", "calculus", Scripted("not json", "still not json"), tmp_path / "run", repairs=1)
    assert not outcome.passed and outcome.plan_attempts == 2
    assert not (tmp_path / "run" / "lesson.json").exists()


def test_a_failing_machine_is_not_blamed_on_the_model(tmp_path, monkeypatch):
    died = Result([Issue("system", "RendererDied", "out of memory")], tmp_path)
    monkeypatch.setattr(loop, "check_scene", lambda *_, **__: died)
    client = Scripted(fenced(SPEC.model_dump_json(), "json"), fenced(scene_code()))
    with pytest.raises(RuntimeError, match="out of memory"):
        generate("A line", "calculus", client, tmp_path / "run")
    assert len(client.requests) == 2


ON_LINE = scene_code(two='self.show("t", words("on it").move_to(line.get_center()), run_time=0.3)')
WRONG = scene_code(slope="1.8")
STEEPER = scene_code(slope="1.8", two="self.play(line.animate.set_color(RED), run_time=7)")  # Two faults.


@pytest.fixture(scope="module")
def checked(tmp_path_factory):
    """Real checks, but each scene is rendered only once for all the tests below."""
    root, done = tmp_path_factory.mktemp("checked"), {}

    def check(spec, code, *_, **__):
        if code not in done:
            done[code] = check_scene(spec, code, root / str(len(done)) / uuid.uuid4().hex)
        return done[code]

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda code: check(SPEC, code + "\n"), {ON_LINE, WRONG, STEEPER, scene_code()}))
    return check


@pytest.fixture
def quick(checked, monkeypatch):
    monkeypatch.setattr(loop, "check_scene", checked)


def with_light(main, light):
    client = Scripted(fenced(SPEC.model_dump_json(), "json"), *map(fenced, main))
    client.light = Scripted(*map(fenced, light))
    client.light.model = "light"
    return client


def made(client, tmp_path):
    outcome = generate("A line", "calculus", client, tmp_path / "run", repairs=2)
    log = [json.loads(line) for line in (tmp_path / "run" / "attempts.jsonl").read_text("utf-8").splitlines()]
    return outcome, [(r["model"], r["by"], r["passed"]) for r in log if r["stage"] == "code"]


@pytest.mark.usefixtures("quick")
def test_a_label_on_a_line_is_fixed_without_asking_again(tmp_path):
    outcome, tries = made(with_light([ON_LINE], []), tmp_path)
    assert outcome.passed and tries == [("scripted", "model", False), ("scripted", "rules", True)]
    assert (outcome.code_attempts, outcome.light_requests) == (1, 0)
    assert "nudges = " in outcome.code and outcome.fixes == ["moved 'on it'"]


@pytest.mark.usefixtures("quick")
def test_the_light_model_repairs_what_rules_cannot(tmp_path):
    client = with_light([WRONG], [scene_code()])
    outcome, tries = made(client, tmp_path)
    assert outcome.passed and tries == [("scripted", "model", False), ("light", "model", True)]
    assert (outcome.model, outcome.light_requests) == ("light", 1)
    assert "drawn as 1.8" in client.light.requests[0][-1]["content"]


@pytest.mark.usefixtures("quick")
def test_the_main_model_takes_over_from_the_best_version_when_the_light_one_fails(tmp_path):
    client = with_light([WRONG, scene_code()], [STEEPER])
    outcome, tries = made(client, tmp_path)
    assert outcome.passed and [t[0] for t in tries] == ["scripted", "light", "scripted"]
    assert "run_time=7" not in client.requests[-1][-2]["content"]


@pytest.mark.usefixtures("quick")
def test_a_light_model_that_helps_gets_a_second_try(tmp_path):
    outcome, tries = made(with_light([STEEPER], [WRONG, scene_code()]), tmp_path)
    assert outcome.passed and [t[0] for t in tries] == ["scripted", "light", "light"]


@pytest.mark.usefixtures("quick")
def test_a_scene_goes_on_when_either_model_runs_out(tmp_path):
    def refuse(*_):
        raise llm.NoModel("used up")

    client = with_light([WRONG, scene_code()], [])
    client.light.complete = refuse
    assert made(client, tmp_path / "light")[0].passed

    client = with_light([WRONG], [STEEPER, scene_code()])
    drafts = client.complete
    client.complete = lambda *a: drafts(*a) if client.replies else refuse()
    outcome, tries = made(client, tmp_path / "main")
    assert outcome.passed and [t[0] for t in tries] == ["scripted", "light", "light"]


def test_the_light_model_is_set_up_only_with_a_gemini_key(monkeypatch):
    for name in ("LLM_API_KEY", "GEMINI_API_KEY", "GEMINI_MODEL", "OPENROUTER_API_KEY", "LIGHT_MODEL"):
        monkeypatch.setenv(name, "")  # An empty value also stops .env from being used.
    assert llm.connect().light is None
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder")
    assert [c.model for c in llm.connect("gemini").light._clients] == list(llm.LIGHT_MODELS)
    assert llm.connect("local").light is None
    monkeypatch.setenv("LIGHT_MODEL", "none")
    assert llm.connect().light is None


class _FakeModel:
    """Streams one word at a time, with a set pause before each."""

    def __init__(self, pauses):
        self.pauses, self.chat = list(pauses), self
        self.completions = self

    def create(self, **_):
        pause = self.pauses.pop(0)

        class Stream:
            def __iter__(self):
                for _ in range(12):
                    time.sleep(pause)
                    delta = types.SimpleNamespace(content="a ")
                    yield types.SimpleNamespace(choices=[types.SimpleNamespace(delta=delta)])

            def close(self):
                pass

        return Stream()


def _local_model(monkeypatch, pauses):
    monkeypatch.setattr(llm, "SPEED_WINDOW", 0.1)
    monkeypatch.setattr(llm, "SLOW", 50)
    local, restarts = llm._Local(), []
    local._api = _FakeModel(pauses)
    local._server = types.SimpleNamespace(kill=lambda: restarts.append(1), wait=lambda: None)
    monkeypatch.setattr(local, "_answers", lambda: True)
    monkeypatch.setattr(local, "_start", lambda: None)
    return local, restarts


def test_a_displaced_local_model_is_restarted_once(monkeypatch):
    local, restarts = _local_model(monkeypatch, [0.05, 0.05])  # Still slow afterwards: finish anyway.
    assert local.complete([]) == "a " * 12
    assert len(restarts) == 1


def test_a_healthy_local_model_is_left_alone(monkeypatch):
    local, restarts = _local_model(monkeypatch, [0.001])
    assert local.complete([]) == "a " * 12
    assert not restarts


class _Refusal(APIStatusError):
    def __init__(self, status, message, headers=None, body=None):
        request = httpx.Request("POST", "http://test")
        super().__init__(message, response=httpx.Response(status, headers=headers, request=request), body=body)


def _hosted(monkeypatch, *answers):
    answers, waits = list(answers), []
    hosted = llm._Hosted("free", "http://test", "none")

    def ask(_):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(hosted, "_ask", ask)
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    return hosted, waits


def test_a_busy_service_is_asked_again(monkeypatch):
    asked = _Refusal(429, "slow down, 'retryDelay': '34s'")
    hosted, waits = _hosted(monkeypatch, _Refusal(503, "overloaded"), asked, "done")
    assert hosted.complete([]) == "done"
    assert waits == [5, 34]


@pytest.mark.parametrize(
    "refusal",
    [_Refusal(400, "bad key"), _Refusal(429, "", body=[{"quotaId": "RequestsPerDayPerModel", "retryDelay": "63388s"}]), _Refusal(429, "wait", {"retry-after": "3600"})],
)
def test_a_lasting_refusal_goes_to_the_next_model(monkeypatch, refusal):
    hosted, waits = _hosted(monkeypatch, refusal)
    chain = llm.FreeChain([hosted, Scripted("from the backup")])
    assert chain.complete([]) == "from the backup"
    assert chain.model == "scripted" and not waits


@pytest.mark.parametrize(("text", "ending"), [("```python\nx = 1\n", "stop"), ("half a pl", None), ("half", "length")])
def test_a_reply_that_was_cut_off_is_not_used(monkeypatch, text, ending):
    hosted = llm._Hosted("free", "http://test", "none")
    choice = types.SimpleNamespace(delta=types.SimpleNamespace(content=text), finish_reason=ending)
    fake = types.SimpleNamespace(create=lambda **_: [types.SimpleNamespace(choices=[choice])])
    monkeypatch.setattr(hosted, "_api", types.SimpleNamespace(chat=types.SimpleNamespace(completions=fake)))
    with pytest.raises(llm.NoModel, match="incomplete"):
        hosted._ask([])
