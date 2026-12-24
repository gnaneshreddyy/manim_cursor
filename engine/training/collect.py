"""Collects training data: an open model makes scenes, and only those that pass every check are kept.

This runs the model on the graphics card for hours. It can be stopped and started again at any time;
finished topics are skipped.

    python -m training.collect --limit 20
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lessonkit.generate import generate, slug
from lessonkit.llm import NoModel, connect
from lessonkit.paths import RUNS

TOPICS = Path(__file__).with_name("topics.json")


def main() -> int:
    parser = argparse.ArgumentParser(prog="training.collect", description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, help="how many topics to try in this run")
    parser.add_argument("--tries", type=int, default=3, help="fresh starts per topic until one passes")
    parser.add_argument("--repairs", type=int, default=5)
    args = parser.parse_args()
    client, done = connect("local"), 0
    topics = [
        (subject, topic)
        for subject, listed in json.loads(TOPICS.read_text(encoding="utf-8")).items()
        for topic in listed
    ]
    for subject, topic in topics:
        # The try number is a folder above, so all tries of a topic stay on one side of the split.
        folders = [RUNS / "collected" / f"try_{n + 1}" / slug(topic) for n in range(args.tries)]
        if any((f / "lesson.json").exists() for f in folders) or all((f / "finished").exists() for f in folders):
            continue
        if args.limit is not None and done >= args.limit:
            break
        done += 1
        for folder in folders:
            if (folder / "finished").exists():
                continue
            (folder / "attempts.jsonl").unlink(missing_ok=True)  # From a run that was cut short.
            try:
                passed = generate(topic, subject, client, folder, args.repairs).passed
            except NoModel as error:
                print(f"stopped: {error}", file=sys.stderr)
                return 1
            except Exception as error:  # One bad scene must not end a night's run.
                print(f"skipped {topic}: {type(error).__name__}: {error}", file=sys.stderr)
                passed = False
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "finished").touch()
            print(f"{'PASS' if passed else 'fail'}  {subject}: {topic}", flush=True)
            if passed:
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
