"""The baseline lessons, and one small good scene with faults to plant in it."""

from lessonkit.paths import LESSONS
from lessonkit.spec import SceneSpec, load_lesson

BASELINE = {
    folder.name: (scene, (folder / f"{scene.id}.py").read_text(encoding="utf-8"))
    for folder in sorted(p.parent for p in LESSONS.glob("*/lesson.json"))
    for scene in load_lesson(folder).scenes
}

SPEC = SceneSpec.model_validate(
    {
        "id": "small",
        "title": "A line",
        "goal": "Show a slope of two.",
        "objects": [{"name": "axes", "description": "Axes"}, {"name": "line", "description": "y = 2x"}],
        "beats": [
            {"id": "one", "narration": "Here is a line.", "shows": "The line."},
            {"id": "two", "narration": "Its slope is two.", "shows": "The slope."},
        ],
        "math": [{"claim": "The slope is 2", "lhs": "diff(2*x, x)", "rhs": "2", "where": {"x": [0, 1]}}],
        "measurements": [{"name": "slope", "beat": "two", "expected": "2"}],
    }
)


def scene_code(slope="2", name="line", one="", two="", measure='self.measure_slope("slope", line, axes)'):
    return f'''
from lessonkit import *

class Small(LessonScene):
    def construct(self):
        axes = self.place(graph([0, 4, 1], [0, 8, 2]), "main")
        with self.beat("one"):
            self.show("axes", axes, how="fade", run_time=0.3)
            line = line_on(axes, 0, 0, {slope})
            self.show("{name}", line, run_time=0.3)
            {one or "pass"}
        with self.beat("two"):
            {two or "pass"}
            {measure or "pass"}
'''


# name: (what to change in the good scene, the fault that must be reported)
PLANTED = {
    "wrong slope": ({"slope": "1.8"}, "wrong_measurement"),
    "never measured": ({"measure": ""}, "missing_measurement"),
    "object misnamed": ({"name": "lines"}, "missing_object"),
    "text on a line": (
        {"two": 'self.show("t", words("on the line").move_to(line.get_center()), run_time=0.3)'},
        "line_through_text",
    ),
    "text on text": (
        {"two": 'self.add(self.place(words("first"), "side"), self.place(words("second"), "side")); self.wait(0.1)'},
        "text_overlap",
    ),
    "off the frame": ({"two": 'self.add(words("gone").move_to(7 * RIGHT)); self.wait(0.1)'}, "off_frame"),
    "tiny text": ({"two": 'self.add(self.place(words("tiny", size=12), "side")); self.wait(0.1)'}, "text_too_small"),
    "text hidden": (
        {
            "two": 't = self.place(words("hidden"), "side"); '
            "self.add(t, Square(3, fill_opacity=1).move_to(t)); self.wait(0.1)"
        },
        "text_covered",
    ),
    "wall of text": (
        {"two": 'self.add(self.place(words("\\n".join(["so many words here"] * 12), size=24), "side")); self.wait(0.1)'},
        "too_much_text",
    ),
    "silence": ({"two": "self.play(line.animate.set_color(RED), run_time=7)"}, "dead_air"),
    "collision in motion": (
        {
            "two": 't = self.place(words("in the way"), "side"); self.add(t); d = Dot(t.get_left() + LEFT); '
            "self.play(d.animate.shift((t.width + 2) * RIGHT), run_time=3)"
        },
        "line_through_text",
    ),
    "linked numbers out of step": (
        {
            "two": "a, b = ValueTracker(5), ValueTracker(2); "
            'self.keep_true("product", lambda: a.get_value() * b.get_value(), lambda: 10); '
            "self.play(a.animate.set_value(2), run_time=1); self.play(b.animate.set_value(5), run_time=1)"
        },
        "broken_law",
    ),
    "almost zero shown as zero": (
        {"two": 'self.show_side("n", readout("h =", lambda: 0.001, decimals=2), run_time=0.3)'},
        "rounds_to_zero",
    ),
    "crash": ({"two": "axes.no_such_method()"}, "AttributeError"),
}
