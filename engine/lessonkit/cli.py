"""Command line: check, render, locate, generate, bench, setup, serve."""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import get_args

from . import assets
from .check import Result, check_scene
from .languages import LANGUAGES
from .paths import LESSONS, ROOT, RUNS
from .spec import Lesson, SceneSpec, Subject, load_lesson
from .voice import narrate


def _folders(names: list[str]) -> list[Path]:
    if not names:
        return sorted(p.parent for p in LESSONS.glob("*/lesson.json"))
    return [Path(n) if (Path(n) / "lesson.json").exists() else LESSONS / n for n in names]


def _run(names: list[str], quality: str, jobs: int) -> int:
    work: list[tuple[Path, Lesson, SceneSpec]] = []
    for folder in _folders(names):
        lesson = load_lesson(folder)
        work += [(folder, lesson, scene) for scene in lesson.scenes]

    def one(item: tuple[Path, Lesson, SceneSpec]) -> tuple[str, Result, float]:
        folder, lesson, scene = item
        started = time.perf_counter()
        code = (folder / f"{scene.id}.py").read_text(encoding="utf-8")
        result = check_scene(scene, code, RUNS / quality / lesson.id / scene.id, quality, narrate(scene))
        return f"{lesson.id}/{scene.id}", result, time.perf_counter() - started

    failed = 0
    with ThreadPoolExecutor(jobs) as pool:
        for name, result, seconds in pool.map(one, work):
            failed += not result.passed
            print(f"{'PASS' if result.passed else 'FAIL'}  {name}  {result.duration:.0f}s video, {seconds:.0f}s to check")
            for issue in result.issues:
                print("  " + str(issue).replace("\n", "\n  "))
            if result.video:
                print(f"  {result.video}")
    print(f"{len(work) - failed} of {len(work)} scenes passed")
    return 1 if failed else 0


def seconds_from(text: str) -> float:
    minutes, _, rest = text.rpartition(":")
    return float(minutes or 0) * 60 + float(rest)


def locate(result_file: Path, at: float) -> dict:
    """Find the beat playing at a timestamp, so a follow-up knows what confused the viewer."""
    timeline = json.loads(result_file.read_text(encoding="utf-8"))["timeline"]
    for beat in timeline:
        if beat["start"] <= at < beat["end"]:
            return beat
    raise ValueError(f"{at:.1f}s is outside the video, which ends at {timeline[-1]['end']:.1f}s")


def _generate(topics: list[dict], jobs: int, repairs: int, model: str) -> int:
    from .generate import Outcome, generate, slug
    from .llm import connect

    client = connect(model)

    def one(item: dict) -> Outcome:
        folder = RUNS / "generated" / time.strftime("%Y%m%d_%H%M%S") / slug(item["topic"])
        try:
            return generate(item["topic"], item["subject"], client, folder, repairs, item.get("language", "en"))
        except Exception as error:  # One bad topic or dropped connection must not end the whole run.
            print(f"STOPPED  {item['topic']}: {type(error).__name__}: {error}", file=sys.stderr)
            return Outcome(folder)

    outcomes = []
    with ThreadPoolExecutor(jobs) as pool:
        for item, outcome in zip(topics, pool.map(one, topics), strict=True):
            outcomes.append(outcome)
            print(
                f"{'PASS' if outcome.passed else 'FAIL'}  {item['subject']}: {item['topic']}"
                f"  ({outcome.plan_attempts} plans, {outcome.code_attempts} code attempts,"
                f" {outcome.light_requests} by the light model, {len(outcome.fixes)} fixes by rule)"
            )
            if not outcome.passed:
                for issue in outcome.result.issues if outcome.result else []:
                    print("  " + str(issue).replace("\n", "\n  "))
            print(f"  {outcome.folder}", flush=True)
    passed = sum(o.passed for o in outcomes)
    first = sum(o.passed and o.code_attempts == 1 for o in outcomes)
    print(f"{client.model}: {passed} of {len(outcomes)} passed, {first} on the first code attempt")
    return 0 if passed == len(outcomes) else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="lessonkit", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("check", "render small and run every check"), ("render", "the same, at 1080p")):
        command = commands.add_parser(name, help=text)
        command.add_argument("lessons", nargs="*", help="lesson names; all of them if left out")
        command.add_argument("--jobs", type=int, default=5, help="scenes to render at once")
    where = commands.add_parser("locate", help="show the beat at a timestamp")
    where.add_argument("result", type=Path, help="a result.json file")
    where.add_argument("at", help="for example 0:30")
    setup = commands.add_parser("setup", help="download a free model that runs on this computer")
    setup.add_argument("what", choices=("voice", "local-model"))
    web = commands.add_parser("serve", help="run the web service for the player")
    web.add_argument("--model", default="", help="use only models whose name starts with this, such as gemini")
    web.add_argument("--port", type=int, default=8000)
    make = commands.add_parser("generate", help="make a new scene with a model")
    make.add_argument("topic")
    make.add_argument("--subject", required=True, choices=get_args(Subject))
    make.add_argument("--language", choices=tuple(LANGUAGES), default="en")
    bench = commands.add_parser("bench", help="run the fixed topic set, to compare models and prompts")
    bench.add_argument("--subject", choices=get_args(Subject))
    bench.add_argument("--limit", type=int, help="topics in total")
    bench.add_argument("--each", type=int, help="topics per subject")
    bench.add_argument("--jobs", type=int, default=2)
    for command in (make, bench):
        command.add_argument("--repairs", type=int, default=4, help="fixes allowed after the first try")
        command.add_argument("--model", default="", help="use only models whose name starts with this, such as local")
    args = parser.parse_args()
    if args.command == "locate":
        print(json.dumps(locate(args.result, seconds_from(args.at)), indent=2))
        return 0
    if args.command == "serve":
        from .server import serve

        serve(args.port, args.model)
        return 0
    if args.command == "setup":
        assets.fetch(args.what)
        print(f"{args.what} is ready")
        return 0
    if args.command == "generate":
        return _generate([{"topic": args.topic, "subject": args.subject, "language": args.language}], 1, args.repairs, args.model)
    if args.command == "bench":
        topics = json.loads((ROOT / "topics.json").read_text(encoding="utf-8"))
        shown = {load_lesson(f).topic for f in _folders([])}  # The model sees these as examples.
        chosen = [t for t in topics if args.subject in (None, t["subject"]) and t["topic"] not in shown]
        if args.each:
            subjects = [t["subject"] for t in chosen]
            chosen = [t for i, t in enumerate(chosen) if subjects[:i].count(t["subject"]) < args.each]
        chosen = chosen[: args.limit]
        return _generate(chosen, args.jobs, args.repairs, args.model)
    return _run(args.lessons, "check" if args.command == "check" else "final", args.jobs)


if __name__ == "__main__":
    sys.exit(main())
