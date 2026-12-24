from lessonkit import *


class SecantToTangent(LessonScene):
    def construct(self):
        axes = self.place(graph([0, 3.5, 1], [0, 10, 2]), "main")
        curve = axes.plot(lambda x: x**2, x_range=[0, 3.15], color=BLUE)
        h = ValueTracker(2)
        x0 = ValueTracker(1)

        def on_curve(x):
            return axes.c2p(x, x**2)

        with self.beat("question"):
            self.show("axes", axes, how="fade")
            self.show("curve", curve, run_time=1.5)
            p = Dot(on_curve(1), color=YELLOW)
            p_label = formula("P", size=32, color=YELLOW).next_to(p, UL, buff=0.1)
            self.show("point_p", VGroup(p, p_label), how="fade")

        with self.beat("two_points"):
            q = always_redraw(lambda: Dot(on_curve(1 + h.get_value()), color=RED))
            q_label = formula("Q", size=32, color=RED)
            q_label.add_updater(lambda m: m.next_to(q, DR, buff=0.08))
            secant = always_redraw(lambda: line_on(axes, 1, 1, 2 + h.get_value(), color=INK))
            self.show("point_q", VGroup(q, q_label), how="fade")
            self.show("secant", secant)
            run = DashedLine(on_curve(1), axes.c2p(3, 1), color=MUTED)
            rise = DashedLine(axes.c2p(3, 1), on_curve(3), color=MUTED)
            steps = VGroup(run, rise)
            steps.add(formula("2", size=32).next_to(run, UP, buff=0.1))
            steps.add(formula("8", size=32).next_to(rise, RIGHT, buff=0.12))
            self.show("steps", steps)
            self.show_side("slope_working", formula("frac(9 - 1, 3 - 1) = 4"))
            self.measure_slope("secant_slope", secant, axes)

        with self.beat("slide_closer"):
            self.hide("steps", "slope_working")
            gap = readout("h =", lambda: h.get_value(), decimals=2, color=RED)
            slope = readout("upright(\"slope\") =", lambda: 2 + h.get_value(), decimals=2)
            self.show_side("gap", gap, run_time=0.6)
            self.show_side("slope", slope, run_time=0.6)
            self.keep_true(
                "slope_times_run_is_rise",
                lambda: (2 + h.get_value()) * h.get_value(),
                lambda: (1 + h.get_value()) ** 2 - 1,
            )
            self.play(h.animate.set_value(0.3), run_time=3.5)

        with self.beat("the_limit"):
            self.hide(q_label, run_time=0.3)
            self.play(h.animate.set_value(0.01), run_time=2)
            self.hide("point_q", run_time=0.4)
            tangent = always_redraw(
                lambda: line_on(axes, x0.get_value(), x0.get_value() ** 2, 2 * x0.get_value(), color=YELLOW)
            )
            self.show("tangent", tangent, how="fade", run_time=0.6)
            self.hide("secant", run_time=0.4)
            self.show_side("limit", formula("lim_(h -> 0) (2 + h) = 2", color=YELLOW))
            self.measure_slope("tangent_slope", tangent, axes)

        with self.beat("any_x"):
            self.clear_side()
            self.hide(p_label, run_time=0.3)
            p.add_updater(lambda m: m.move_to(on_curve(x0.get_value())))
            self.show_side("rule", formula("frac(d y, d x) = 2 x", color=YELLOW))
            self.show_side("where", readout("x =", lambda: x0.get_value(), decimals=2), run_time=0.6)
            self.show_side("slope", readout("2 x =", lambda: 2 * x0.get_value(), decimals=2), run_time=0.6)
            self.play(x0.animate.set_value(2), run_time=2.5)
            self.measure_slope("slope_at_two", tangent, axes)
