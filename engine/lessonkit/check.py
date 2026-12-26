"""Runs every check on one scene, cheapest first, and gathers the result."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .issues import Issue
from .spec import SceneSpec
from .stage import MAX_DEAD_AIR, PAUSE_AFTER_NARRATION
from .static_check import check_code

MATH_TIMEOUT = 60
RENDER_TIMEOUT = {"check": 240, "final": 900}
_SAFE_ENV = {
    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG",
    "APPDATA", "LOCALAPPDATA", "NUMBER_OF_PROCESSORS", "FONTCONFIG_PATH",
}  # fmt: skip


@dataclass
class Result:
    issues: list[Issue]
    out: Path
    video: Path | None = None
    duration: float = 0.0
    timeline: list[dict] = field(default_factory=list)
    measured: list[dict] = field(default_factory=list)
    moves: list[dict] = field(default_factory=list)  # small moves of labels that would clear them

    @property
    def machine_failed(self) -> bool:
        """True when a check could not run, for example for lack of memory. The scene may be fine."""
        return any(i.stage == "system" for i in self.issues)

    @property
    def passed(self) -> bool:
        return not self.issues and self.video is not None


def _environment() -> dict[str, str]:
    """Pass on only what Python needs, so scene code never sees API keys."""
    env = {k: v for k, v in os.environ.items() if k.upper() in _SAFE_ENV}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
    env["PYTHONWARNINGS"] = "ignore"
    env["PYTHONUTF8"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"  # Otherwise each process reserves memory for every core.
    return env


def check_math(spec: SceneSpec) -> tuple[list[Issue], dict[str, float]]:
    """Check the spec's claims. Needs no scene code, so it can run straight after planning."""
    request = {
        "math": [m.model_dump() for m in spec.math],
        "measurements": [m.model_dump() for m in spec.measurements],
    }
    try:
        done = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("mathcheck.py"))],  # by path, to skip loading Manim
            input=json.dumps(request),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=MATH_TIMEOUT,
            env=_environment(),
        )
    except subprocess.TimeoutExpired:
        return [Issue("maths", "timeout", f"the maths checks took over {MATH_TIMEOUT}s; simplify them")], {}
    if done.returncode != 0:
        last = (done.stderr.strip().splitlines() or ["no output"])[-1]
        return [Issue("system", "maths_check_died", last)], {}
    answer = json.loads(done.stdout)
    issues = [Issue("maths", "false_claim", f"{p['claim']}: {p['problem']}") for p in answer["problems"]]
    return issues, answer["expected"]


def _render(out: Path, quality: str) -> dict:
    spec_file, code_file = out / "spec.json", out / "scene.py"
    command = [sys.executable, "-m", "lessonkit.worker", str(spec_file), str(code_file), str(out), quality]
    timeout = RENDER_TIMEOUT[quality]
    with (out / "render.log").open("w", encoding="utf-8") as log:
        try:
            subprocess.run(command, stdout=log, stderr=log, cwd=out, env=_environment(), timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"error": {"type": "Timeout", "message": f"rendering took over {timeout}s", "line": None}}
    report = out / "report.json"
    if not report.exists():
        tail = (out / "render.log").read_text(encoding="utf-8", errors="replace").strip()[-400:]
        return {"error": {"type": "RendererDied", "message": tail or "no output", "line": None}}
    return json.loads(report.read_text(encoding="utf-8"))


