import pytest
from cases import BASELINE, PLANTED, SPEC, scene_code

from lessonkit.check import check_scene
from lessonkit.cli import locate
from lessonkit.spec import Law


@pytest.mark.parametrize("name", BASELINE)
def test_baseline_lesson_passes_every_check(results, name):
    result = results[f"baseline-{name}"]
    assert not result.issues, "\n".join(map(str, result.issues))
    assert result.video.stat().st_size > 10_000
    assert result.video.with_suffix(".srt").exists()


def test_every_subject_has_a_baseline():
    from typing import get_args

    from lessonkit.paths import LESSONS
    from lessonkit.spec import Subject, load_lesson

    covered = {load_lesson(p.parent).subject for p in LESSONS.glob("*/lesson.json")}
    assert covered == set(get_args(Subject))


def test_small_scene_is_clean_before_faults_are_planted(results):
    assert results["clean"].passed, "\n".join(map(str, results["clean"].issues))


@pytest.mark.parametrize("name", PLANTED)
def test_planted_fault_is_caught(results, name):
    codes = {i.code for i in results[f"planted-{name}"].issues}
    assert codes == {PLANTED[name][1]}
    assert not results[f"planted-{name}"].passed


def test_an_indicated_object_returns_to_its_size(tmp_path):
    two = "w = line.width; self.play(Indicate(line), axes.animate.set_opacity(1), run_time=0.5, rate_func=linear); "
    result = check_scene(SPEC, scene_code(two=two + "assert abs(line.width - w) < 1e-6"), tmp_path / "out")
    assert result.passed, result.issues


def test_a_law_in_the_plan_must_be_watched(tmp_path):
    spec = SPEC.model_copy(update={"laws": [Law(name="product", statement="a times b is 10")]})
    assert [i.code for i in check_scene(spec, scene_code(), tmp_path / "out").issues] == ["missing_law"]


def test_a_crash_reports_the_line_in_the_scene(results):
    (issue,) = results["planted-crash"].issues
    assert issue.line and "no_such_method" in issue.message


def test_every_moment_of_a_video_belongs_to_one_beat(results):
    result = results["baseline-derivative_as_slope"]
    file = result.out / "result.json"
    assert result.timeline[0]["start"] == 0
    for earlier, later in zip(result.timeline, result.timeline[1:], strict=False):
        assert earlier["end"] == later["start"]
        assert locate(file, later["start"])["beat"] == later["beat"]
    with pytest.raises(ValueError):
        locate(file, result.duration + 1)


def test_clips_join_into_one_playable_video(results, tmp_path):
    import av

    from lessonkit.join import join

    parts = [results[f"baseline-{n}"] for n in ("rim_speed", "distance_formula")]
    with av.open(str(join([p.video for p in parts], tmp_path / "whole.mp4"))) as whole:
        times = [frame.time for frame in whole.decode(video=0)]
    assert times == sorted(times)
    assert times[-1] == pytest.approx(sum(p.duration for p in parts), abs=0.2)
