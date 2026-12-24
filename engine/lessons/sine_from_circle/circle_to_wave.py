import numpy as np

from lessonkit import *


class CircleToWave(LessonScene):
    def construct(self):
        plane = graph([-1.3, 1.3, 1], [-1.3, 1.3, 1], "", "", width=4.4, height=4.4, equal=True, numbers=False)
        wave_axes = graph([0, 6.8, 7], [-1.3, 1.3, 1], "theta", "sin theta", width=6.4, height=4.4, numbers=False)
        self.place(VGroup(plane, wave_axes).arrange(RIGHT, buff=0.7), "full")
        wave_axes.shift((plane.c2p(0, 0)[1] - wave_axes.c2p(0, 0)[1]) * UP)
        for x, name, side in ((np.pi, "pi", DL), (2 * np.pi, "2 pi", DR)):
            tick = Line(UP * 0.08, DOWN * 0.08, color=MUTED, stroke_width=2).move_to(wave_axes.c2p(x, 0))
            wave_axes.add(tick, formula(name, size=28, color=MUTED).next_to(tick, side, buff=0.08))

        for y, name in ((1, "1"), (-1, "-1")):
            wave_axes.add(backed(formula(name, size=28, color=MUTED)).next_to(wave_axes.c2p(0, y), LEFT, buff=0.12))

        theta = ValueTracker(50 * DEGREES)
        centre = plane.c2p(0, 0)
        unit = plane.c2p(1, 0)[0] - centre[0]

        def on_circle():
            return plane.c2p(np.cos(theta.get_value()), np.sin(theta.get_value()))

        radius = always_redraw(lambda: Line(centre, on_circle(), color=YELLOW))
        walker = always_redraw(lambda: Dot(on_circle(), color=YELLOW))
        height = always_redraw(
            lambda: Line(plane.c2p(np.cos(theta.get_value()), 0), on_circle(), color=GREEN, stroke_width=6)
        )

        with self.beat("walker"):
            self.show("plane", plane, how="fade", run_time=0.6)
            self.show("circle", Circle(radius=unit, color=BLUE).move_to(centre))
            self.show("radius", radius, run_time=0.6)
            self.show("walker", walker, how="fade", run_time=0.4)
            arc = Arc(radius=0.45, angle=50 * DEGREES, arc_center=centre, color=INK)
            mark = formula("theta", size=32).move_to(centre + 0.72 * (np.cos(0.4) * RIGHT + np.sin(0.4) * UP))
            self.show("angle", VGroup(arc, mark))

        with self.beat("height"):
            self.show("height", height)
            label = formula("sin theta", size=32, color=GREEN)
            label.next_to(plane.c2p(np.cos(0.4), np.sin(0.4)), RIGHT, buff=0.2)
            self.show("height_label", label)

        with self.beat("thirty"):
            self.hide("angle", "height_label", run_time=0.4)
            self.play(theta.animate.set_value(30 * DEGREES), run_time=1.2)
            result = formula("sin 30 degree = frac(1, 2)", color=GREEN)
            self.show("result", self.place(result, "right"))
            self.measure_y("height_at_thirty", walker, plane)

        with self.beat("unroll"):
            self.hide("result", run_time=0.4)
            self.show("wave_axes", wave_axes, how="fade", run_time=0.6)
            self.play(theta.animate.set_value(0), run_time=0.8)

            def on_wave():
                return wave_axes.c2p(theta.get_value(), np.sin(theta.get_value()))

            wave = always_redraw(
                lambda: wave_axes.plot(np.sin, x_range=[0, max(theta.get_value(), 0.01)], color=GREEN)
            )
            pen = always_redraw(lambda: Dot(on_wave(), color=GREEN))
            link = always_redraw(
                lambda: DashedLine(on_circle(), on_wave() + 0.001 * RIGHT, color=MUTED, stroke_width=2, z_index=-1)
            )
            self.name("wave", wave)
            self.name("pen", pen)
            self.play(FadeIn(wave, pen, link), run_time=0.4)
            self.play(theta.animate.set_value(TAU), run_time=6, rate_func=linear)
            self.hide(link, run_time=0.3)

        with self.beat("repeat"):
            span = Line(wave_axes.c2p(0, -1.1), wave_axes.c2p(TAU, -1.1))
            self.show("period", brace(span, formula("2 pi", size=36), DOWN), how="fade")
            self.measure_x("period", pen, wave_axes)