def _judge(spec: SceneSpec, report: dict, expected: dict[str, float]) -> list[Issue]:
    issues = []
    if report["error"]:
        error = report["error"]
        stage = "system" if error["type"] == "RendererDied" else "run"
        issues.append(Issue(stage, error["type"], error["message"], line=error["line"]))
    issues += [
        Issue("layout", f["code"], f"{f['message']} {f['when']}", beat=f["beat"], time=f["time"])
        for f in report.get("faults", [])
    ]
    if report["error"]:
        return issues  # The rest would only repeat that the scene stopped early.

    played = {b["beat"]: b for b in report["timeline"]}
    seen = {name for b in played.values() for name in b["on_screen"]}
    for beat in spec.beats:
        if beat.id not in played:
            issues.append(Issue("teaching", "missing_beat", f"beat {beat.id!r} was never played"))
            continue
        at = played[beat.id]
        silent = at["end"] - at["spoken_from"] - at["spoken_seconds"] - PAUSE_AFTER_NARRATION
        if silent > MAX_DEAD_AIR:
            issues.append(
                Issue("teaching", "dead_air", f"{silent:.1f}s of animation after the narration ends", beat=beat.id)
            )
    for thing in spec.objects:
        if thing.name not in seen:
            issues.append(Issue("teaching", "missing_object", f"{thing.name!r} is not on screen at the end of any beat"))

    taken = {(m["name"], m["beat"]): m["value"] for m in report["measured"]}
    for m in spec.measurements:
        if (m.name, m.beat) not in taken:
            issues.append(Issue("maths", "missing_measurement", f"{m.name!r} was not measured", beat=m.beat))
        elif m.name in expected:
            got, want = taken[m.name, m.beat], expected[m.name]
            if abs(got - want) > m.tolerance * max(1.0, abs(want)):
                message = f"{m.name!r} is drawn as {got:.4g}, but the maths says {want:.4g}"
                issues.append(Issue("maths", "wrong_measurement", message, beat=m.beat))
    for law in spec.laws:
        if law.name not in report.get("laws", []):
            issues.append(Issue("maths", "missing_law", f"{law.name!r} is not watched; call self.keep_true for it"))
    return issues


def captions(timeline: list[dict]) -> str:
    """The narration as subtitles, one sentence at a time, timed by its word count."""
    blocks = []
    for beat in timeline:
        sentences = re.split(r"(?<=[.?!।])\s+", beat["narration"])
        words, start = len(beat["narration"].split()), beat["spoken_from"]
        for sentence in sentences:
            end = start + beat["spoken_seconds"] * len(sentence.split()) / words
            blocks.append(f"{len(blocks) + 1}\n{_stamp(start)} --> {_stamp(end)}\n{sentence}\n")
            start = end
    return "\n".join(blocks)


def _stamp(seconds: float) -> str:
    total = round(seconds * 1000)
    return f"{total // 3600000:02d}:{total // 60000 % 60:02d}:{total // 1000 % 60:02d},{total % 1000:03d}"


def check_scene(
    spec: SceneSpec, code: str, out: Path, quality: str = "check", voice: dict[str, dict] | None = None
) -> Result:
    """Render the scene and judge it. `voice` comes from voice.narrate; without it the video is silent."""
    if out.exists():
        if any(out.iterdir()) and not (out / "spec.json").exists():
            raise FileExistsError(f"{out} holds files this checker did not make; choose another folder")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    out = out.resolve()
    (out / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    (out / "scene.py").write_text(code, encoding="utf-8")
    if voice:
        (out / "voice.json").write_text(json.dumps(voice), encoding="utf-8")

    code_issues = check_code(code)
    with ThreadPoolExecutor(2) as pool:
        maths = pool.submit(check_math, spec)
        report = pool.submit(_render, out, quality).result() if not code_issues else None
        math_issues, expected = maths.result()
    result = Result(code_issues + math_issues, out)
    if report is not None:
        result.issues += _judge(spec, report, expected)
        result.video = Path(report["video"]) if report.get("video") else None
        result.duration = report.get("duration", 0.0)
        result.timeline = report.get("timeline", [])
        result.measured = report.get("measured", [])
        result.moves = report.get("moves", [])
    if result.video:
        result.video.with_suffix(".srt").write_text(captions(result.timeline), encoding="utf-8")
    summary = {
        "passed": result.passed,
        "scene": spec.id,
        "title": spec.title,
        "video": str(result.video.relative_to(out)) if result.video else None,
        "duration": result.duration,
        "timeline": result.timeline,
        "measured": [{**m, "expected": expected.get(m["name"])} for m in result.measured],
        "issues": [i.as_dict() for i in result.issues],
    }
    (out / "result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return result
