"""Turns saved attempts into training examples.

The checker is the teacher: only a plan or a scene that passed every check is ever used as an answer.
Three kinds of example come out of each scene:
  plan     topic -> a plan whose maths was proved
  code     plan -> code that passed
  repair   failing code and its faults -> code that passed

    python -m training.dataset            build runs/training/train.jsonl and valid.jsonl
    python -m training.dataset --count    only show what there is
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from lessonkit import prompts
from lessonkit.generate import block, with_repair
from lessonkit.issues import Issue
from lessonkit.paths import ROOT, RUNS
from lessonkit.spec import SceneSpec

# Whose answers may be used. Qwen is under Apache 2.0. Google's terms forbid using Gemini to build
# competing models, so its answers are left out unless you decide otherwise with --include gemini.
ALLOWED = ("local/Qwen",)
OUT = RUNS / "training"
VALID_SHARE = 0.1


def attempts(root: Path = RUNS) -> Iterator[tuple[Path, list[dict]]]:
    for log in sorted(root.rglob("attempts.jsonl")):
        yield log.parent, [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]


def examples_from(folder: Path, rows: list[dict], allowed: tuple[str, ...]) -> list[dict]:
    """The examples one scene gives. Nothing, if its plan or its code never passed."""
    plan = next((r for r in rows if r["stage"] == "plan" and r["passed"]), None)
    code = [r for r in rows if r["stage"] == "code"]
    # Labels moved by rule fit one drawing only, so there is nothing in them to learn.
    good = next((r for r in code if r["passed"] and "nudges = {" not in r["reply"]), None)
    if plan is None or good is None:
        return []
    spec = SceneSpec.model_validate_json(block(plan["reply"]))
    asked = prompts.coding(spec, plan["subject"], None, plan.get("language", "en"))
    found = []

    def add(kind: str, messages: list[dict], row: dict, fence: str) -> None:
        if row["model"].startswith(allowed):
            answer = f"```{fence}\n{row['reply'].strip()}\n```"
            found.append({"kind": kind, "group": folder.name, "messages": messages, "answer": answer})

    request = folder / "request.json"
    if request.exists():
        add("plan", json.loads(request.read_text(encoding="utf-8")), plan, "json")
    add("code", asked, good, "python")
    for bad in code:
        if not bad["passed"]:
            faults = [Issue(**{k: i.get(k) for k in Issue.__dataclass_fields__}) for i in bad["issues"]]
            add("repair", with_repair(asked, bad["reply"], faults), good, "python")
    return found


def is_benchmark(rows: list[dict], topics: set[str]) -> bool:
    """Benchmark topics measure the result, so training must never see them."""
    return any(topic in rows[0]["request"].lower() for topic in topics)


def build(root: Path = RUNS, allowed: tuple[str, ...] = ALLOWED) -> tuple[list[dict], list[dict], Counter]:
    topics = {t["topic"].lower() for t in json.loads((ROOT / "topics.json").read_text(encoding="utf-8"))}
    train, valid, notes, seen = [], [], Counter(), set()
    for folder, rows in attempts(root):
        notes["scenes seen"] += 1
        if not rows or is_benchmark(rows, topics):
            notes["left out: benchmark topic or empty"] += 1
            continue
        found = examples_from(folder, rows, allowed)
        notes["left out: never passed, or a model that is not allowed"] += not found
        # A whole topic goes to one side, so that validation is on topics training never saw.
        share = int(hashlib.sha256(folder.name.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        for example in found:
            key = hashlib.sha256((example["kind"] + example["answer"] + example["messages"][-1]["content"]).encode())
            if key.digest() not in seen:
                seen.add(key.digest())
                (valid if share < VALID_SHARE else train).append(example)
                notes[f"{example['kind']} examples"] += 1
    return train, valid, notes


def main() -> int:
    parser = argparse.ArgumentParser(prog="training.dataset", description=__doc__.splitlines()[0])
    parser.add_argument("--include", nargs="*", default=[], metavar="MODEL", help="more models, by the start of their name")
    parser.add_argument("--count", action="store_true", help="show the counts and write nothing")
    args = parser.parse_args()
    train, valid, notes = build(allowed=(*ALLOWED, *args.include))
    for name, count in notes.items():
        print(f"{count:5}  {name}")
    print(f"{len(train)} to train on, {len(valid)} to validate with")
    if not args.count:
        OUT.mkdir(parents=True, exist_ok=True)
        for name, rows in (("train", train), ("valid", valid)):
            with (OUT / f"{name}.jsonl").open("w", encoding="utf-8") as file:
                file.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        print(f"saved in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
