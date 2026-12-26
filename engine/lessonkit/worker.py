"""Renders one scene in its own process and writes what happened to report.json."""

from __future__ import annotations

import json
import sys
import traceback
import types
from pathlib import Path

QUALITIES = {"check": (854, 480, 15), "final": (1920, 1080, 30)}


def run(spec_file: Path, code_file: Path, out: Path, quality: str) -> dict:
    from manim import config

    from . import components
    from .spec import SceneSpec
    from .stage import LessonScene

    width, height, fps = QUALITIES[quality]
    config.media_dir = str(out / "media")
    config.pixel_width, config.pixel_height, config.frame_rate = width, height, fps
    config.background_color = components.BACKGROUND
    config.progress_bar = "none"
    config.verbosity = "ERROR"
    config.disable_caching = True
    config.output_file = "scene"

    report: dict = {"error": None, "video": None, "duration": 0, "timeline": [], "measured": [], "faults": []}
    scene = None
    try:
        module = types.ModuleType("generated_scene")
        exec(compile(code_file.read_text(encoding="utf-8"), str(code_file), "exec"), module.__dict__)
        scene_class = next(
            v
            for v in module.__dict__.values()
            if isinstance(v, type) and issubclass(v, LessonScene) and v is not LessonScene
        )
        scene_class.spec = SceneSpec.model_validate_json(spec_file.read_text(encoding="utf-8"))
        voice_file = out / "voice.json"
        if voice_file.exists():
            scene_class.voice = json.loads(voice_file.read_text(encoding="utf-8"))
        scene_class.keyframe_dir = out / "keyframes"
        scene_class.keyframe_dir.mkdir(parents=True, exist_ok=True)
        scene = scene_class()
        scene.render()
        report["video"] = str(scene.renderer.file_writer.movie_file_path)
    except Exception as error:
        lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == str(code_file)]
        report["error"] = {
            "type": type(error).__name__,
            "message": str(error)[:600],
            "line": lines[-1] if lines else None,
        }
    if scene is not None:
        report["duration"] = round(scene.time, 3)
        report["timeline"] = scene.timeline
        report["measured"] = scene.measured
        report["laws"] = list(scene.laws)
        report["faults"] = [
            {"code": f.code, "message": f.message, **context} for f, context in scene.faults.items()
        ]
        report["moves"] = scene.room.moves(list(scene.faults))
    return report


if __name__ == "__main__":
    spec_path, code_path, out_dir = (Path(a) for a in sys.argv[1:4])
    result = run(spec_path, code_path, out_dir, sys.argv[4])
    (out_dir / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
