"""Renders everything the tests need once, side by side, because rendering is the slow part."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from cases import BASELINE, PLANTED, SPEC, scene_code

from lessonkit.check import check_scene


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    root = tmp_path_factory.mktemp("renders")
    jobs = {f"baseline-{name}": (spec, code) for name, (spec, code) in BASELINE.items()}
    jobs |= {f"planted-{name}": (SPEC, scene_code(**change)) for name, (change, _) in PLANTED.items()}
    jobs["clean"] = (SPEC, scene_code())
    with ThreadPoolExecutor(8) as pool:
        running = {name: pool.submit(check_scene, *job, root / name) for name, job in jobs.items()}
        return {name: future.result() for name, future in running.items()}


@pytest.fixture(autouse=True)
def _no_voice(monkeypatch):
    """Tests must not depend on whether the voice model has been downloaded."""
    monkeypatch.setattr("lessonkit.voice.available", lambda: False)
