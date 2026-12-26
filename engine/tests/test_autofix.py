"""Faults that are put right by rule, without a model."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from cases import SPEC, scene_code

from lessonkit.autofix import nudge, tidy
from lessonkit.check import check_scene
from lessonkit.static_check import check_code

HEAD = "from lessonkit import *\nclass A(LessonScene):\n    def construct(self):\n        "


@pytest.mark.parametrize(
    ("line", "fixed"),
    [
        ("Dot(color=BLUE_B)", "Dot(color=BLUE)"),
        ("Dot(color=TEAL_C)", 'Dot(color="#5CD0B3")'),
        ("Dot(color=DARK_GRAY)", "Dot(color=GRAY)"),
        ("a.next_to(b, UP, gap=0.2)", "a.next_to(b, UP, buff=0.2)"),
        ("VGroup(a, b).arrange(DOWN, spacing=1)", "VGroup(a, b).arrange(DOWN, buff=1)"),
        ('self.show_side("a", words("हाँ"), buff=0.2)', 'self.show_side("a", words("हाँ"), gap=0.2)'),
        ('self.show("sum", x); self.play(Indicate(self.sum))', 'self.show("sum", x); self.play(Indicate(self.shown("sum")))'),
        ('self.name("कुल", x); self.show("n", self.objects["n"])', 'self.name("कुल", x); self.show("n", self.shown("n"))'),
        ("ax = graph([0, 1, 1], [0, 1, 1]).hide()", "ax = graph([0, 1, 1], [0, 1, 1]).set_opacity(0)"),
        ("self.place(self.title, 'title')", "self.place(self.shown(\"title\"), 'title')"),
    ],
)
def test_plain_slips_are_put_right(line, fixed):
    code, done = tidy(HEAD + line)
    assert code == HEAD + fixed and done


@pytest.mark.parametrize(
    "line",
    [
        "BLUE_B = RED; Dot(color=BLUE_B)",  # Its own name.
        "Dot(color=BLACK)",  # Could hide something, so a person or a model should choose.
        'self.sum = 1; self.show("sum", x); self.play(self.sum)',
        'self.show("time", x); self.wait(self.time)',  # A real attribute of the scene.
        "a.next_to(b, UP, buff=0.1)",
        "a.shift(gap=1)",
        'self.hide("a"); self.hide()',
        "this is not python",
    ],
)
def test_anything_unclear_is_left_alone(line):
    assert tidy(HEAD + line) == (HEAD + line, [])


def test_an_extra_manim_import_is_dropped():
    code, _ = tidy("from manim import *\n" + HEAD + "Dot()")
    assert check_code(code) == []


def test_moves_are_written_into_the_scene_and_added_up():
    move = {"object": "t", "text": 'say "hi"', "right": 0.0, "up": 0.3, "size": 1.0}
    once = nudge(HEAD + "pass\n", [move])
    twice = nudge(once, [move, {**move, "object": "", "size": 1.2}])
    assert "nudges = {('t', 'say \"hi\"'): (0.0, 0.3, 1.0)}" in once
    assert twice.count("nudges =") == 1
    assert "('t', 'say \"hi\"'): (0.0, 0.6, 1.0), ('', 'say \"hi\"'): (0.0, 0.3, 1.2)" in twice
    assert check_code(twice) == []


# What goes wrong in beat two of the small scene, and the fault it causes.
MOVABLE = {
    "label on a line": ('self.show("t", words("on it").move_to(line.get_center()), run_time=0.3)', "line_through_text"),
    "label on a plate": (
        'self.show("t", backed(words("on it")).move_to(line.get_center()), run_time=0.3); '
        'self.show("over", Line(line.get_start(), line.get_end(), color=RED), run_time=0.3)',
        "line_through_text",
    ),
    "label in a group": (
        'd = Dot(line.get_center()); self.show("t", VGroup(d, words("here").move_to(d)), run_time=0.3)',
        "line_through_text",
    ),
    "unnamed label": ('self.play(FadeIn(words("on it").move_to(line.get_center())), run_time=0.3)', "line_through_text"),
    "text on text": (
        'a = self.place(words("first"), "side"); self.show("a", a, run_time=0.3); '
        'self.show("b", words("second").move_to(a).shift(0.2 * UP), run_time=0.3)',
        "text_overlap",
    ),
    "line comes later": (
        't = self.place(words("in the way"), "side"); self.show("t", t, run_time=0.3); '
        'self.show("later", Line(2.5 * RIGHT + 0.1 * UP, 6 * RIGHT + 0.1 * UP), run_time=0.3)',
        "line_through_text",
    ),
    "live number": (
        'r = readout("h =", lambda: 2, decimals=0).move_to(line.get_center()); self.show("r", r, run_time=0.3)',
        "line_through_text",
    ),
    "small text": ('self.show("t", self.place(words("small", size=15), "side"), run_time=0.3)', "text_too_small"),
    "just off the frame": ('self.show("t", words("edge").move_to(6.8 * RIGHT), run_time=0.3)', "off_frame"),
    "swapped label": (
        'self.show("t", self.place(words("one"), "side"), run_time=0.3); '
        'self.swap("t", words("two").move_to(line.get_center()), run_time=0.3)',
        "line_through_text",
    ),
}
STUCK = {
    "far off the frame": ('self.show("t", words("gone").move_to(9 * RIGHT), run_time=0.3)', "off_frame"),
    "shapes all around": (
        'self.show("grid", VGroup(*[Line(2.5 * RIGHT + y * UP, 6.5 * RIGHT + y * UP) for y in np.arange(-2.5, 2.6, 0.2)])'
        ', run_time=0.3); self.show("t", self.place(words("boxed in"), "side"), run_time=0.3)',
        "line_through_text",
    ),
}


@pytest.fixture(scope="module")
def moved(tmp_path_factory):
    root = tmp_path_factory.mktemp("nudges")

    def one(name):
        code = "import numpy as np\n" + scene_code(two=(MOVABLE | STUCK)[name][0])
        before = check_scene(SPEC, code, root / name / "before")
        after = check_scene(SPEC, nudge(code, before.moves), root / name / "after") if before.moves else None
        return name, (before, after)

    with ThreadPoolExecutor(6) as pool:
        return dict(pool.map(one, MOVABLE | STUCK))


@pytest.mark.parametrize("name", MOVABLE)
def test_a_label_in_the_way_is_moved_clear(moved, name):
    before, after = moved[name]
    assert {i.code for i in before.issues} == {MOVABLE[name][1]}
    assert len(before.moves) == 1
    assert after.passed, "\n".join(map(str, after.issues))


@pytest.mark.parametrize("name", STUCK)
def test_a_label_with_nowhere_near_to_go_is_left_for_the_model(moved, name):
    before, _ = moved[name]
    assert {i.code for i in before.issues} == {STUCK[name][1]} and before.moves == []


def test_a_clean_scene_has_nothing_to_move(results):
    assert results["clean"].moves == []
