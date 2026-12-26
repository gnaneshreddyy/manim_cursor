import numpy as np
import pytest
from cases import SPEC
from manim import DEGREES, ORIGIN, RIGHT, UP, VGroup, ValueTracker

from lessonkit import audit
from lessonkit.check import check_scene
from lessonkit.components import formula, words
from lessonkit.parts import angle_arc, labelled_vector, right_triangle, turning_arrow, wheel


def at(degrees, distance=2.0):
    return distance * np.array([np.cos(degrees * DEGREES), np.sin(degrees * DEGREES), 0])


def faults(*mobs):
    return [f.message for f in audit.inspect(list(mobs), {})]


@pytest.mark.parametrize("clockwise", [True, False])
@pytest.mark.parametrize("start", [None, 0, 77 * DEGREES, 200 * DEGREES])
@pytest.mark.parametrize("sweep", [60, 150, 300])
def test_the_head_of_a_turning_arrow_points_the_way_it_turns(clockwise, start, sweep):
    centre = np.array([1.0, -0.5, 0])
    arrow = turning_arrow(centre, 0.8, clockwise, start, sweep * DEGREES)
    apex, *base = arrow.head.get_vertices()[:3]
    neck = np.mean(base, axis=0)
    turn = np.cross(neck - centre, apex - neck)[2]
    assert (turn < 0) == clockwise
    assert np.linalg.norm(neck - arrow.get_end()) < 0.03, "the head must touch the shaft"
    assert np.linalg.norm(apex - centre) == pytest.approx(0.8)
    shaft = np.cross(arrow.get_start() - centre, arrow.point_from_proportion(0.1) - centre)[2]
    assert (shaft < 0) == clockwise


@pytest.mark.parametrize("angle", range(0, 360, 30))
@pytest.mark.parametrize("side", ["left", "right"])
def test_a_vector_label_is_clear_of_the_arrow_and_on_the_side_asked_for(angle, side):
    vector = labelled_vector(ORIGIN, at(angle), "force $F = 10$ N", side=side)
    assert faults(vector) == []
    way = np.cross(at(angle), vector.label.get_center())[2]
    assert (way > 0) == (side == "left")
    assert np.allclose(vector.arrow.get_end(), at(angle))


@pytest.mark.parametrize("angle", [8, 20, 45, 89, 90, 91, 140, 179, -30, -90, -150])
@pytest.mark.parametrize("first", [0, 50, 135, 290])
def test_an_angle_mark_fits_its_angle_and_its_label_is_clear(angle, first):
    a, b = at(first, 3), at(first + angle, 3)
    from manim import Line

    mark = angle_arc(ORIGIN, a, b, "$theta = 30 degree$")
    assert faults(Line(ORIGIN, a), Line(ORIGIN, b), mark) == []
    ends = [mark.mark.get_start(), mark.mark.get_end()]
    for end, along in zip(ends, (a, b), strict=True):
        assert np.dot(end, along) == pytest.approx(np.linalg.norm(end) * np.linalg.norm(along), rel=1e-3)
    assert (len(mark.mark.get_anchors()) <= 4) == (abs(angle) == 90)


@pytest.mark.parametrize(("a", "b"), [((3, 0), (0, 2)), ((-3, 0), (0, 2)), ((0, -2), (3, 0)), ((2, 2), (-1, 1)), ((0.8, 0), (0, 0.5))])
def test_a_right_triangle_is_labelled_outside(a, b):
    corner = np.array([0.5, 0.5, 0])
    a, b = (corner + np.array([*p, 0]) for p in (a, b))
    triangle = right_triangle(corner, a, b, ("$a = 4$", "$b = 3$", formula("c = 5")))
    assert faults(triangle) == []
    assert triangle.hypotenuse.get_length() == pytest.approx(np.linalg.norm(a - b))


def test_impossible_parts_are_refused_with_a_reason():
    with pytest.raises(ValueError, match="not 90"):
        right_triangle(ORIGIN, RIGHT, RIGHT + UP)
    with pytest.raises(ValueError, match="no length"):
        labelled_vector(ORIGIN, ORIGIN, "F")
    with pytest.raises(ValueError, match="same way"):
        angle_arc(ORIGIN, RIGHT, 2 * RIGHT)
    with pytest.raises(ValueError, match="sweep"):
        turning_arrow(ORIGIN, sweep=0)


def test_a_wheel_follows_its_angle_and_its_centre():
    angle, x = ValueTracker(0), ValueTracker(0)
    rolling = wheel(lambda: np.array([x.get_value(), 1, 0]), 0.5, turn=lambda: angle.get_value())
    angle.set_value(-np.pi / 2)
    x.set_value(2)
    rolling.update()
    assert np.allclose(rolling.rim.get_center(), [2, 1, 0])
    assert np.allclose(rolling.dot.get_center(), [2, 0.5, 0])


PARTS = """
from lessonkit import *
import numpy as np

class Parts(LessonScene):
    def construct(self):
        axes = self.place(graph([0, 4, 1], [0, 8, 2]), "left")
        with self.beat("one"):
            self.show("axes", axes, how="fade", run_time=0.3)
            line = self.show("line", line_on(axes, 0, 0, 2), run_time=0.3)
            pivot = np.array([2, 1.2, 0])
            angle = ValueTracker(0)
            self.show("wheel", wheel(pivot, 0.8, turn=lambda: angle.get_value()), run_time=0.3)
            self.show("force", labelled_vector(pivot + 0.8 * RIGHT, pivot + np.array([0.8, -1.2, 0]), "$F = 10$ N"), run_time=0.3)
            self.show("turn", turning_arrow(pivot, 1.05, clockwise=True), run_time=0.3)
            self.play(angle.animate.set_value(-PI / 2), run_time=0.5)
        with self.beat("two"):
            corner = np.array([5.5, -1.6, 0])
            triangle = right_triangle(corner, corner + 3 * LEFT, corner + 1.5 * UP, ("$4$", "$2$", "$c$"))
            self.show("triangle", triangle, run_time=0.3)
            self.show("angle", angle_arc(corner + 3 * LEFT, corner, corner + 1.5 * UP, "$theta$"), run_time=0.3)
            self.measure_slope("slope", line, axes)
"""


def test_every_part_can_be_shown_in_a_scene(tmp_path):
    result = check_scene(SPEC, PARTS, tmp_path / "out")
    assert result.passed, "\n".join(map(str, result.issues))
