"""The training set is built from saved attempts. Nothing here trains or loads a model."""

import json
from pathlib import Path

import pytest
from cases import SPEC, scene_code

from lessonkit.paths import ROOT
from training import dataset

TOPICS = json.loads((ROOT / "training" / "topics.json").read_text(encoding="utf-8"))


def save(root: Path, name: str, *rows, model="local/Qwen3.5-9B-Q4_K_M", topic="a line"):
    folder = root / "collected" / name
    folder.mkdir(parents=True)
    (folder / "request.json").write_text(json.dumps([{"role": "user", "content": f"Plan: {topic}"}]))
    with (folder / "attempts.jsonl").open("w") as log:
        for stage, reply, issues in rows:
            row = {"request": f"Plan: {topic}", "subject": "calculus", "model": model, "stage": stage}
            log.write(json.dumps({**row, "reply": reply, "passed": not issues, "issues": issues}) + "\n")


FAULT = {"stage": "maths", "code": "wrong_measurement", "message": "slope is 1.8", "line": None, "beat": "two", "time": 1.0}
PLAN = ("plan", SPEC.model_dump_json(), [])
BAD = ("code", scene_code(slope="1.8"), [FAULT])
GOOD = ("code", scene_code(), [])


def test_a_repaired_scene_gives_three_examples(tmp_path):
    save(tmp_path, "line", PLAN, BAD, GOOD)
    train, valid, _ = dataset.build(tmp_path)
    found = {e["kind"]: e for e in train + valid}
    assert set(found) == {"plan", "code", "repair"}
    assert not (train and valid), "one topic must not be on both sides"
    assert "slope is 1.8" in found["repair"]["messages"][-1]["content"]
    assert all(scene_code().strip() in found[k]["answer"] for k in ("code", "repair"))


def test_code_with_labels_moved_by_rule_is_not_an_answer(tmp_path):
    moved = ("code", scene_code().replace("    def construct", "    nudges = {('t', 'x'): (0.0, 0.3, 1.0)}\n    def construct"), [])
    save(tmp_path, "line", PLAN, BAD, moved)
    train, valid, _ = dataset.build(tmp_path)
    assert not train and not valid


def test_what_must_not_be_learned_from_is_left_out(tmp_path):
    save(tmp_path, "never_passed", PLAN, BAD)
    save(tmp_path, "from_gemini", PLAN, GOOD, model="gemini-4-helium")
    save(tmp_path, "benchmark", PLAN, GOOD, topic="Slope as rise over run")
    train, valid, notes = dataset.build(tmp_path)
    assert not train and not valid and notes["scenes seen"] == 3
    train, valid, _ = dataset.build(tmp_path, ("gemini",))
    assert {e["group"] for e in train + valid} == {"from_gemini"}


def test_training_topics_are_new_and_not_in_the_benchmark():
    topics = [t.lower() for listed in TOPICS.values() for t in listed]
    benchmark = {t["topic"].lower() for t in json.loads((ROOT / "topics.json").read_text(encoding="utf-8"))}
    assert len(topics) == len(set(topics)) == 150
    assert not [t for t in topics if any(b in t for b in benchmark)]


def test_only_examples_that_fit_are_used(tmp_path, monkeypatch):
    train = pytest.importorskip("training.train")

    class Words:
        eos_token = " <end>"

        def apply_chat_template(self, messages, **options):
            assert options["enable_thinking"] is False and options["add_generation_prompt"]
            return " ".join(m["content"] for m in messages) + " "

        def __call__(self, text, **_):
            return {"input_ids": text.split()}

    rows = [{"messages": [{"role": "user", "content": "hi"}], "answer": "a " * n} for n in (3, 50)]
    (tmp_path / "train.jsonl").write_text("\n".join(map(json.dumps, rows)))
    monkeypatch.setattr(train, "OUT", tmp_path)
    kept, sizes = train.load("train", Words(), longest=20)
    assert len(kept) == 1 and kept[0]["completion"].endswith("<end>") and sizes == [5, 52]
